"""Pre-synthesize static Zen Hypnosis & Triad Squad clips into data/voicebox_cache/.

Reuses VoiceboxBridge.synthesize() so SHA-256 cache keys match runtime 100%.
Run against your Voicebox server (e.g. VOICEBOX_URL=http://127.0.0.1:17493).
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import load_settings
from app.modes import (
    NPC_SPONSOR_SPOTS,
    ZEN_HYPNOSIS_INFO_EN,
    ZEN_SPOT_AGENT_EN,
)
from app.voicebox_bridge import VoiceboxBridge

# Curated, concise clips that replay instantaneously (0.18s) during calls & demos.
CLIPS: list[dict[str, str]] = [
    {
        "label": "Atom — Zen Hypnosis Shoutout",
        "character": "atom",
        "lang": "en-US",
        "text": NPC_SPONSOR_SPOTS["atom"],
    },
    {
        "label": "Evening — Zen Hypnosis Shoutout",
        "character": "evening",
        "lang": "en-US",
        "text": NPC_SPONSOR_SPOTS["evening"],
    },
    {
        "label": "Leo — Zen Hypnosis Shoutout",
        "character": "leo",
        "lang": "en-US",
        "text": NPC_SPONSOR_SPOTS["leo"],
    },
    {
        "label": "Ara — Zen Hypnosis Shoutout",
        "character": "ara",
        "lang": "en-US",
        "text": NPC_SPONSOR_SPOTS["ara"],
    },
    {
        "label": "Celtic — Zen Hypnosis Shoutout",
        "character": "celtic",
        "lang": "en-US",
        "text": NPC_SPONSOR_SPOTS["celtic"],
    },
    {
        "label": "Ara — Agent Spotlight (DTMF 4)",
        "character": "ara",
        "lang": "en-US",
        "text": ZEN_SPOT_AGENT_EN,
    },
    {
        "label": "Ara — Nonprofit Info (DTMF 2)",
        "character": "ara",
        "lang": "en-US",
        "text": ZEN_HYPNOSIS_INFO_EN,
    },
]


async def main() -> int:
    cfg = load_settings()
    vb = VoiceboxBridge(cfg)
    st = await vb.status()
    print("VOICEBOX_STATUS:", st, flush=True)
    if not st.get("up"):
        print("ABORT: Voicebox is unreachable.", flush=True)
        return 1

    manifest_path = vb.cache_dir / "manifest.json"
    existing: dict[str, dict] = {}
    if manifest_path.exists():
        try:
            for item in json.loads(manifest_path.read_text(encoding="utf-8")):
                if item.get("cache_key"):
                    existing[item["cache_key"]] = item
        except Exception:
            pass

    results: list[dict] = []
    ok_count = 0
    for idx, clip in enumerate(CLIPS, 1):
        print(f"[{idx}/{len(CLIPS)}] {clip['label']}...", flush=True)
        res = await vb.synthesize(
            clip["text"],
            character=clip["character"],
            lang=clip["lang"],
            timeout_s=420.0,
        )
        if not res.get("ok"):
            print(f"  FAIL: {res.get('error')}", flush=True)
            continue
        ok_count += 1
        tag = "CACHE HIT" if res.get("cached") else "GENERATED"
        print(
            f"  OK ({tag}) {res['cache_key']} {res['latency_ms']} ms",
            flush=True,
        )
        entry = {
            "cache_key": res["cache_key"],
            "label": clip["label"],
            "character": clip["character"],
            "lang": clip["lang"],
            "engine": res.get("engine"),
            "text": clip["text"],
            "url": f"/api/voicebox/audio/{res['cache_key']}",
        }
        existing[res["cache_key"]] = entry
        results.append(entry)
        # Save incrementally after every clip so partial progress is never lost.
        ordered = [existing[k] for k in existing]
        manifest_path.write_text(json.dumps(ordered, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    print(f"DONE: {ok_count}/{len(CLIPS)} clips ready in {vb.cache_dir}", flush=True)
    return 0 if ok_count == len(CLIPS) else 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
