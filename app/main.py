"""FastAPI server for Twilio Voice Triad (ConversationRelay Agent + NPC)."""

from __future__ import annotations

import asyncio
import hmac
import json
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode
from xml.sax.saxutils import quoteattr

from fastapi import FastAPI, Header, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from twilio.request_validator import RequestValidator
from twilio.rest import Client as TwilioClient

from app import __version__
from app.audit_ledger import CallAuditLedger
from app.config import Settings, load_settings
from app.intake_store import IntakeStore
from app.modes import WELCOME_AGENT_EN, WELCOME_NPC_EN
from app.relay_engine import ConversationRelayEngine, RelaySession
from app.voicebox_bridge import VoiceboxBridge

STATIC_DIR = Path(__file__).parent / "static"


def _resolve_public_host(headers: Any, url_host: str, settings: Settings) -> str:
    if settings.public_host:
        return settings.public_host.replace("https://", "").replace("http://", "").replace("wss://", "").replace("ws://", "").rstrip("/")
    fwd = headers.get("x-forwarded-host")
    if fwd:
        return fwd.split(",")[0].strip()
    return headers.get("host") or url_host


def _resolve_ws_url(request_or_ws: Any, mode: str, settings: Settings) -> str:
    host = _resolve_public_host(request_or_ws.headers, request_or_ws.url.netloc, settings)
    fwd_proto = (request_or_ws.headers.get("x-forwarded-proto") or request_or_ws.url.scheme).split(",")[0].strip().lower()
    ws_scheme = "wss" if fwd_proto in {"https", "wss"} or settings.public_host else "ws"
    return f"{ws_scheme}://{host}/ws/relay?mode={mode}"


def build_twiml(ws_url: str, mode: str, settings: Settings) -> str:
    welcome = WELCOME_NPC_EN if mode == "npc" else WELCOME_AGENT_EN
    tts_provider = settings.tts_provider
    voice = settings.npc_voices.get("atom", settings.tts_voice_en) if mode == "npc" else settings.tts_voice_en
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        "  <Connect>\n"
        f"    <ConversationRelay\n"
        f"      url={quoteattr(ws_url)}\n"
        f"      welcomeGreeting={quoteattr(welcome)}\n"
        f"      ttsProvider={quoteattr(tts_provider)}\n"
        f"      voice={quoteattr(voice)}\n"
        '      interruptible="any"\n'
        '      preemptible="true"\n'
        '      dtmfDetection="true">\n'
        f'      <Parameter name="mode" value={quoteattr(mode)} />\n'
        "    </ConversationRelay>\n"
        "  </Connect>\n"
        "</Response>"
    )


class SimulateRequest(BaseModel):
    mode: str = Field(default="agent")
    utterance: str = Field(default="", max_length=600)
    dtmf: str = Field(default="", max_length=4)
    lang: str = Field(default="en-US", max_length=16)


class OutboundRequest(BaseModel):
    to: str = Field(..., min_length=8, max_length=20)
    mode: str = Field(default="agent")


class VoiceboxSpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=1200)
    character: str = Field(default="ara", max_length=32)
    lang: str = Field(default="en-US", max_length=16)


def _build_voicebox_play_twiml(
    audio_url: str | None,
    fallback_text: str,
    action_url: str,
) -> str:
    """Twilio <Play> + <Gather bargeIn='true'> TwiML using 100% local Voicebox WAVs."""
    from xml.sax.saxutils import escape

    media_xml = (
        f"    <Play>{escape(audio_url)}</Play>\n"
        if audio_url
        else f"    <Say>{escape(fallback_text)}</Say>\n"
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f'  <Gather input="speech dtmf" action={quoteattr(action_url)} method="POST" timeout="6" speechTimeout="auto" bargeIn="true">\n'
        f"{media_xml}"
        "  </Gather>\n"
        f'  <Redirect method="POST">{escape(action_url)}</Redirect>\n'
        "</Response>"
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    ledger = CallAuditLedger(cfg.data_dir / "call_audit_ledger.jsonl", hmac_key=cfg.ledger_hmac_key)
    intake_store = IntakeStore(cfg.data_dir / "callbacks.jsonl")
    engine = ConversationRelayEngine(cfg, ledger, intake_store)
    voicebox = VoiceboxBridge(cfg)
    vb_sessions: dict[str, RelaySession] = {}
    vb_jobs: dict[str, dict[str, Any]] = {}

    app = FastAPI(title="Twilio Voice Triad", version=__version__)
    app.state.settings = cfg
    app.state.ledger = ledger
    app.state.intake_store = intake_store
    app.state.engine = engine
    app.state.voicebox = voicebox

    def _validate_http_signature(request: Request, form_params: dict[str, str]) -> bool:
        if not cfg.twilio_auth_token:
            return cfg.allow_unsigned_dev
        sig = request.headers.get("x-twilio-signature", "")
        if not sig:
            return False
        host = _resolve_public_host(request.headers, request.url.netloc, cfg)
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip().lower()
        url = f"{proto}://{host}{request.url.path}"
        if request.url.query:
            url = f"{url}?{request.url.query}"
        validator = RequestValidator(cfg.twilio_auth_token)
        return validator.validate(url, form_params, sig)

    def _validate_ws_signature(ws: WebSocket) -> bool:
        if not cfg.twilio_auth_token:
            return cfg.allow_unsigned_dev
        sig = ws.headers.get("x-twilio-signature", "")
        if not sig:
            return False
        host = _resolve_public_host(ws.headers, ws.url.netloc, cfg)
        fwd_proto = (ws.headers.get("x-forwarded-proto") or ws.url.scheme).split(",")[0].strip().lower()
        ws_scheme = "wss" if fwd_proto in {"https", "wss"} or cfg.public_host else "ws"
        url = f"{ws_scheme}://{host}{ws.url.path}"
        if ws.url.query:
            url = f"{url}?{ws.url.query}"
        validator = RequestValidator(cfg.twilio_auth_token)
        return validator.validate(url, {}, sig)

    def _require_admin(authorization: str | None) -> None:
        if not cfg.outbound_admin_key:
            raise HTTPException(status_code=503, detail="OUTBOUND_ADMIN_KEY is not configured")
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing bearer token")
        token = authorization[7:].strip()
        if not hmac.compare_digest(token, cfg.outbound_admin_key):
            raise HTTPException(status_code=403, detail="Invalid bearer token")

    @app.get("/", response_class=HTMLResponse)
    async def dashboard() -> HTMLResponse:
        html_path = STATIC_DIR / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "config": cfg.public_summary(),
            "metrics": engine.metrics_snapshot(),
            "ledger_verified": ledger.verify_chain()["verified"],
        }

    @app.get("/api/metrics")
    async def api_metrics() -> dict[str, Any]:
        return {
            "version": __version__,
            "config": cfg.public_summary(),
            "metrics": engine.metrics_snapshot(),
            "recent_events": ledger.recent(20),
        }

    @app.get("/api/ledger/verify")
    async def api_ledger_verify() -> dict[str, Any]:
        return ledger.verify_chain()

    @app.get("/api/intake")
    async def api_intake(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_admin(authorization)
        return {"callbacks": intake_store.list_callbacks(50)}

    async def _twiml_handler(request: Request, selected_mode: str) -> Response:
        mode = selected_mode if selected_mode in {"agent", "npc"} else cfg.voice_mode
        form_data: dict[str, str] = {}
        if request.method == "POST":
            ctype = (request.headers.get("content-type") or "").lower()
            raw_body = (await request.body()).decode("utf-8", errors="ignore")
            if "application/x-www-form-urlencoded" in ctype or ("=" in raw_body and "multipart/" not in ctype):
                form_data = {k: v for k, v in parse_qsl(raw_body, keep_blank_values=True)}
            elif raw_body:
                raw_form = await request.form()
                form_data = {str(k): str(v) for k, v in raw_form.items()}
        if not _validate_http_signature(request, form_data):
            ledger.append("signature_rejected", form_data.get("CallSid", "http"), mode, {"path": request.url.path})
            return Response(content="Forbidden: invalid Twilio signature", status_code=403)
        ws_url = _resolve_ws_url(request, mode, cfg)
        xml = build_twiml(ws_url, mode, cfg)
        return Response(content=xml, media_type="application/xml")

    @app.api_route("/twiml", methods=["GET", "POST"])
    async def twiml_default(request: Request, mode: str = Query(default="")) -> Response:
        return await _twiml_handler(request, mode.strip().lower() or cfg.voice_mode)

    @app.api_route("/twiml/agent", methods=["GET", "POST"])
    async def twiml_agent(request: Request) -> Response:
        return await _twiml_handler(request, "agent")

    @app.api_route("/twiml/npc", methods=["GET", "POST"])
    async def twiml_npc(request: Request) -> Response:
        return await _twiml_handler(request, "npc")

    @app.websocket("/ws/relay")
    async def ws_relay(ws: WebSocket, mode: str = Query(default="")) -> None:
        if not _validate_ws_signature(ws):
            ledger.append("ws_signature_rejected", "ws", mode or cfg.voice_mode, {"path": "/ws/relay"})
            await ws.close(code=1008)
            return

        await ws.accept()
        active_mode = mode.strip().lower() if mode.strip().lower() in {"agent", "npc"} else cfg.voice_mode
        session = RelaySession(mode=active_mode)
        active_task_ref: dict[str, asyncio.Task[None] | None] = {"task": None}
        send_lock = asyncio.Lock()

        async def send_json(payload: dict[str, Any]) -> None:
            async with send_lock:
                await ws.send_text(json.dumps(payload, ensure_ascii=False))

        try:
            while True:
                raw = await ws.receive_text()
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                keep_open = await engine.handle_event(session, event, send_json, active_task_ref)
                if not keep_open:
                    break
        except WebSocketDisconnect:
            pass
        finally:
            task = active_task_ref.get("task")
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            ledger.append(
                "call_closed",
                session.call_sid,
                session.mode,
                {
                    "turns": session.turns,
                    "interrupts": session.interrupts,
                    "tool_calls": session.tool_calls,
                },
            )

    @app.post("/api/simulate")
    async def api_simulate(req: SimulateRequest) -> JSONResponse:
        """Zero-Twilio local simulator exercising the real ConversationRelay engine."""
        mode = req.mode.strip().lower() if req.mode.strip().lower() in {"agent", "npc"} else cfg.voice_mode
        session = RelaySession(mode=mode, call_sid="CA_SIM001", session_id="VX_SIM001", lang=req.lang)
        active_task_ref: dict[str, asyncio.Task[None] | None] = {"task": None}
        emitted: list[dict[str, Any]] = []

        async def collect(payload: dict[str, Any]) -> None:
            emitted.append(payload)

        await engine.handle_event(
            session,
            {"type": "setup", "callSid": "CA_SIM001", "sessionId": "VX_SIM001", "from": "+15550000123", "customParameters": {"mode": mode}},
            collect,
            active_task_ref,
        )
        if req.dtmf:
            await engine.handle_event(session, {"type": "dtmf", "digit": req.dtmf}, collect, active_task_ref)
        if req.utterance:
            await engine.handle_event(
                session,
                {"type": "prompt", "voicePrompt": req.utterance, "lang": req.lang, "last": True},
                collect,
                active_task_ref,
            )
            task = active_task_ref.get("task")
            if task:
                await asyncio.wait_for(task, timeout=20.0)

        spoken = "".join(str(m.get("token", "")) for m in emitted if m.get("type") == "text")
        return JSONResponse(
            {
                "mode": session.mode,
                "active_npc": session.active_npc if session.mode == "npc" else None,
                "lang": session.lang,
                "spoken_reply": spoken,
                "frames": emitted,
                "ttfb_ms": session.ttfb_samples_ms[-1] if session.ttfb_samples_ms else None,
                "ledger_verified": ledger.verify_chain()["verified"],
            }
        )

    @app.get("/api/voicebox/status")
    async def api_voicebox_status() -> dict[str, Any]:
        st = await voicebox.status()
        st["cached_count"] = len(voicebox.cached_manifest())
        return st

    @app.get("/api/voicebox/cached")
    async def api_voicebox_cached() -> dict[str, Any]:
        return {"clips": voicebox.cached_manifest()}

    @app.post("/api/voicebox/speak")
    async def api_voicebox_speak(req: VoiceboxSpeakRequest) -> Response:
        res = await voicebox.synthesize(req.text, character=req.character, lang=req.lang)
        if not res.get("ok"):
            raise HTTPException(status_code=503, detail=str(res.get("error") or "Voicebox synthesis failed"))
        return FileResponse(
            path=str(res["wav_path"]),
            media_type="audio/wav",
            headers={
                "X-Voicebox-Cache": "hit" if res.get("cached") else "miss",
                "X-Voicebox-Latency-Ms": str(res.get("latency_ms")),
                "X-Voicebox-Engine": str(res.get("engine")),
                "X-Voicebox-Character": str(res.get("character")),
            },
        )

    @app.get("/api/voicebox/audio/{cache_key}")
    async def api_voicebox_audio(cache_key: str) -> Response:
        path = voicebox.cached_wav_path(cache_key)
        if not path:
            raise HTTPException(status_code=404, detail="Cached audio not found")
        return FileResponse(path=str(path), media_type="audio/wav")

    @app.api_route("/twiml/voicebox", methods=["GET", "POST"])
    async def twiml_voicebox(request: Request, mode: str = Query(default="")) -> Response:
        """Option B Twilio webhook: serves real cloned voices via <Play> + <Gather> (never blocks >15s)."""
        selected = mode.strip().lower() if mode.strip().lower() in {"agent", "npc"} else cfg.voice_mode
        form_data: dict[str, str] = {}
        if request.method == "POST":
            raw_body = (await request.body()).decode("utf-8", errors="ignore")
            if "=" in raw_body:
                form_data = {k: v for k, v in parse_qsl(raw_body, keep_blank_values=True)}
        if not _validate_http_signature(request, form_data):
            ledger.append("signature_rejected", form_data.get("CallSid", "vb"), selected, {"path": "/twiml/voicebox"})
            return Response(content="Forbidden: invalid Twilio signature", status_code=403)
        call_sid = form_data.get("CallSid") or "vb_sim"
        vb_sessions[call_sid] = RelaySession(mode=selected, call_sid=call_sid, caller_phone=form_data.get("From", ""))
        greeting = WELCOME_NPC_EN if selected == "npc" else WELCOME_AGENT_EN
        speaker = "atom" if selected == "npc" else "ara"

        # Wake Modal T4 GPU in the background while the greeting plays!
        asyncio.create_task(voicebox.warmup())
        # Only use disk-cached greeting immediately (<20ms); otherwise <Say> instantly and let GPU finish warming.
        try:
            synth = await asyncio.wait_for(
                voicebox.synthesize(greeting, character=speaker, lang="en-US", timeout_s=8.0),
                timeout=8.5,
            )
        except Exception:
            synth = {"ok": False}
        host = _resolve_public_host(request.headers, request.url.netloc, cfg)
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip().lower()
        base_http = f"{proto}://{host}"
        audio_url = f"{base_http}/api/voicebox/audio/{synth['cache_key']}" if synth.get("ok") else None
        action_url = f"{base_http}/api/voicebox/turn?mode={selected}"
        return Response(content=_build_voicebox_play_twiml(audio_url, greeting, action_url), media_type="application/xml")

    def _build_wait_twiml(poll_url: str, say_hint: str | None = None) -> str:
        from xml.sax.saxutils import escape

        hint = f"  <Say>{escape(say_hint)}</Say>\n" if say_hint else ""
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            "<Response>\n"
            f"{hint}"
            '  <Pause length="2"/>\n'
            f'  <Redirect method="POST">{escape(poll_url)}</Redirect>\n'
            "</Response>"
        )

    async def _run_voicebox_job(job_id: str, session: RelaySession, digit: str, speech: str) -> None:
        job = vb_jobs[job_id]
        emitted: list[dict[str, Any]] = []
        active_task_ref: dict[str, asyncio.Task[None] | None] = {"task": None}

        async def collect(payload: dict[str, Any]) -> None:
            emitted.append(payload)

        try:
            if digit:
                await engine.handle_event(session, {"type": "dtmf", "digit": digit}, collect, active_task_ref)
            elif speech:
                await engine.handle_event(
                    session, {"type": "prompt", "voicePrompt": speech, "lang": session.lang, "last": True}, collect, active_task_ref
                )
                task = active_task_ref.get("task")
                if task:
                    await asyncio.wait_for(task, timeout=25.0)
            else:
                emitted.append({"type": "text", "token": "Take your time — I'm listening whenever you're ready.", "last": True})

            reply_text = "".join(str(m.get("token", "")) for m in emitted if m.get("type") == "text").strip()
            import re as _re
            reply_text = _re.sub(r"^(?:\s*\[(?:Atom|Evening|Ara)\]\s*:?\s*)+", "", reply_text, flags=_re.I).strip()
            if any(m.get("type") == "end" for m in emitted):
                job.update({"done": True, "end": True, "reply_text": reply_text, "audio_key": None, "mode": session.mode})
                return
            speaker = session.active_npc if session.mode == "npc" else "ara"
            synth = await voicebox.synthesize(reply_text, character=speaker, lang=session.lang, timeout_s=95.0)
            job.update(
                {
                    "done": True,
                    "end": False,
                    "reply_text": reply_text,
                    "audio_key": synth.get("cache_key") if synth.get("ok") else None,
                    "mode": session.mode,
                    "speaker": speaker,
                }
            )
        except Exception as exc:
            job.update(
                {
                    "done": True,
                    "end": False,
                    "reply_text": "One moment, I ran into a snag — please try saying that again.",
                    "audio_key": None,
                    "error": type(exc).__name__,
                    "mode": session.mode,
                }
            )

    @app.post("/api/voicebox/turn")
    async def api_voicebox_turn(request: Request, mode: str = Query(default="")) -> Response:
        """Never exceeds Twilio's 15s limit: runs LLM+GPU in background and uses <Pause>/<Redirect> poll."""
        raw_body = (await request.body()).decode("utf-8", errors="ignore")
        form_data = {k: v for k, v in parse_qsl(raw_body, keep_blank_values=True)} if "=" in raw_body else {}
        selected = mode.strip().lower() if mode.strip().lower() in {"agent", "npc"} else cfg.voice_mode
        if not _validate_http_signature(request, form_data):
            ledger.append("signature_rejected", form_data.get("CallSid", "vb"), selected, {"path": "/api/voicebox/turn"})
            return Response(content="Forbidden: invalid Twilio signature", status_code=403)

        call_sid = form_data.get("CallSid") or "vb_sim"
        session = vb_sessions.setdefault(
            call_sid, RelaySession(mode=selected, call_sid=call_sid, caller_phone=form_data.get("From", ""))
        )
        digit = (form_data.get("Digits") or "").strip()
        speech = (form_data.get("SpeechResult") or "").strip()
        job_id = uuid.uuid4().hex[:12]
        vb_jobs[job_id] = {"done": False, "polls": 0, "call_sid": call_sid, "mode": session.mode}
        if len(vb_jobs) > 200:
            oldest = next(iter(vb_jobs))
            vb_jobs.pop(oldest, None)

        task = asyncio.create_task(_run_voicebox_job(job_id, session, digit, speech))
        # Fast path: wait up to 7s for warm GPU/cached turns to reply immediately without a <Pause>.
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=7.0)
        except asyncio.TimeoutError:
            pass

        host = _resolve_public_host(request.headers, request.url.netloc, cfg)
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip().lower()
        base_http = f"{proto}://{host}"
        return _render_voicebox_job(job_id, base_http)

    def _render_voicebox_job(job_id: str, base_http: str) -> Response:
        from xml.sax.saxutils import escape

        job = vb_jobs.get(job_id)
        if not job:
            return Response(content=_build_voicebox_play_twiml(None, "Sorry, I lost that turn. Please try again.", f"{base_http}/api/voicebox/turn"), media_type="application/xml")
        if not job.get("done"):
            job["polls"] = int(job.get("polls", 0)) + 1
            if job["polls"] > 35:
                vb_jobs.pop(job_id, None)
                return Response(content=_build_voicebox_play_twiml(None, "Still warming up the voice GPU — please try again in a second.", f"{base_http}/api/voicebox/turn?mode={job.get('mode','npc')}"), media_type="application/xml")
            hint = "Still thinking, one second." if job["polls"] == 2 else None
            return Response(content=_build_wait_twiml(f"{base_http}/api/voicebox/poll/{job_id}", say_hint=hint), media_type="application/xml")

        vb_jobs.pop(job_id, None)
        reply_text = str(job.get("reply_text") or "")
        if job.get("end"):
            vb_sessions.pop(str(job.get("call_sid") or ""), None)
            return Response(content=f'<?xml version="1.0" encoding="UTF-8"?><Response><Say>{escape(reply_text)}</Say><Hangup/></Response>', media_type="application/xml")
        audio_url = f"{base_http}/api/voicebox/audio/{job['audio_key']}" if job.get("audio_key") else None
        action_url = f"{base_http}/api/voicebox/turn?mode={job.get('mode','npc')}"
        return Response(content=_build_voicebox_play_twiml(audio_url, reply_text, action_url), media_type="application/xml")

    @app.post("/api/voicebox/poll/{job_id}")
    async def api_voicebox_poll(job_id: str, request: Request) -> Response:
        raw_body = (await request.body()).decode("utf-8", errors="ignore")
        form_data = {k: v for k, v in parse_qsl(raw_body, keep_blank_values=True)} if "=" in raw_body else {}
        if not _validate_http_signature(request, form_data):
            ledger.append("signature_rejected", form_data.get("CallSid", "vb"), "npc", {"path": f"/api/voicebox/poll/{job_id}"})
            return Response(content="Forbidden: invalid Twilio signature", status_code=403)
        host = _resolve_public_host(request.headers, request.url.netloc, cfg)
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme).split(",")[0].strip().lower()
        return _render_voicebox_job(job_id, f"{proto}://{host}")

    @app.post("/api/outbound")
    async def api_outbound(req: OutboundRequest, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        _require_admin(authorization)
        if not (cfg.twilio_account_sid and cfg.twilio_auth_token and cfg.twilio_phone_number):
            raise HTTPException(status_code=503, detail="Twilio credentials or TWILIO_PHONE_NUMBER missing")
        if not cfg.public_host:
            raise HTTPException(status_code=503, detail="PUBLIC_HOST must be set for outbound calls")
        mode = req.mode.strip().lower() if req.mode.strip().lower() in {"agent", "npc"} else cfg.voice_mode
        host = cfg.public_host.replace("https://", "").replace("http://", "").rstrip("/")
        twiml_url = f"https://{host}/twiml/{mode}?{urlencode({'src': 'outbound'})}"
        client = TwilioClient(cfg.twilio_account_sid, cfg.twilio_auth_token)
        call = client.calls.create(to=req.to, from_=cfg.twilio_phone_number, url=twiml_url)
        ledger.append("outbound_triggered", call.sid, mode, {"status": call.status})
        return {"call_sid_tail": call.sid[-6:], "status": call.status, "mode": mode}

    return app


app = create_app()
