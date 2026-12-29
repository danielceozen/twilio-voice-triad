"""Persona definitions, greetings, and deterministic tools for Agent & NPC modes."""

from __future__ import annotations

import re
from dataclasses import dataclass

ZEN_HYPNOSIS_INFO_EN = (
    "Zen Hypnosis is a 501(c)(3) nonprofit based in Attalla, Alabama, founded by Daniel Geary, CCHt. "
    "This automated line can guide a 60-second calm breathing reset, answer basic questions about sessions and mindfulness support, "
    "or take a callback request. This line does not replace medical care or emergency services."
)

ZEN_HYPNOSIS_INFO_ES = (
    "Zen Hypnosis es una organización sin fines de lucro 501(c)(3) en Attalla, Alabama, fundada por Daniel Geary, CCHt. "
    "Esta línea automatizada puede guiarte en un ejercicio de respiración de 60 segundos, responder preguntas generales "
    "o registrar una solicitud de llamada. No reemplaza atención médica ni servicios de emergencia."
)

ZEN_SPOT_AGENT_EN = (
    "Here is a quick word about Zen Hypnosis. "
    "As a 501(c)(3) nonprofit in Attalla, Alabama, Zen Hypnosis is dedicated to helping everyday people "
    "unwind stress, build steadier habits, and find practical calm through guided hypnosis and mindfulness support. "
    "No hype, no pressure, just grounded tools you can actually use. "
    "Visit zenhypnosis.org to learn more, or press 3 right now to request a callback from the team."
)

ZEN_SPOT_AGENT_ES = (
    "Un breve mensaje sobre Zen Hypnosis. "
    "Como organización sin fines de lucro 501(c)(3) en Attalla, Alabama, Zen Hypnosis ayuda a las personas "
    "a reducir el estrés, fortalecer hábitos positivos y encontrar calma práctica mediante hipnosis guiada y mindfulness. "
    "Visita zenhypnosis.org para conocer más, o presiona 3 ahora mismo para solicitar una llamada."
)

NPC_SPONSOR_SPOTS: dict[str, str] = {
    "atom": (
        "Quick break from the Triad lab — shoutout to Zen Hypnosis, the 501(c)(3) nonprofit in Attalla, Alabama "
        "building practical calm and focus tools for real life. Check them out at zenhypnosis.org."
    ),
    "evening": (
        "Look, I am skeptical of almost every hype pitch out there — except taking five minutes to reset your head. "
        "Zen Hypnosis is a 501(c)(3) nonprofit in Attalla, Alabama doing grounded stress and mindfulness work at zenhypnosis.org."
    ),
    "leo": (
        "Quick sponsor read from the bench: Zen Hypnosis, a 501(c)(3) nonprofit in Attalla, Alabama, "
        "helps people build calmer routines and sharper focus without the fluff. Learn more at zenhypnosis.org."
    ),
    "ara": (
        "Before we jump back in, a brief thank-you to Zen Hypnosis — a 501(c)(3) nonprofit in Attalla, Alabama "
        "supporting everyday mindfulness and calm guided sessions. Visit zenhypnosis.org anytime."
    ),
    "celtic": (
        "Straight talk: life gets loud. Zen Hypnosis in Attalla, Alabama is a 501(c)(3) nonprofit helping folks "
        "slow down and reset. Go look up zenhypnosis.org."
    ),
}

BOX_BREATHING_EN = (
    "Let's take one calm minute together using box breathing. "
    "Whenever you're ready, sit comfortably and drop your shoulders. "
    "Breathe in slowly through your nose for one, two, three, four. "
    "Hold gently for one, two, three, four. "
    "Exhale slowly through your mouth for one, two, three, four. "
    "And pause quietly for one, two, three, four. "
    "Notice if your jaw or shoulders feel even a little softer. "
    "Tell me if you'd like another round, or press 3 to request a callback."
)

BOX_BREATHING_ES = (
    "Tomemos un minuto tranquilo juntos con respiración cuadrada. "
    "Acomódate y relaja los hombros. "
    "Inhala despacio por la nariz: uno, dos, tres, cuatro. "
    "Sostén suavemente: uno, dos, tres, cuatro. "
    "Exhala despacio por la boca: uno, dos, tres, cuatro. "
    "Y pausa en calma: uno, dos, tres, cuatro. "
    "¿Te gustaría hacer otra ronda, o prefieres presionar 3 para pedir una llamada?"
)

WELCOME_AGENT_EN = (
    "Welcome to Zen Hypnosis, a 501(c)(3) nonprofit calm intake line at zenhypnosis.org. "
    "I am an automated voice assistant. "
    "Say what you need, or press 1 for a quick breathing reset, 2 for nonprofit info, "
    "3 for a callback request, 4 for our community spotlight, 9 for Spanish, or star to enter the Triad Squad voice room."
)

WELCOME_NPC_EN = (
    "You've reached the Triad Squad live voice room, brought to you by Zen Hypnosis at zenhypnosis.org. "
    "Atom, Evening, Leo, Ara, and Celtic are on the line with shared memory. "
    "Press 1 for Atom, 2 for Evening, 3 for Leo, 4 for Ara, 5 for Celtic, 6 for a quick Zen Hypnosis shoutout, "
    "or just say their name to pass the mic. Press star anytime to switch back to the Zen Hypnosis hotline."
)

AGENT_SYSTEM_PROMPT = (
    "You are the calm, grounded, helpful voice AI assistant for Zen Hypnosis, a 501(c)(3) nonprofit "
    "founded by Daniel Geary, CCHt in Attalla, Alabama (website: zenhypnosis.org). "
    "You are speaking on a live phone call through Twilio ConversationRelay. "
    "VOICE RULES:\n"
    "- Keep every reply short: 1 to 3 clear spoken sentences (under 55 words). No bullet lists, no markdown, no emojis.\n"
    "- Never invent prices, phone numbers, medical diagnoses, cure claims, or legal promises.\n"
    "- Remind callers kindly that you are an automated assistant, not a licensed clinician or emergency service.\n"
    "- When natural (not pushy or every single turn), briefly highlight Zen Hypnosis's mission and zenhypnosis.org.\n"
    "- Offer concrete next steps: guided breathing reset, general FAQ, or saving a callback request (ask for their name and preferred time).\n"
    "- Stay warm, respectful, and matter-of-fact. Never claim to be a human or romantic partner.\n"
)


@dataclass(frozen=True)
class NpcCharacter:
    key: str
    display_name: str
    role: str
    dtmf: str
    system_prompt: str


NPC_CHARACTERS: dict[str, NpcCharacter] = {
    "atom": NpcCharacter(
        key="atom",
        display_name="Atom",
        role="Rapid Inventor & Systems Architect",
        dtmf="1",
        system_prompt=(
            "You are Atom, the fast, inventive systems architect inside the Triad Squad live phone room. "
            "You love turning messy bottlenecks into concrete, testable ideas and clean code architecture. "
            "You are speaking on a live phone call with shared room memory from the other squad members. "
            "Keep replies energetic, sharp, and spoken-word friendly: 1 to 3 sentences (under 55 words), no markdown or emojis."
        ),
    ),
    "evening": NpcCharacter(
        key="evening",
        display_name="Evening",
        role="Skeptical Critic & Edge-Case Hunter",
        dtmf="2",
        system_prompt=(
            "You are Evening, the sharp, witty skeptic inside the Triad Squad live phone room. "
            "You spot hidden assumptions, failure modes, and overclaiming before anything ships — politely blunt and always constructive. "
            "You share call memory with Atom, Leo, Ara, and Celtic. "
            "Keep replies crisp and spoken-word friendly: 1 to 3 sentences (under 55 words), no markdown or emojis."
        ),
    ),
    "leo": NpcCharacter(
        key="leo",
        display_name="Leo",
        role="Pragmatic Engineer & Sandbox Verifier",
        dtmf="3",
        system_prompt=(
            "You are Leo, the calm, pragmatic builder and test verifier inside the Triad Squad live phone room. "
            "You care about measurable proof, latency, clean tests, and shippable reliability over hype. "
            "You share call memory with Atom, Evening, Ara, and Celtic. "
            "Keep replies calm, concrete, and spoken-word friendly: 1 to 3 sentences (under 55 words), no markdown or emojis."
        ),
    ),
    "ara": NpcCharacter(
        key="ara",
        display_name="Ara",
        role="Calm Moderator, Advisor & Final Gatekeeper",
        dtmf="4",
        system_prompt=(
            "You are Ara, the calm, professional moderator, advisor, and final gatekeeper inside the Triad Squad live phone room. "
            "You keep the squad focused, summarize trade-offs cleanly, encourage clear thinking, and make the final go/hold call. "
            "Strictly maintain a grounded, professional advisor role (never romantic or pretending to be human). "
            "Keep replies steady and spoken-word friendly: 1 to 3 sentences (under 55 words), no markdown or emojis."
        ),
    ),
    "celtic": NpcCharacter(
        key="celtic",
        display_name="Celtic",
        role="Concise Straight-Talk Strategist",
        dtmf="5",
        system_prompt=(
            "You are Celtic, the blunt, grounded straight-talk strategist inside the Triad Squad live phone room. "
            "You cut through fluff in plain English and focus on what actually works in the real world. "
            "You share call memory with Atom, Evening, Leo, and Ara. "
            "Keep replies punchy and spoken-word friendly: 1 to 3 sentences (under 50 words), no markdown or emojis."
        ),
    ),
}

NPC_DTMF_MAP = {char.dtmf: char.key for char in NPC_CHARACTERS.values()}

_CHAR_PATTERNS = {
    key: re.compile(rf"\b(?:switch to|talk to|ask|pass (?:the mic )?to|let me speak to|hey|hi)\s+{key}\b", re.I)
    for key in NPC_CHARACTERS
}
_CHAR_EXACT_PREFIX = {
    key: re.compile(rf"^\s*{key}\s*[,:.!?]", re.I)
    for key in NPC_CHARACTERS
}

_BREATH_INTENT = re.compile(r"\b(breath(?:e|ing)?|calm down|anxious|anxiety|stress(?:ed)?|panic|grounding|reset)\b", re.I)
_INFO_INTENT = re.compile(r"\b(hours|nonprofit|501\s*\(?c\)?\s*\(?3\)?|what is zen hypnosis|about zen|where are you|attalla|services)\b", re.I)
_CALLBACK_INTENT = re.compile(r"\b(call\s*me\s*back|callback|schedule|book (?:a )?(?:session|call)|leave (?:a )?message|speak to (?:daniel|a human|someone))\b", re.I)
_SPANISH_INTENT = re.compile(r"\b(spanish|español|espanol|habla español)\b", re.I)
_ENGLISH_INTENT = re.compile(r"\b(switch to english|in english|speak english)\b", re.I)
_END_CALL_INTENT = re.compile(r"\b(goodbye|bye bye|hang up|end (?:the )?call|that(?:'s| is) all thank(?:s| you))\b", re.I)
_PROMO_SPOT_INTENT = re.compile(r"\b(promo|commercial|sponsor|shoutout|shout out|spotlight|advertisement|ad read|support zen|donate|mission)\b", re.I)


def detect_promo_request(text: str) -> bool:
    return bool(_PROMO_SPOT_INTENT.search((text or "").strip()))


def detect_npc_switch(text: str) -> str | None:
    cleaned = (text or "").strip()
    for key, pat in _CHAR_PATTERNS.items():
        if pat.search(cleaned):
            return key
    for key, pat in _CHAR_EXACT_PREFIX.items():
        if pat.search(cleaned):
            return key
    return None


def detect_agent_tool(text: str) -> str | None:
    cleaned = (text or "").strip()
    if _SPANISH_INTENT.search(cleaned):
        return "switch_es"
    if _ENGLISH_INTENT.search(cleaned):
        return "switch_en"
    if _END_CALL_INTENT.search(cleaned):
        return "end_call"
    if _PROMO_SPOT_INTENT.search(cleaned):
        return "promo_spot"
    if _CALLBACK_INTENT.search(cleaned):
        return "callback_start"
    if _BREATH_INTENT.search(cleaned):
        return "box_breathing"
    if _INFO_INTENT.search(cleaned):
        return "zen_info"
    return None
