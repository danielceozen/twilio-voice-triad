"""Optional local Voicebox (Qwen3-TTS / Chatterbox) bridge for 100% local cloned voices."""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx

from app.config import Settings

_SAFE_KEY_RE = re.compile(r"^vb_[a-z]+_[a-f0-9]{16}$")

# Character fallback order when a specific NPC profile isn't configured in Voicebox.
_PROFILE_ALIAS = {
    "atom": ("atom", "sol"),
    "evening": ("evening", "rue"),
    "ara": ("ara", "assistant"),
    "leo": ("leo", "atom"),
    "celtic": ("celtic", "evening", "atom"),
    "agent": ("ara", "evening", "atom"),
    "assistant": ("ara", "evening", "atom"),
}


class VoiceboxBridge:
    """Async HTTP client for a local Voicebox server with SHA-256 WAV disk caching."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.base_url = settings.voicebox_url.rstrip("/")
        self.modal_url = settings.modal_voice_url.rstrip("/")
        self.modal_key = settings.modal_voice_key
        self.cache_dir = Path(settings.data_dir) / "voicebox_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._profile_cache: dict[str, dict[str, str]] = {}
        self._profile_ts: float = 0.0

    def _norm_char(self, character: str | None) -> str:
        low = (character or "ara").strip().lower()
        for key in ("atom", "evening", "ara", "leo", "celtic"):
            if key in low:
                return key
        return "ara"

    def _cache_key(self, char_key: str, engine: str, text: str) -> str:
        # Include version tag so updated real Voicebox refs never collide with old cached clips.
        digest = hashlib.sha256(f"v3|{char_key}|{engine}|{text}".encode("utf-8")).hexdigest()[:16]
        return f"vb_{char_key}_{digest}"

    def cached_wav_path(self, cache_key: str) -> Path | None:
        if not _SAFE_KEY_RE.match(cache_key or ""):
            return None
        path = self.cache_dir / f"{cache_key}.wav"
        if path.exists() and path.stat().st_size > 500:
            return path
        return None

    async def status(self) -> dict[str, Any]:
        # Prefer Modal GPU endpoint status when configured.
        if self.modal_url:
            try:
                health_url = os.getenv("MODAL_HEALTH_URL", "").strip() or re.sub(
                    r"-speak(\.[a-z0-9-]+)?\.modal\.run$",
                    r"-health\1.modal.run",
                    self.modal_url,
                )
                async with httpx.AsyncClient(timeout=6.0) as client:
                    hr = await client.get(health_url)
                    if hr.is_success:
                        data = hr.json() if hr.content else {}
                        return {
                            "up": True,
                            "url": self.modal_url,
                            "backend": "modal_gpu",
                            "model_loaded": True,
                            "loaded_engines": [str(data.get("engine") or "chatterbox_turbo_gpu")],
                            "profiles": list(data.get("profiles") or []),
                        }
            except Exception:
                pass
        if not self.base_url:
            return {"up": False, "url": None, "loaded_engines": [], "profiles": []}
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                hr = await client.get(f"{self.base_url}/health")
                if not hr.is_success:
                    return {"up": False, "url": self.base_url, "loaded_engines": [], "profiles": []}
                hdata = hr.json() if hr.content else {}
                loaded: list[str] = []
                try:
                    mr = await client.get(f"{self.base_url}/models/status")
                    if mr.is_success:
                        for m in (mr.json() or {}).get("models") or []:
                            if m.get("loaded"):
                                loaded.append(str(m.get("model_name") or ""))
                except Exception:
                    pass
                profiles = await self._refresh_profiles(client)
                return {
                    "up": True,
                    "url": self.base_url,
                    "model_loaded": bool(hdata.get("model_loaded")) or bool(loaded),
                    "loaded_engines": loaded,
                    "profiles": sorted(profiles.keys()),
                }
        except Exception as exc:
            return {"up": False, "url": self.base_url, "error": type(exc).__name__, "loaded_engines": [], "profiles": []}

    async def _refresh_profiles(self, client: httpx.AsyncClient, force: bool = False) -> dict[str, dict[str, str]]:
        now = time.time()
        if self._profile_cache and not force and (now - self._profile_ts) < 120.0:
            return self._profile_cache
        out: dict[str, dict[str, str]] = {}
        try:
            r = await client.get(f"{self.base_url}/profiles", timeout=4.0)
            if r.is_success:
                for p in r.json() or []:
                    exact = str(p.get("name") or "")
                    low = exact.strip().lower()
                    pid = str(p.get("id") or "").strip()
                    if low and pid:
                        out[low] = {"id": pid, "name": exact.strip()}
                self._profile_cache = out
                self._profile_ts = now
        except Exception:
            pass
        return out or self._profile_cache

    async def _resolve_profile_id(self, client: httpx.AsyncClient, char_key: str) -> tuple[str | None, str]:
        # 1. Explicit env override takes precedence.
        env_id = self.settings.voicebox_profiles.get(char_key, "")
        if env_id:
            return env_id, char_key
        # 2. Live lookup on Voicebox /profiles (handles trailing whitespace cleanly).
        profiles = await self._refresh_profiles(client)
        for alias in _PROFILE_ALIAS.get(char_key, (char_key,)):
            if alias in profiles:
                return profiles[alias]["id"], profiles[alias]["name"]
        for name_key, info in profiles.items():
            if char_key in name_key:
                return info["id"], info["name"]
        return None, char_key

    async def _pick_engine(self, client: httpx.AsyncClient) -> str:
        pref = (self.settings.voicebox_engine or "auto").strip().lower()
        if pref and pref != "auto":
            return pref
        try:
            mr = await client.get(f"{self.base_url}/models/status", timeout=3.0)
            if mr.is_success:
                models = (mr.json() or {}).get("models") or []
                loaded_names = [str(m.get("model_name") or "").lower() for m in models if m.get("loaded")]
                for name in loaded_names:
                    if "turbo" in name and "chatter" in name:
                        return "chatterbox_turbo"
                    if "qwen" in name and "tts" in name:
                        return "qwen"
                # Prefer already-downloaded models over triggering a large download.
                avail_names = [str(m.get("model_name") or "").lower() for m in models if m.get("downloaded")]
                for name in avail_names:
                    if "turbo" in name and "chatter" in name:
                        return "chatterbox_turbo"
                for name in avail_names:
                    if "qwen" in name and "tts" in name:
                        return "qwen"
        except Exception:
            pass
        return "qwen"

    def cached_manifest(self) -> list[dict[str, Any]]:
        manifest_path = self.cache_dir / "manifest.json"
        if not manifest_path.exists():
            return []
        try:
            import json
            rows = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        out: list[dict[str, Any]] = []
        if isinstance(rows, list):
            for row in rows:
                ck = str(row.get("cache_key") or "")
                wp = self.cached_wav_path(ck)
                if wp is not None:
                    out.append({**row, "bytes": wp.stat().st_size, "ready": True})
        return out

    async def warmup(self) -> None:
        """Fire-and-forget Modal T4 health ping so cold GPU boots during the call greeting."""
        if not self.modal_url:
            return
        health_url = os.getenv("MODAL_HEALTH_URL", "").strip() or re.sub(
            r"-speak(\.[a-z0-9-]+)?\.modal\.run$",
            r"-health\1.modal.run",
            self.modal_url,
        )
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                await client.get(health_url)
        except Exception:
            pass

    async def synthesize(
        self,
        text: str,
        character: str = "ara",
        lang: str = "en-US",
        timeout_s: float = 120.0,
    ) -> dict[str, Any]:
        """Synthesize text to a cached WAV file via local Voicebox."""
        clean = (text or "").strip()
        if not clean:
            return {"ok": False, "error": "empty text"}
        char_key = self._norm_char(character)
        lang_code = "es" if (lang or "").lower().startswith("es") else "en"
        t0 = time.perf_counter()

        # 1. Check local disk cache BEFORE making any network call (instant offline replay!).
        for eng_hint in (
            ([self.settings.voicebox_engine] if self.settings.voicebox_engine and self.settings.voicebox_engine != "auto" else [])
            + ["chatterbox_turbo_gpu", "chatterbox_turbo", "qwen"]
        ):
            ck = self._cache_key(char_key, eng_hint, clean)
            cp = self.cached_wav_path(ck)
            if cp:
                return {
                    "ok": True,
                    "cache_key": ck,
                    "wav_path": cp,
                    "cached": True,
                    "character": char_key,
                    "engine": eng_hint,
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                }

        # 2. Try Modal Serverless GPU endpoint first when configured (fast T4 GPU, 24/7).
        if self.modal_url:
            try:
                headers = {"Content-Type": "application/json"}
                if self.modal_key:
                    headers["Authorization"] = f"Bearer {self.modal_key}"
                async with httpx.AsyncClient(timeout=max(30.0, timeout_s)) as client:
                    mr = await client.post(
                        self.modal_url,
                        json={"text": clean[:1200], "character": char_key, "lang": lang_code},
                        headers=headers,
                    )
                    if mr.is_success and len(mr.content) > 500:
                        ck = self._cache_key(char_key, "chatterbox_turbo_gpu", clean)
                        dest = self.cache_dir / f"{ck}.wav"
                        tmp = dest.with_suffix(".tmp")
                        tmp.write_bytes(mr.content)
                        os.replace(tmp, dest)
                        return {
                            "ok": True,
                            "cache_key": ck,
                            "wav_path": dest,
                            "cached": False,
                            "character": mr.headers.get("x-voice-character") or char_key,
                            "engine": mr.headers.get("x-voice-engine") or "chatterbox_turbo_gpu",
                            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                        }
                    return {"ok": False, "error": f"Modal GPU HTTP {mr.status_code}: {mr.text[:160]}"}
            except Exception as exc:
                return {"ok": False, "error": f"Modal GPU error ({type(exc).__name__}: {exc})"}

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                engine = await self._pick_engine(client)
                ck = self._cache_key(char_key, engine, clean)
                cp = self.cached_wav_path(ck)
                if cp:
                    return {
                        "ok": True,
                        "cache_key": ck,
                        "wav_path": cp,
                        "cached": True,
                        "character": char_key,
                        "engine": engine,
                        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                    }

                profile_id, resolved_name = await self._resolve_profile_id(client, char_key)
                if not profile_id:
                    return {"ok": False, "error": f"No Voicebox profile found for '{char_key}'"}

                body: dict[str, Any] = {
                    "profile_id": profile_id,
                    "text": clean[:1200],
                    "language": lang_code,
                    "engine": engine,
                }
                if engine == "qwen":
                    body["model_size"] = (
                        self.settings.voicebox_model_size
                        if self.settings.voicebox_model_size in {"0.6B", "1.7B"}
                        else "0.6B"
                    )
                headers = {
                    "X-Voicebox-Client-Id": resolved_name.title(),
                    "Content-Type": "application/json",
                }
                gr = await client.post(f"{self.base_url}/generate", json=body, headers=headers)
                if not gr.is_success:
                    return {"ok": False, "error": f"Voicebox /generate HTTP {gr.status_code}: {gr.text[:160]}"}
                gen_id = (gr.json() or {}).get("id")
                if not gen_id:
                    return {"ok": False, "error": "Voicebox did not return a generation id"}

                deadline = time.time() + max(10.0, timeout_s)
                audio_bytes: bytes | None = None
                while time.time() < deadline:
                    hr = await client.get(f"{self.base_url}/history/{gen_id}", timeout=5.0)
                    if hr.is_success:
                        row = hr.json() or {}
                        st = str(row.get("status") or "").lower()
                        if st in {"failed", "error", "cancelled", "canceled"}:
                            return {"ok": False, "error": str(row.get("error") or f"generation {st}")}
                        if st in {"completed", "complete", "done", "ready"}:
                            break
                    await asyncio.sleep(0.25)
                else:
                    return {"ok": False, "error": f"Voicebox generation timed out after {timeout_s:.0f}s"}

                for path in (f"/audio/{gen_id}", f"/history/{gen_id}/export-audio"):
                    ar = await client.get(f"{self.base_url}{path}", timeout=20.0)
                    ctype = (ar.headers.get("content-type") or "").lower()
                    if ar.is_success and len(ar.content) > 500 and "json" not in ctype:
                        audio_bytes = ar.content
                        break

                if not audio_bytes:
                    return {"ok": False, "error": "Voicebox completed but audio download failed"}

                dest = self.cache_dir / f"{ck}.wav"
                tmp = dest.with_suffix(".tmp")
                tmp.write_bytes(audio_bytes)
                os.replace(tmp, dest)
                return {
                    "ok": True,
                    "cache_key": ck,
                    "wav_path": dest,
                    "cached": False,
                    "character": resolved_name,
                    "engine": engine,
                    "latency_ms": round((time.perf_counter() - t0) * 1000.0, 1),
                }
        except Exception as exc:
            return {"ok": False, "error": f"Voicebox unreachable ({type(exc).__name__}: {exc})"}
