# Twilio Voice AI Hackathon — `< 3:00` Demo Video Script

Target length: **2 min 30 sec – 2 min 45 sec** (strictly under Devpost's 3-minute limit).
Format: Screen recording + real phone call on speakerphone (clear audio, quiet room).

---

## 0:00 – 0:25 | Hook & What It Is
- **Visual:** Live dashboard or title slide showing **Twilio Voice Triad** + phone number dial screen.
- **Narration (Daniel):**
  > "Hi, I'm Daniel Geary, founder of Zen Hypnosis, a 501(c)(3) nonprofit in Attalla, Alabama. This is **Twilio Voice Triad** — one open-source Twilio ConversationRelay engine powering **both** tracks: a 24/7 calm intake hotline, and a live five-character AI phone room with custom cloned voices on a serverless GPU."

## 0:25 – 1:05 | Live Call — Track 1: Voice AI Agent (`/twiml/agent`)
- **Visual:** Phone on speakerphone dialing the live Twilio number.
- **Show:**
  1. Upfront automated AI disclosure + welcome menu.
  2. Press **`4`** → **Zen Hypnosis 501(c)(3) community spotlight** (`zenhypnosis.org`).
  3. **Barge in mid-sentence** (*"Actually, I'm feeling stressed after work"*) → Twilio sends `interrupt`, server cancels the active LLM stream immediately and truncates memory to `utteranceUntilInterrupt`.
  4. Press **`9`** → Dynamic live switch to **Spanish** (`language` frame).
  5. Brief mention of deterministic **988 / 911 crisis escalation** & **callback intake (`3`)**.

## 1:05 – 1:50 | Live Call — Track 2: Voice-First NPC (`/twiml/npc`)
- **Visual:** Stay on the **exact same call!**
- **Show:**
  1. Press **`*`** → Switches live into the **Triad Squad Voice Room** (`Atom`, `Evening`, `Leo`, `Ara`, `Celtic`).
  2. Say *"Switch to Evening"* (or press **`2`**) → shares live room memory across characters.
  3. Press **`6`** → personality-matched **Zen Hypnosis shoutout** (`zenhypnosis.org`).
  4. Play one quick clip from the **Modal T4 GPU cloned voice** cache (`Atom` / `Evening` / `Ara`).

## 1:50 – 2:25 | Real Engineering Proof (Security + Benchmarks)
- **Visual:** Browser tab showing **README benchmark table** + **`/api/ledger/verify` (`verified: true`)** + **Modal deployment**.
- **Narration:**
  > "Under the hood, every HTTP webhook and WebSocket upgrade fails closed on `X-Twilio-Signature`. Call events land in an append-only SHA-256 hash-chained audit ledger with phone numbers masked to the last four digits. By caching speaker conditioning in GPU VRAM and pre-warming CUDA on a Modal T4 that scales to zero when idle, short live cloned-voice turns dropped from **49.2 seconds on laptop CPU** and **20.9 seconds cold T4** down to **2.22 seconds GPU synthesis** — and cached spots replay in **110 milliseconds**."

## 2:25 – 2:45 | Close & Call to Action
- **Visual:** Public MIT GitHub repo (`github.com/danielceozen/twilio-voice-triad`) + dialable test number overlay.
- **Narration:**
  > "Everything is MIT-licensed on GitHub with zero secrets committed, `11/11` passing unit tests, and live for judges to dial right now. Thanks for watching!"
