"""Environment-driven configuration (zero hardcoded secrets)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8090")))
    public_host: str = field(default_factory=lambda: os.getenv("PUBLIC_HOST", "").strip())
    voice_mode: str = field(
        default_factory=lambda: (
            os.getenv("VOICE_MODE", "agent").strip().lower()
            if os.getenv("VOICE_MODE", "agent").strip().lower() in {"agent", "npc"}
            else "agent"
        )
    )

    twilio_account_sid: str = field(default_factory=lambda: os.getenv("TWILIO_ACCOUNT_SID", "").strip())
    twilio_auth_token: str = field(default_factory=lambda: os.getenv("TWILIO_AUTH_TOKEN", "").strip())
    twilio_phone_number: str = field(default_factory=lambda: os.getenv("TWILIO_PHONE_NUMBER", "").strip())
    allow_unsigned_dev: bool = field(default_factory=lambda: _env_bool("ALLOW_UNSIGNED_DEV", False))
    outbound_admin_key: str = field(default_factory=lambda: os.getenv("OUTBOUND_ADMIN_KEY", "").strip())

    tts_provider: str = field(default_factory=lambda: os.getenv("TTS_PROVIDER", "Google").strip())
    tts_voice_en: str = field(default_factory=lambda: os.getenv("TTS_VOICE_EN", "en-US-Journey-F").strip())
    tts_voice_es: str = field(default_factory=lambda: os.getenv("TTS_VOICE_ES", "es-ES-Journey-F").strip())

    npc_voices: dict[str, str] = field(
        default_factory=lambda: {
            "atom": os.getenv("NPC_VOICE_ATOM", "en-US-Journey-D").strip(),
            "evening": os.getenv("NPC_VOICE_EVENING", "en-US-Journey-F").strip(),
            "leo": os.getenv("NPC_VOICE_LEO", "en-US-Journey-O").strip(),
            "ara": os.getenv("NPC_VOICE_ARA", "en-US-Neural2-C").strip(),
            "celtic": os.getenv("NPC_VOICE_CELTIC", "en-US-Neural2-D").strip(),
        }
    )

    llm_base_url: str = field(
        default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.x.ai/v1").strip().rstrip("/")
    )
    llm_api_key: str = field(
        default_factory=lambda: (
            os.getenv("LLM_API_KEY", "").strip()
            or os.getenv("SQUAD_XAI_API_KEY", "").strip()
        )
    )
    llm_model: str = field(
        default_factory=lambda: os.getenv("LLM_MODEL", "grok-4.20-0309-non-reasoning").strip()
    )

    fallback_llm_base_url: str = field(
        default_factory=lambda: os.getenv("FALLBACK_LLM_BASE_URL", "https://api.groq.com/openai/v1").strip().rstrip("/")
    )
    fallback_llm_api_key: str = field(
        default_factory=lambda: (
            os.getenv("FALLBACK_LLM_API_KEY", "").strip()
            or os.getenv("GROQ_API_KEY", "").strip()
        )
    )
    fallback_llm_model: str = field(
        default_factory=lambda: os.getenv("FALLBACK_LLM_MODEL", "llama-3.3-70b-versatile").strip()
    )

    ledger_hmac_key: str = field(default_factory=lambda: os.getenv("LEDGER_HMAC_KEY", "").strip())
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "data")))

    # Optional local Voicebox TTS bridge (Option B — 100% local cloned voices)
    voicebox_url: str = field(default_factory=lambda: os.getenv("VOICEBOX_URL", "http://127.0.0.1:17493").strip().rstrip("/"))
    voicebox_engine: str = field(default_factory=lambda: os.getenv("VOICEBOX_ENGINE", "auto").strip().lower())
    voicebox_model_size: str = field(default_factory=lambda: os.getenv("VOICEBOX_MODEL_SIZE", "0.6B").strip())
    # Optional Modal Serverless GPU Chatterbox endpoint (24/7 fast GPU voice clones)
    modal_voice_url: str = field(default_factory=lambda: os.getenv("MODAL_VOICE_URL", "").strip().rstrip("/"))
    modal_voice_key: str = field(default_factory=lambda: os.getenv("MODAL_VOICE_KEY", "").strip())
    voicebox_profiles: dict[str, str] = field(
        default_factory=lambda: {
            "atom": os.getenv("VOICEBOX_PROFILE_ATOM", "").strip(),
            "evening": os.getenv("VOICEBOX_PROFILE_EVENING", "").strip(),
            "ara": os.getenv("VOICEBOX_PROFILE_ARA", "").strip(),
            "leo": os.getenv("VOICEBOX_PROFILE_LEO", "").strip(),
            "celtic": os.getenv("VOICEBOX_PROFILE_CELTIC", "").strip(),
        }
    )

    @property
    def signature_enforcement_active(self) -> bool:
        """Fail closed unless ALLOW_UNSIGNED_DEV=true is explicitly set."""
        return bool(self.twilio_auth_token) or not self.allow_unsigned_dev

    @property
    def has_primary_llm(self) -> bool:
        return bool(self.llm_api_key)

    @property
    def has_fallback_llm(self) -> bool:
        return bool(self.fallback_llm_api_key)

    def public_summary(self) -> dict[str, object]:
        """Safe status payload — never includes any secret or credential."""
        return {
            "voice_mode": self.voice_mode,
            "tts_provider": self.tts_provider,
            "primary_llm_configured": self.has_primary_llm,
            "primary_llm_model": self.llm_model if self.has_primary_llm else None,
            "fallback_llm_configured": self.has_fallback_llm,
            "fallback_llm_model": self.fallback_llm_model if self.has_fallback_llm else None,
            "twilio_configured": bool(self.twilio_account_sid and self.twilio_auth_token),
            "twilio_number_configured": bool(self.twilio_phone_number),
            "signature_enforcement_active": self.signature_enforcement_active,
            "allow_unsigned_dev": self.allow_unsigned_dev,
            "outbound_admin_protected": bool(self.outbound_admin_key),
            "ledger_hmac_enabled": bool(self.ledger_hmac_key),
        }


def load_settings() -> Settings:
    return Settings()
