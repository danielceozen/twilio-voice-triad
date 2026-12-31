# Twilio Voice AI Hackathon — Devpost Submission Pack

**Deadline:** January 25, 2027, 5:00 PM PT  
**Recommended Track:** **Track 2: The Voice-First NPC** *(also supports Track 1 via keypad `*`!)*  
**Live Callable Number:** `+1 (256) 414-9766` (`256-41-HYPNO`) *(after Trial upgrade with promo code)*  
**Public OSS Repo (MIT):** `https://github.com/danielceozen/twilio-voice-triad`  
**Demo Video (`2:55`, Public):** `https://youtu.be/mDh_2Q7zlt4`  
**Live Cloud Endpoint:** `https://twilio-voice-triad.onrender.com`

---

## Project Title
**Twilio Voice Triad — Dual-Mode Voice AI & Multi-Character Cloned Voice Room**

## Tagline (Short Summary)
One MIT-licensed Twilio voice engine powering a 24/7 calm intake hotline (ConversationRelay) AND a 3-character custom-cloned voice room (Modal T4 GPU, $0 idle, HMAC audit ledger).

## What It Does
Dial **one phone number** (`+1 256 414 9766`) and jump live between two complete voice AI experiences:
- **Track 2 — Triad Squad Live Voice Room (Default `/twiml/voicebox?mode=npc`):** Three distinct AI characters (**Atom**, **Evening**, and **Ara**) sharing live conversation memory on one phone call. Switch voices mid-call by keypad (`1`, `2`, `3`) or natural speech (with Twilio STT homophone handling for real-world phone audio). Press `4` for a concise, rule-compliant Zen Hypnosis 501(c)(3) nonprofit spotlight (`zenhypnosis.org`).
- **Track 1 — Zen Hypnosis 24/7 Calm Intake (`/twiml/agent`):** Real-time Twilio `<ConversationRelay>` hotline with upfront automated AI disclosure, guided 60-second box-breathing reset (`1`), 501(c)(3) info (`2`), masked callback request intake (`3`), community spotlight (`4`), dynamic English/Spanish switching (`9`), deterministic pre-LLM **988 / 911 escalation**, and barge-in interruption truncation. Press `*` anytime to switch modes live.

## How We Built It (Real Verified Production Numbers)
- **Twilio Products Used:** Programmable Voice, `<Connect><ConversationRelay>`, `<Play>` + `<Gather bargeIn="true">`, dynamic `language` switching, `interrupt` truncation, fail-closed `X-Twilio-Signature` validation (HTTP & WebSocket).
- **LLM Streaming:** `grok-4.20-0309-non-reasoning` primary + automatic Groq (`llama-3.3-70b-versatile`) failover.
- **Custom Cloned Voices (Zero ElevenLabs Dependency):** Self-hosted **Chatterbox Turbo** on **Modal NVIDIA T4 GPU** (`$0` idle, Bearer-protected with `HTTP 401` on unsigned requests). All 3 voices are authorized character voice clones stored privately in a Modal Volume (never committed to Git).
- **Engineering Optimizations Measured Live:**
  - Speaker conditioning (`prepare_conditionals`) cached in GPU VRAM + 1-word CUDA startup warmup cut short synthesis from **`49.2 s` (2-core CPU)** and **`20.94 s` (uncached T4)** down to **`2.22 s` GPU (`2.95 s` wall)** — and **`0.11 s`** on cached clips.
  - Async `<Pause>` + `<Redirect>` polling prevents Twilio Error `11200` (15s webhook timeout) even during cold GPU starts.
  - Real phone call proof: **`7 min 3 sec` completed call**, **`39` live turns**, **`546.2 ms` avg LLM TTFB** (**`424.3 ms`** fastest!), **`47 / 47` HMAC-signed SHA-256 audit ledger entries verified**, **`11 / 11` unit tests passing**.

## Security & Compliance
- Zero hardcoded keys or `.env` files (`SECRET_SCAN_BAD: []`).
- Fail-closed `X-Twilio-Signature` validation (`allow_unsigned_dev: false` in production).
- Append-only SHA-256 hash-chained `CallAuditLedger` with HMAC signing and phone numbers masked to last 4 digits.
- Upfront AI disclosure, zero medical/cure claims, deterministic 988/911 crisis escalation, strictly inbound caller-initiated calls (zero robocalling).

## Final Checklist Before Clicking Submit on Devpost
- [x] Deploy latest commit (`06b8b42`) live on Render (anti-name-loop fix + Daniel Geary / Zen Hypnosis persona grounding)
- [x] Deploy free Cloudflare 10-min Cron Worker (`scripts/cloudflare_keepalive_worker.js`) so Render never sleeps
- [x] Record `< 3:00` demo video (`02:55`), upload to YouTube (**Public**), and verify playable + embeddable: `https://youtu.be/mDh_2Q7zlt4`
- [ ] Claim `$25` Twilio promo code on Devpost Resources tab (opens Jan 4, 2027) & upgrade Twilio off Trial so judges can call from any unverified phone
- [ ] Paste this submission pack + GitHub URL + video URL + `+1 (256) 414-9766` into Devpost before **Jan 25, 2027, 5:00 PM PT**
