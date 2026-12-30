"""Twilio ConversationRelay WebSocket session engine (Agent + NPC modes)."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.audit_ledger import CallAuditLedger, mask_phone
from app.config import Settings
from app.intake_store import IntakeStore
from app.llm_stream import LLMStreamer
from app.modes import (
    AGENT_SYSTEM_PROMPT,
    BOX_BREATHING_EN,
    BOX_BREATHING_ES,
    NPC_CHARACTERS,
    NPC_DTMF_MAP,
    NPC_SPONSOR_SPOTS,
    ZEN_HYPNOSIS_INFO_EN,
    ZEN_HYPNOSIS_INFO_ES,
    ZEN_SPOT_AGENT_EN,
    ZEN_SPOT_AGENT_ES,
    detect_agent_tool,
    detect_npc_switch,
    detect_promo_request,
)
from app.safety import check_safety, scrub_secrets

SendJson = Callable[[dict[str, Any]], Awaitable[None]]


@dataclass
class RelaySession:
    mode: str
    call_sid: str = "sim"
    session_id: str = "sim"
    caller_phone: str = ""
    lang: str = "en-US"
    active_npc: str = "atom"
    history: list[dict[str, str]] = field(default_factory=list)
    last_assistant_buffer: str = ""
    last_speaker_label: str = "assistant"
    intake_step: str | None = None
    intake_name: str = ""
    intake_reason: str = ""
    turns: int = 0
    interrupts: int = 0
    tool_calls: int = 0
    ttfb_samples_ms: list[float] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)

    def trim_history(self, max_items: int = 16) -> None:
        if len(self.history) > max_items:
            self.history = self.history[-max_items:]


class ConversationRelayEngine:
    """Implements Twilio ConversationRelay setup, prompt, dtmf, interrupt, text, language, end."""

    def __init__(
        self,
        settings: Settings,
        ledger: CallAuditLedger,
        intake_store: IntakeStore,
        streamer: LLMStreamer | None = None,
    ) -> None:
        self.settings = settings
        self.ledger = ledger
        self.intake_store = intake_store
        self.streamer = streamer or LLMStreamer(settings)
        self.total_sessions = 0
        self.total_turns = 0
        self.total_interrupts = 0
        self.total_safety_blocks = 0
        self.all_ttfb_ms: list[float] = []

    async def _send_text(
        self,
        send: SendJson,
        text: str,
        session: RelaySession,
        last: bool = True,
        track_buffer: bool = True,
    ) -> None:
        if track_buffer:
            session.last_assistant_buffer = text
        await send({"type": "text", "token": text, "last": last})

    async def _send_language(
        self,
        send: SendJson,
        tts_lang: str,
        transcription_lang: str,
        voice: str,
    ) -> None:
        msg: dict[str, Any] = {
            "type": "language",
            "ttsLanguage": tts_lang,
            "transcriptionLanguage": transcription_lang,
        }
        if voice:
            msg["voice"] = voice
        await send(msg)

    async def _handle_callback_flow(
        self,
        session: RelaySession,
        utterance: str,
        send: SendJson,
    ) -> bool:
        if not session.intake_step:
            return False
        is_es = session.lang.lower().startswith("es")
        clean = scrub_secrets(utterance.strip())
        if clean.lower() in {"cancel", "never mind", "nevermind", "stop", "cancelar"}:
            session.intake_step = None
            session.intake_name = ""
            session.intake_reason = ""
            reply = (
                "No problem, I cancelled the callback request. How else can I help?"
                if not is_es
                else "No hay problema, cancelé la solicitud de llamada. ¿En qué más puedo ayudarte?"
            )
            await self._send_text(send, reply, session, last=True)
            session.history.append({"role": "assistant", "content": reply})
            return True

        if session.intake_step == "name":
            session.intake_name = clean[:80]
            session.intake_step = "reason"
            reply = (
                f"Thanks, {session.intake_name}. Briefly, what would you like Daniel's team to follow up about?"
                if not is_es
                else f"Gracias, {session.intake_name}. Brevemente, ¿sobre qué tema te gustaría que te devolvamos la llamada?"
            )
            await self._send_text(send, reply, session, last=True)
            session.history.append({"role": "assistant", "content": reply})
            return True

        if session.intake_step == "reason":
            session.intake_reason = clean[:240]
            session.intake_step = "time"
            reply = (
                "Got it. What time of day works best for a callback?"
                if not is_es
                else "Perfecto. ¿Qué horario te viene mejor para recibir la llamada?"
            )
            await self._send_text(send, reply, session, last=True)
            session.history.append({"role": "assistant", "content": reply})
            return True

        if session.intake_step == "time":
            saved = self.intake_store.save_callback(
                call_sid=session.call_sid,
                caller_phone=session.caller_phone,
                name=session.intake_name,
                reason=session.intake_reason,
                preferred_time=clean[:80],
                lang=session.lang,
            )
            session.tool_calls += 1
            session.intake_step = None
            session.intake_name = ""
            session.intake_reason = ""
            self.ledger.append(
                "tool_callback_saved",
                session.call_sid,
                session.mode,
                {"callback_id": saved["id"], "caller_masked": saved["caller_masked"]},
            )
            reply = (
                f"Your callback request is saved under reference {saved['id']}. "
                "Thank you for calling Zen Hypnosis. Anything else I can help with today?"
                if not is_es
                else f"Tu solicitud de llamada quedó guardada con referencia {saved['id']}. "
                "Gracias por llamar a Zen Hypnosis. ¿Puedo ayudarte con algo más?"
            )
            await self._send_text(send, reply, session, last=True)
            session.history.append({"role": "assistant", "content": reply})
            return True

        return False

    async def _switch_npc(self, session: RelaySession, key: str, send: SendJson) -> None:
        char = NPC_CHARACTERS[key]
        session.active_npc = key
        session.last_speaker_label = char.display_name
        session.tool_calls += 1
        voice = self.settings.npc_voices.get(key, self.settings.tts_voice_en)
        await self._send_language(send, "en-US", "en-US", voice)
        self.ledger.append(
            "npc_switched",
            session.call_sid,
            session.mode,
            {"character": char.key, "voice": voice},
        )
        intro = f"{char.display_name} here. {char.role}. What are we working on?"
        await self._send_text(send, intro, session, last=True)
        session.history.append({"role": "assistant", "content": f"[{char.display_name}] {intro}"})
        session.trim_history()

    async def _stream_llm_reply(
        self,
        session: RelaySession,
        send: SendJson,
    ) -> None:
        t0 = time.perf_counter()
        if session.mode == "npc":
            char = NPC_CHARACTERS[session.active_npc]
            sys_prompt = char.system_prompt
            speaker_prefix = f"[{char.display_name}] "
            session.last_speaker_label = char.display_name
        else:
            lang_hint = (
                "Respond ONLY in clear, natural Spanish."
                if session.lang.lower().startswith("es")
                else "Respond in clear, natural English."
            )
            sys_prompt = f"{AGENT_SYSTEM_PROMPT}\n{lang_hint}"
            speaker_prefix = ""
            session.last_speaker_label = "assistant"

        messages = [{"role": "system", "content": sys_prompt}, *session.history[-12:]]
        provider_label, token_stream = await self.streamer.stream(messages, max_tokens=160, temperature=0.6)
        if not token_stream:
            honest = (
                "I'm sorry — my live AI model is temporarily unavailable right now. "
                "You can still press 1 for a guided breathing reset, 2 for Zen Hypnosis info, or 3 to save a callback request."
                if session.mode == "agent"
                else "Sorry — the Triad's live AI provider is temporarily unavailable right now. Please try again in a moment."
            )
            self.ledger.append("llm_unavailable", session.call_sid, session.mode, {"reason": "no_provider_ready"})
            await self._send_text(send, honest, session, last=True)
            session.history.append({"role": "assistant", "content": f"{speaker_prefix}{honest}"})
            return

        session.last_assistant_buffer = ""
        first_seen = False
        try:
            async for tok in token_stream:
                if not first_seen:
                    ttfb = round((time.perf_counter() - t0) * 1000.0, 1)
                    session.ttfb_samples_ms.append(ttfb)
                    self.all_ttfb_ms.append(ttfb)
                    if len(self.all_ttfb_ms) > 200:
                        self.all_ttfb_ms = self.all_ttfb_ms[-200:]
                    first_seen = True
                session.last_assistant_buffer += tok
                await send({"type": "text", "token": tok, "last": False})
            # Signal end of talk cycle cleanly.
            await send({"type": "text", "token": "", "last": True})
        except asyncio.CancelledError:
            # Caller interrupted mid-stream; do not emit last=True after cancel.
            raise
        finally:
            total_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            self.ledger.append(
                "llm_turn_completed",
                session.call_sid,
                session.mode,
                {
                    "provider": provider_label,
                    "speaker": session.last_speaker_label,
                    "ttfb_ms": session.ttfb_samples_ms[-1] if session.ttfb_samples_ms else None,
                    "total_ms": total_ms,
                    "chars": len(session.last_assistant_buffer),
                },
            )

        if session.last_assistant_buffer.strip():
            cleaned_buf = re.sub(r"^\s*\[(?:Atom|Evening|Ara)\]\s*:?\s*", "", session.last_assistant_buffer.strip(), flags=re.I)
            session.history.append(
                {"role": "assistant", "content": f"{speaker_prefix}{cleaned_buf}"}
            )
            session.trim_history()

    async def handle_event(
        self,
        session: RelaySession,
        event: dict[str, Any],
        send: SendJson,
        active_task_ref: dict[str, asyncio.Task[None] | None],
    ) -> bool:
        """Process one ConversationRelay event. Return False to close the session."""
        etype = str(event.get("type", "")).lower()

        if etype == "setup":
            session.session_id = str(event.get("sessionId") or session.session_id)
            session.call_sid = str(event.get("callSid") or session.call_sid)
            session.caller_phone = str(event.get("from") or "")
            params = event.get("customParameters") or {}
            req_mode = str(params.get("mode", "")).strip().lower()
            if req_mode in {"agent", "npc"}:
                session.mode = req_mode
            self.total_sessions += 1
            self.ledger.append(
                "call_setup",
                session.call_sid,
                session.mode,
                {"caller_masked": mask_phone(session.caller_phone), "lang": session.lang},
            )
            return True

        if etype == "interrupt":
            task = active_task_ref.get("task")
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                active_task_ref["task"] = None
            spoken = str(event.get("utteranceUntilInterrupt") or "").strip()
            session.interrupts += 1
            self.total_interrupts += 1
            # Synchronize memory to ONLY what the caller actually heard.
            if session.history and session.history[-1].get("role") == "assistant":
                prefix = f"[{session.last_speaker_label}] " if session.mode == "npc" else ""
                if spoken:
                    session.history[-1]["content"] = f"{prefix}{spoken} [interrupted]"
                else:
                    session.history.pop()
            session.last_assistant_buffer = spoken
            self.ledger.append(
                "caller_interrupt",
                session.call_sid,
                session.mode,
                {"spoken_chars": len(spoken)},
            )
            return True

        if etype == "dtmf":
            digit = str(event.get("digit") or "").strip()
            self.ledger.append("dtmf", session.call_sid, session.mode, {"digit": digit})
            if digit == "*":
                session.mode = "npc" if session.mode == "agent" else "agent"
                session.intake_step = None
                if session.mode == "npc":
                    await self._switch_npc(session, session.active_npc, send)
                else:
                    await self._send_language(send, "en-US", "en-US", self.settings.tts_voice_en)
                    msg = "Switched back to Zen Hypnosis calm intake. Press 1 for breathing, 2 for info, or 3 for a callback."
                    await self._send_text(send, msg, session, last=True)
                return True

            if session.mode == "npc":
                target = NPC_DTMF_MAP.get(digit)
                if target:
                    await self._switch_npc(session, target, send)
                    return True
                if digit == "4":
                    spot = NPC_SPONSOR_SPOTS.get(session.active_npc, NPC_SPONSOR_SPOTS["atom"])
                    session.tool_calls += 1
                    self.ledger.append("tool_promo_spot", session.call_sid, session.mode, {"character": session.active_npc})
                    await self._send_text(send, spot, session, last=True)
                    session.history.append({"role": "assistant", "content": f"[{NPC_CHARACTERS[session.active_npc].display_name}] {spot}"})
                    return True
                await self._send_text(
                    send,
                    "Press 1 for Atom, 2 for Evening, 3 for Ara, 4 for a Zen Hypnosis shoutout, or star to return to the hotline.",
                    session,
                    last=True,
                )
                return True

            # Agent mode DTMF shortcuts
            is_es = session.lang.lower().startswith("es")
            if digit == "1":
                session.tool_calls += 1
                await self._send_text(send, BOX_BREATHING_ES if is_es else BOX_BREATHING_EN, session, last=True)
            elif digit == "2":
                session.tool_calls += 1
                await self._send_text(send, ZEN_HYPNOSIS_INFO_ES if is_es else ZEN_HYPNOSIS_INFO_EN, session, last=True)
            elif digit in {"3", "0"}:
                session.intake_step = "name"
                await self._send_text(
                    send,
                    "I'd be glad to queue a callback. What first name should I put on the request?"
                    if not is_es
                    else "Con gusto registro tu llamada. ¿Qué nombre debo anotar?",
                    session,
                    last=True,
                )
            elif digit == "4":
                session.tool_calls += 1
                self.ledger.append("tool_promo_spot", session.call_sid, session.mode, {"lang": session.lang})
                await self._send_text(send, ZEN_SPOT_AGENT_ES if is_es else ZEN_SPOT_AGENT_EN, session, last=True)
            elif digit == "9":
                if is_es:
                    session.lang = "en-US"
                    await self._send_language(send, "en-US", "en-US", self.settings.tts_voice_en)
                    await self._send_text(send, "Switched to English. How can I help you today?", session, last=True)
                else:
                    session.lang = "es-ES"
                    await self._send_language(send, "es-ES", "es-ES", self.settings.tts_voice_es)
                    await self._send_text(send, "Cambiado a español. ¿Cómo puedo ayudarte hoy?", session, last=True)
                session.tool_calls += 1
            else:
                await self._send_text(
                    send,
                    "Press 1 for a breathing reset, 2 for nonprofit info, 3 for a callback, 9 for Spanish, or star for the Triad room.",
                    session,
                    last=True,
                )
            return True

        if etype == "prompt":
            if event.get("last") is False:
                return True
            utterance = str(event.get("voicePrompt") or "").strip()
            if not utterance:
                return True
            if event.get("lang"):
                session.lang = str(event["lang"])

            session.turns += 1
            self.total_turns += 1

            # 1) Deterministic pre-LLM safety & prompt-injection guardrails.
            flag, safety_reply = check_safety(utterance, session.lang)
            if flag and safety_reply:
                self.total_safety_blocks += 1
                self.ledger.append("safety_guardrail", session.call_sid, session.mode, {"flag": flag})
                await self._send_text(send, safety_reply, session, last=True)
                session.history.append({"role": "assistant", "content": safety_reply})
                return True

            # 2) Active callback intake state machine (Agent mode).
            if session.mode == "agent" and await self._handle_callback_flow(session, utterance, send):
                return True

            # 3) NPC character switching or sponsor shoutout by voice.
            if session.mode == "npc":
                target_npc = detect_npc_switch(utterance)
                if target_npc and target_npc != session.active_npc:
                    session.history.append({"role": "user", "content": scrub_secrets(utterance)})
                    await self._switch_npc(session, target_npc, send)
                    return True
                if detect_promo_request(utterance):
                    spot = NPC_SPONSOR_SPOTS.get(session.active_npc, NPC_SPONSOR_SPOTS["atom"])
                    session.tool_calls += 1
                    self.ledger.append("tool_promo_spot", session.call_sid, session.mode, {"character": session.active_npc})
                    await self._send_text(send, spot, session, last=True)
                    session.history.append({"role": "assistant", "content": f"[{NPC_CHARACTERS[session.active_npc].display_name}] {spot}"})
                    return True
            else:
                # 4) Agent deterministic tools.
                tool = detect_agent_tool(utterance)
                is_es = session.lang.lower().startswith("es")
                if tool == "switch_es":
                    session.lang = "es-ES"
                    session.tool_calls += 1
                    await self._send_language(send, "es-ES", "es-ES", self.settings.tts_voice_es)
                    await self._send_text(send, "Listo, ahora te atiendo en español. ¿Cómo puedo ayudarte?", session, last=True)
                    return True
                if tool == "switch_en":
                    session.lang = "en-US"
                    session.tool_calls += 1
                    await self._send_language(send, "en-US", "en-US", self.settings.tts_voice_en)
                    await self._send_text(send, "Sure, switching to English. How can I help?", session, last=True)
                    return True
                if tool == "end_call":
                    farewell = (
                        "Take care, visit zenhypnosis.org anytime, and thank you for calling Zen Hypnosis. Goodbye."
                        if not is_es
                        else "Cuídate, visita zenhypnosis.org cuando quieras y gracias por llamar a Zen Hypnosis. Hasta luego."
                    )
                    await self._send_text(send, farewell, session, last=True)
                    handoff = json.dumps({"mode": session.mode, "turns": session.turns, "interrupts": session.interrupts})
                    await send({"type": "end", "handoffData": handoff})
                    self.ledger.append("call_end_requested", session.call_sid, session.mode, {"turns": session.turns})
                    return False
                if tool == "promo_spot":
                    session.tool_calls += 1
                    self.ledger.append("tool_promo_spot", session.call_sid, session.mode, {"lang": session.lang})
                    await self._send_text(send, ZEN_SPOT_AGENT_ES if is_es else ZEN_SPOT_AGENT_EN, session, last=True)
                    return True
                if tool == "callback_start":
                    session.intake_step = "name"
                    session.tool_calls += 1
                    msg = (
                        "Happy to arrange a callback. What first name should I note?"
                        if not is_es
                        else "Con gusto coordino una llamada. ¿Qué nombre debo anotar?"
                    )
                    await self._send_text(send, msg, session, last=True)
                    return True
                if tool == "box_breathing":
                    session.tool_calls += 1
                    await self._send_text(send, BOX_BREATHING_ES if is_es else BOX_BREATHING_EN, session, last=True)
                    self.ledger.append("tool_box_breathing", session.call_sid, session.mode, {"lang": session.lang})
                    return True
                if tool == "zen_info":
                    session.tool_calls += 1
                    await self._send_text(send, ZEN_HYPNOSIS_INFO_ES if is_es else ZEN_HYPNOSIS_INFO_EN, session, last=True)
                    self.ledger.append("tool_zen_info", session.call_sid, session.mode, {"lang": session.lang})
                    return True

            # 5) Live streaming LLM response (cancelable on barge-in interrupt).
            session.history.append({"role": "user", "content": scrub_secrets(utterance)})
            session.trim_history()
            old_task = active_task_ref.get("task")
            if old_task and not old_task.done():
                old_task.cancel()
            active_task_ref["task"] = asyncio.create_task(self._stream_llm_reply(session, send))
            return True

        if etype == "error":
            desc = scrub_secrets(str(event.get("description") or "unknown"))[:160]
            self.ledger.append("twilio_error", session.call_sid, session.mode, {"description": desc})
            return True

        return True

    def metrics_snapshot(self) -> dict[str, Any]:
        avg_ttfb = (
            round(sum(self.all_ttfb_ms) / len(self.all_ttfb_ms), 1)
            if self.all_ttfb_ms
            else None
        )
        return {
            "total_sessions": self.total_sessions,
            "total_turns": self.total_turns,
            "total_interrupts": self.total_interrupts,
            "total_safety_blocks": self.total_safety_blocks,
            "avg_ttfb_ms": avg_ttfb,
        }
