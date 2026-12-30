"""Serverless GPU voice-cloning worker on Modal (Chatterbox Turbo).

Keeps reference voice WAVs PRIVATE inside a Modal Volume (`zen-voice-refs`),
NEVER in Git. Protects synthesis behind `VOICE_API_KEY` (Modal Secret
`voice-triad-secret`) so only your server can invoke your GPU credits.

Usage:
  1. Upload your private voice clips to the Modal Volume (never committed):
       modal volume put zen-voice-refs ./refs/atom.wav /atom.wav
       modal volume put zen-voice-refs ./refs/evening.wav /evening.wav
       modal volume put zen-voice-refs ./refs/ara.wav /ara.wav
  2. Create a bearer secret (pick any strong random token):
       modal secret create voice-triad-secret VOICE_API_KEY=<your-random-token>
  3. Deploy:
       modal deploy modal_voicebox.py
"""

import hmac
import io
import os
import threading
import time
from pathlib import Path
from typing import Any

import modal

APP_NAME = "zen-voice-triad-gpu"
REFS_VOL_NAME = "zen-voice-refs"
CACHE_VOL_NAME = "chatterbox-hf-cache"
SECRET_NAME = "voice-triad-secret"
REFS_VERSION = "desktop-v3"

app = modal.App(APP_NAME)
refs_vol = modal.Volume.from_name(REFS_VOL_NAME, create_if_missing=True)
cache_vol = modal.Volume.from_name(CACHE_VOL_NAME, create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("ffmpeg", "libsndfile1")
    .pip_install(
        "torch==2.6.0",
        "torchaudio==2.6.0",
        "chatterbox-tts",
        "fastapi[standard]>=0.115.0",
        "numpy<2",
    )
    .env({"HF_HOME": "/hf_cache", "HUGGINGFACE_HUB_CACHE": "/hf_cache/hub"})
)

with image.imports():
    from fastapi import HTTPException, Request
    from fastapi.responses import Response
    import torchaudio as ta

VALID_CHARACTERS = ("atom", "evening", "ara", "leo", "celtic")


def _check_auth(auth_header: str | None) -> bool:
    expected = os.environ.get("VOICE_API_KEY", "").strip()
    if not expected:
        return False
    if not auth_header or not auth_header.startswith("Bearer "):
        return False
    token = auth_header[7:].strip()
    return hmac.compare_digest(token, expected)


@app.cls(
    image=image,
    gpu="T4",
    scaledown_window=300,
    timeout=120,
    volumes={"/refs": refs_vol, "/hf_cache": cache_vol},
    secrets=[modal.Secret.from_name(SECRET_NAME)],
)
class ChatterboxGPU:
    @modal.enter()
    def load_model(self) -> None:
        from chatterbox.tts_turbo import ChatterboxTurboTTS

        self._gen_lock = threading.Lock()
        self.model = ChatterboxTurboTTS.from_pretrained(device="cuda")
        self.sr = int(self.model.sr)
        self.conds_cache: dict[str, Any] = {}
        self.ref_paths: dict[str, str] = {}

        # Precompute speaker conditioning into GPU VRAM once at boot (avoids WAV reload per call).
        refs_vol.reload()
        for wav_file in sorted(Path("/refs").glob("*.wav")):
            key = wav_file.stem.replace("_adult_29s", "").strip().lower()
            # Prefer grown-up voice samples when both exist.
            if key in self.conds_cache and "adult" not in wav_file.stem.lower():
                continue
            self.ref_paths[key] = str(wav_file)
            self.model.prepare_conditionals(str(wav_file))
            self.conds_cache[key] = self.model.conds

        # Pre-warm CUDA kernels once at startup so callers never hit the 20s first-request spike.
        if self.conds_cache:
            first_key = next(iter(self.conds_cache))
            self.model.conds = self.conds_cache[first_key]
            _ = self.model.generate("Ready.")

        cache_vol.commit()

    def _pick_cached(self, character: str) -> tuple[str | None, Any | None]:
        key = (character or "ara").strip().lower()
        order = [key] + [c for c in ("ara", "evening", "atom") if c != key]
        for name in order:
            if name in self.conds_cache:
                return name, self.conds_cache[name]
        # Hot-reload in case a new ref WAV was uploaded after container boot.
        refs_vol.reload()
        for name in order:
            for candidate in (f"/refs/{name}.wav", f"/refs/{name}_adult_29s.wav"):
                if Path(candidate).exists():
                    self.model.prepare_conditionals(candidate)
                    self.conds_cache[name] = self.model.conds
                    self.ref_paths[name] = candidate
                    return name, self.conds_cache[name]
        return None, None

    @modal.fastapi_endpoint(method="GET")
    def health(self) -> dict[str, Any]:
        return {
            "status": "ok",
            "engine": "chatterbox_turbo",
            "gpu": "T4",
            "refs_version": REFS_VERSION,
            "auth_configured": bool(os.environ.get("VOICE_API_KEY")),
            "conds_cached": sorted(self.conds_cache.keys()),
            "profiles": sorted(self.conds_cache.keys()),
        }

    @modal.fastapi_endpoint(method="POST")
    async def speak(self, request: Request):
        # Fail closed when VOICE_API_KEY is missing or mismatched.
        if not _check_auth(request.headers.get("authorization")):
            raise HTTPException(status_code=401, detail="Invalid or missing Bearer token")

        payload = await request.json()
        text = str((payload or {}).get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Missing 'text'")
        text = text[:1200]
        character = str((payload or {}).get("character") or "ara").strip().lower()
        if character not in VALID_CHARACTERS:
            character = "ara"

        with self._gen_lock:
            resolved_name, conds = self._pick_cached(character)
            if not resolved_name or conds is None:
                raise HTTPException(
                    status_code=503,
                    detail="No reference WAV found in Modal Volume 'zen-voice-refs'",
                )
            t0 = time.perf_counter()
            self.model.conds = conds
            wav = self.model.generate(text)
            synth_ms = round((time.perf_counter() - t0) * 1000.0, 1)

        buf = io.BytesIO()
        ta.save(buf, wav.cpu(), self.sr, format="wav")
        return Response(
            content=buf.getvalue(),
            media_type="audio/wav",
            headers={
                "X-Voice-Character": resolved_name,
                "X-Voice-Engine": "chatterbox_turbo_gpu",
                "X-Voice-Gpu": "T4",
                "X-Voice-Cond-Cached": "true",
                "X-Voice-Synth-Ms": str(synth_ms),
            },
        )
