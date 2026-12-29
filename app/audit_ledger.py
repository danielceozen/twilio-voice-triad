"""Append-only SHA-256 hash-chained call audit ledger (PII-masked)."""

from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from pathlib import Path
from typing import Any

GENESIS_HASH = "0" * 64


def mask_phone(number: str | None) -> str:
    if not number:
        return "unknown"
    digits = "".join(ch for ch in str(number) if ch.isdigit())
    if len(digits) < 4:
        return "****"
    return f"***-{digits[-4:]}"


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


class CallAuditLedger:
    """Thread-safe hash-chained JSONL ledger for verifiable voice call telemetry."""

    def __init__(self, path: Path, hmac_key: str = "") -> None:
        self.path = Path(path)
        self.hmac_key = hmac_key
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _last_entry(self) -> tuple[int, str]:
        if not self.path.exists():
            return 0, GENESIS_HASH
        last_line = ""
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    last_line = line
        if not last_line:
            return 0, GENESIS_HASH
        try:
            obj = json.loads(last_line)
            return int(obj["seq"]), str(obj["hash"])
        except Exception:
            return 0, GENESIS_HASH

    def _sign(self, digest: str) -> str | None:
        if not self.hmac_key:
            return None
        return hmac.new(
            self.hmac_key.encode("utf-8"),
            digest.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def append(
        self,
        event_type: str,
        call_sid: str,
        mode: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            last_seq, prev_hash = self._last_entry()
            body = {
                "seq": last_seq + 1,
                "ts": round(time.time(), 3),
                "event": event_type,
                "call_sid_tail": call_sid[-6:] if call_sid else "sim",
                "mode": mode,
                "details": details or {},
                "prev_hash": prev_hash,
            }
            digest = hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()
            record: dict[str, Any] = {**body, "hash": digest}
            sig = self._sign(digest)
            if sig is not None:
                record["hmac"] = sig
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(_canonical(record) + "\n")
            return record

    def verify_chain(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                return {"verified": True, "entries": 0, "head_hash": GENESIS_HASH, "error": None}
            prev_hash = GENESIS_HASH
            expected_seq = 1
            count = 0
            with self.path.open("r", encoding="utf-8") as fh:
                for line_no, raw in enumerate(fh, 1):
                    raw = raw.strip()
                    if not raw:
                        continue
                    try:
                        rec = json.loads(raw)
                    except json.JSONDecodeError as exc:
                        return {
                            "verified": False,
                            "entries": count,
                            "head_hash": prev_hash,
                            "error": f"line {line_no}: invalid JSON ({exc.msg})",
                        }
                    if rec.get("seq") != expected_seq:
                        return {
                            "verified": False,
                            "entries": count,
                            "head_hash": prev_hash,
                            "error": f"line {line_no}: seq mismatch (got {rec.get('seq')}, expected {expected_seq})",
                        }
                    if rec.get("prev_hash") != prev_hash:
                        return {
                            "verified": False,
                            "entries": count,
                            "head_hash": prev_hash,
                            "error": f"line {line_no}: prev_hash mismatch",
                        }
                    body = {k: v for k, v in rec.items() if k not in {"hash", "hmac"}}
                    calc_hash = hashlib.sha256(_canonical(body).encode("utf-8")).hexdigest()
                    if rec.get("hash") != calc_hash:
                        return {
                            "verified": False,
                            "entries": count,
                            "head_hash": prev_hash,
                            "error": f"line {line_no}: hash mismatch (tampering detected)",
                        }
                    if self.hmac_key:
                        expected_sig = self._sign(calc_hash)
                        if not rec.get("hmac") or not hmac.compare_digest(rec["hmac"], expected_sig or ""):
                            return {
                                "verified": False,
                                "entries": count,
                                "head_hash": prev_hash,
                                "error": f"line {line_no}: HMAC verification failed",
                            }
                    prev_hash = calc_hash
                    expected_seq += 1
                    count += 1
            return {"verified": True, "entries": count, "head_hash": prev_hash, "error": None}

    def recent(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._lock:
            if not self.path.exists():
                return []
            lines = [ln.strip() for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            out: list[dict[str, Any]] = []
            for ln in lines[-max(1, min(limit, 100)):]:
                try:
                    out.append(json.loads(ln))
                except json.JSONDecodeError:
                    continue
            return out
