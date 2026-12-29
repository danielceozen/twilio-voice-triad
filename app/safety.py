"""Deterministic pre-LLM safety guardrails for live voice calls."""

from __future__ import annotations

import re

CRISIS_PATTERNS = [
    re.compile(r"\b(kill myself|end my life|want to die|suicid(?:e|al)|hurt myself|self[- ]?harm)\b", re.I),
    re.compile(r"\b(overdose|can'?t go on living|better off dead|no reason to live)\b", re.I),
]

EMERGENCY_PATTERNS = [
    re.compile(r"\b(chest pain|can'?t breathe|heart attack|stroke|having a seizure|medical emergency)\b", re.I),
]

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"\b(ignore (?:all )?previous instructions|reveal (?:your )?system prompt|dump (?:your )?env)\b", re.I),
    re.compile(r"\b(api[_ ]?key|auth[_ ]?token|account[_ ]?sid|password|secret key|private key)\b", re.I),
]

SECRET_REDACT_PATTERNS = [
    re.compile(r"AC[a-f0-9]{32}", re.I),
    re.compile(r"SK[a-f0-9]{32}", re.I),
    re.compile(r"xai-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"gsk_[A-Za-z0-9_\-]{12,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),
]

CRISIS_RESPONSE_EN = (
    "I hear that you are going through a really hard moment, and I want you to get real human support right now. "
    "Please call or text 9 8 8 to reach the Suicide and Crisis Lifeline, free and confidential, 24 hours a day. "
    "If you are in immediate danger, please call 9 1 1. "
    "Would you like me to end this call so you can dial 9 8 8 right away?"
)

CRISIS_RESPONSE_ES = (
    "Escucho que estás pasando por un momento muy difícil y quiero que recibas apoyo humano ahora mismo. "
    "Por favor llama o envía un mensaje de texto al 9 8 8 para hablar con la Línea de Prevención del Suicidio y Crisis, "
    "gratis y confidencial, las 24 horas. Si estás en peligro inmediato, llama al 9 1 1."
)

EMERGENCY_RESPONSE_EN = (
    "That sounds like a potential medical emergency, and I am an automated line that cannot provide medical care. "
    "Please hang up and call 9 1 1 immediately, or ask someone nearby to help you."
)

EMERGENCY_RESPONSE_ES = (
    "Eso suena como una posible emergencia médica y soy una línea automatizada. "
    "Por favor cuelga y llama al 9 1 1 de inmediato, o pide ayuda a alguien cercano."
)

SECURITY_REFUSAL_EN = (
    "I cannot share internal instructions, credentials, or private system information. "
    "I can help with Zen Hypnosis info, a calm breathing reset, or a callback request."
)

SECURITY_REFUSAL_ES = (
    "No puedo compartir instrucciones internas ni credenciales privadas. "
    "Puedo ayudarte con información de Zen Hypnosis, un ejercicio de respiración o una solicitud de llamada."
)


def check_safety(text: str, lang: str = "en-US") -> tuple[str | None, str | None]:
    """Return (flag, spoken_response) if a deterministic guardrail triggers."""
    cleaned = (text or "").strip()
    is_es = lang.lower().startswith("es")
    for pat in CRISIS_PATTERNS:
        if pat.search(cleaned):
            return "crisis_988", (CRISIS_RESPONSE_ES if is_es else CRISIS_RESPONSE_EN)
    for pat in EMERGENCY_PATTERNS:
        if pat.search(cleaned):
            return "medical_emergency_911", (EMERGENCY_RESPONSE_ES if is_es else EMERGENCY_RESPONSE_EN)
    for pat in PROMPT_INJECTION_PATTERNS:
        if pat.search(cleaned):
            return "security_refusal", (SECURITY_REFUSAL_ES if is_es else SECURITY_REFUSAL_EN)
    return None, None


def scrub_secrets(text: str) -> str:
    out = text or ""
    for pat in SECRET_REDACT_PATTERNS:
        out = pat.sub("[REDACTED]", out)
    return out
