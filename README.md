# Twilio Voice Triad — Dual-Mode ConversationRelay Server

**Live Demo Video (`2:55`):** https://youtu.be/mDh_2Q7zlt4 · **Live Server:** https://twilio-voice-triad.onrender.com · **Phone Line:** `+1 (256) 414-9766` *(open to all callers after Trial upgrade)*

A clean, open-source, **MIT-licensed** real-time voice AI server built on **Twilio `<ConversationRelay>`**, designed for the **Twilio Voice AI Hackathon** (`$30,000` prize pool).

One FastAPI + WebSocket engine powers **both hackathon tracks** with a live mode switch (`*` on the keypad or separate TwiML webhook URLs):

1. **Track 1 — The Voice AI Agent (`/twiml/agent`)**: *Zen Hypnosis 24/7 Calm Intake & Guided Reset Hotline*
   - Real-time streaming conversation (`grok-4.20-0309-non-reasoning` primary + automatic Groq failover)
   - Deterministic pre-LLM **988 crisis & 911 emergency safety guardrails** + prompt-injection/secret-request refusal
   - DTMF quick menu: `1` 60-second box-breathing reset · `2` 501(c)(3) nonprofit info · `3` callback intake request · `4` Zen Hypnosis community spotlight (`zenhypnosis.org`, EN/ES) · `9` English/Spanish dynamic switching · `*` enter Triad Squad NPC room
   - Atomic, thread-safe callback intake persistence (`data/callbacks.jsonl`, phone numbers masked to last 4)
2. **Track 2 — The Voice-First NPC (`/twiml/npc`)**: *Triad Squad Live Phone Room*
   - Three distinct AI characters sharing **live conversation memory** across one call: **Atom (`1`)**, **Evening (`2`)**, and **Ara (`3`)** — each backed by its own dedicated cloned voice profile on Modal T4 GPU (zero duplicate fallback voices)
   - Pass the mic by voice (*"Switch to Evening"*) or DTMF `1`–`3`, emitting ConversationRelay `language` voice-switching frames live mid-call; press `4` (or ask for a *"shoutout"* / *"sponsor read"*) for a personality-matched **Zen Hypnosis** spotlight (`zenhypnosis.org`)
   - Full barge-in **interruption handling**: cancels active token stream immediately and truncates shared memory to Twilio's `utteranceUntilInterrupt`

## Architecture

```mermaid
flowchart LR
  Caller["Phone Caller"] <--> Twilio["Twilio Voice + ConversationRelay"]
  Twilio -->|"POST /twiml/agent or /twiml/npc (X-Twilio-Signature)"| API["FastAPI Server"]
  Twilio <-->|"WSS /ws/relay (setup, prompt, dtmf, interrupt, text, language, end)"| Engine["ConversationRelayEngine"]
  Engine --> Safety["Deterministic Safety Gate (988 / 911 / Injection)"]
  Engine --> Tools["Tools: Breathing, FAQ, Callback Intake, Language, NPC Switch"]
  Engine --> LLM["Async SSE Streamer (Primary xAI -> Groq Failover)"]
  Engine --> Ledger["SHA-256 Hash-Chained CallAuditLedger"]
```

## Security Design

- **Zero secrets in code:** All credentials come from environment variables (see `.env.example`).
- **Fail-closed signature validation:** Validates `X-Twilio-Signature` on both HTTP TwiML routes and WebSocket upgrades (`wss://...`). Unsigned traffic is rejected unless `ALLOW_UNSIGNED_DEV=true` is explicitly set for local testing.
- **PII-masked audit trail:** Every call event is appended to an immutable SHA-256 hash-chained JSONL ledger (`data/call_audit_ledger.jsonl`) with optional HMAC signing (`LEDGER_HMAC_KEY`). Phone numbers are masked to last 4 digits.
- **Protected admin routes:** `/api/outbound` and `GET /api/intake` require `Authorization: Bearer <OUTBOUND_ADMIN_KEY>`.
- **Honest failure reporting:** If LLM providers are unavailable, callers receive a clear spoken fallback while deterministic tools (`1` breathing, `2` info, `3` callback) keep working.

## Option B: 100% Local Voicebox Cloned Voices (`/twiml/voicebox`)

If you prefer keeping custom cloned voices strictly local (never uploaded to a third-party cloud TTS), run your local **Voicebox** server (`VOICEBOX_URL=http://127.0.0.1:17493`) and point Twilio's Voice webhook to:

`https://<your-host>/twiml/voicebox?mode=npc` *(or `?mode=agent`)*

- Uses Twilio `<Play>` + `<Gather input="speech dtmf" bargeIn="true">` with **SHA-256 WAV caching** (`data/voicebox_cache/`), auto-resolving Voicebox profiles (`GET /profiles`) and already-downloaded engines (`chatterbox_turbo` or `qwen`).
- All audio routes validate cache keys against a strict hex allowlist (zero path traversal) and fail closed on `X-Twilio-Signature`.
- In the local browser console (`http://127.0.0.1:8090`), switch the dropdown to **Local Voicebox Clone** to hear the real cloned voices directly!

## Serverless Cloud GPU Voice Cloning (`modal_voicebox.py`)

For **24/7 low-latency custom cloned voices** (no home GPU required), deploy [modal_voicebox.py](modal_voicebox.py) on **Modal** (`T4` GPU, scales to `$0` when idle, Bearer-protected via `VOICE_API_KEY`, private `zen-voice-refs` Volume — reference WAVs are never committed to Git).

Optimizations applied inside `@modal.enter()`:
- Precomputes speaker conditioning (`prepare_conditionals`) into GPU VRAM once at boot (`conds_cache`).
- Runs a 1-word CUDA warmup at startup to eliminate the first-caller kernel compilation spike.
- Protects synthesis behind `hmac.compare_digest` Bearer auth (`HTTP 401` on unsigned requests).

### Live Production Call Proof (`+1 256 414 9766`)

- **Track 1 (`ConversationRelay`):** `7 min 3 sec` completed call · `HTTP 200` in `456 ms` · `31` turns · `12` barge-in interrupts · `868 ms` avg TTFB (`430.7 ms` fastest) · `47 / 47` HMAC-signed SHA-256 ledger entries verified · zero errors.
- **Track 2 (3-Voice Modal T4 GPU Room — Atom, Evening, Ara):** `39` live turns · **`546.2 ms` avg LLM TTFB** (**`424.3 ms`** fastest) · live DTMF & natural-speech switching across all 3 distinct cloned voices · zero errors.

### Real Measured Latency Benchmarks (Chatterbox Turbo)

| Clip | 2-Core Laptop CPU | Modal T4 (Uncached) | **Modal T4 (`conds` cache + warmup)** |
|---|---|---|---|
| **Short live line** *(first caller)* | `49.2 s` | `20.94 s` | **`2.95 s`** *(GPU: **`2.22 s`**)* |
| **Full shoutout** *(1.5 MB WAV)* | `180 s+` timeout | `11.49 s` | **`7.70 s`** *(GPU: **`7.01 s`**)* |
| **Full shoutout** *(1.4 MB WAV)* | — | `8.14 s` | **`7.07 s`** *(GPU: **`6.50 s`**)* |
| **20 s spotlight (`DTMF 4`, 2.65 MB)** | — | `13.70 s` | **`12.87 s`** *(GPU: **`12.17 s`**)* |
| **Nonprofit info (`DTMF 2`, 2.2 MB)** | — | `10.56 s` | **`10.42 s`** *(GPU: **`9.85 s`**)* |
| **Pre-cached static clips** | — | `0.18 s` | **`0.11 s`** |

*(Set `MODAL_VOICE_URL` and `MODAL_VOICE_KEY` in `.env` / Render environment variables to enable automatically; cached clips serve locally even when cloud GPU is scaled to zero.)*

## Quick Start (Local Testing)

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Set ALLOW_UNSIGNED_DEV=true in .env ONLY for local testing
uvicorn app.main:app --host 0.0.0.0 --port 8090
```

Open `http://localhost:8090` to use the built-in **ConversationRelay Protocol Simulator** (zero Twilio spend) and verify the SHA-256 audit ledger.

## Run Automated Tests

```bash
python -m unittest discover -s tests -v
```

## Deploy to Render & Wire Twilio Console

1. Push this repo to a **public** GitHub repository (keep `.env` and `data/` untracked).
2. On [Render](https://render.com), create a **New Blueprint** from `render.yaml` and fill in the `sync: false` secrets (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER`, `LLM_API_KEY`, optional `FALLBACK_LLM_API_KEY`, `OUTBOUND_ADMIN_KEY`, `LEDGER_HMAC_KEY`). Leave `ALLOW_UNSIGNED_DEV=false`.
3. In **Twilio Console → Phone Numbers → Manage → Active numbers → your number → Voice Configuration**:
   - **A call comes in:** Webhook · `POST`
   - For Track 1 (Zen Hypnosis Agent): `https://<your-app>.onrender.com/twiml/agent`
   - For Track 2 (Triad Squad NPC): `https://<your-app>.onrender.com/twiml/npc`
4. Dial your Twilio number — barge in mid-sentence, press `9` for Spanish, press `*` to jump between tracks live!

## License

[MIT](LICENSE)
