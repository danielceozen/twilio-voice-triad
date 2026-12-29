"""Thread-safe atomic JSONL store for Zen Hypnosis callback requests."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from app.audit_ledger import mask_phone
from app.safety import scrub_secrets


class IntakeStore:
    """Stores caller-confirmed callback requests without exposing full logs on calls."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def save_callback(
        self,
        *,
        call_sid: str,
        caller_phone: str,
        name: str = "",
        reason: str = "",
        preferred_time: str = "next business day",
        lang: str = "en-US",
    ) -> dict[str, Any]:
        record = {
            "id": f"cb_{uuid.uuid4().hex[:8]}",
            "ts": round(time.time(), 3),
            "call_sid_tail": call_sid[-6:] if call_sid else "sim",
            "caller_masked": mask_phone(caller_phone),
            "name": scrub_secrets(name.strip()[:80]) or "Caller",
            "reason": scrub_secrets(reason.strip()[:240]) or "General inquiry",
            "preferred_time": scrub_secrets(preferred_time.strip()[:80]) or "next business day",
            "lang": lang,
            "status": "queued",
        }
        with self._lock:
            existing = self.path.read_text(encoding="utf-8") if self.path.exists() else ""
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(existing + json.dumps(record, ensure_ascii=True) + "\n", encoding="utf-8")
            os.replace(tmp, self.path)
        return record

    def list_callbacks(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            if not self.path.exists():
                return []
            lines = [ln.strip() for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            out: list[dict[str, Any]] = []
            for ln in lines[-max(1, min(limit, 200)):]:
                try:
                    out.append(json.loads(ln))
                except json.JSONDecodeError:
                    continue
            return out
