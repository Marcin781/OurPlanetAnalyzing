"""Bounded, redacted security event audit for OurPlanetAnalyzing."""
from __future__ import annotations
import hashlib, json, logging, secrets, threading
from collections import Counter, deque
from datetime import datetime, timezone

_logger = logging.getLogger("ourplanet.security")
_events: deque[dict] = deque(maxlen=500)
_counts: Counter[str] = Counter()
_lock = threading.Lock()
_salt = secrets.token_bytes(32)

def record_security_event(category: str, severity: str, action: str, method: str, path: str,
                          status_code: int, client_host: str | None = None) -> dict:
    """Store and emit metadata only; request bodies and secret headers are never accepted."""
    fingerprint = None
    if client_host:
        fingerprint = hashlib.sha256(_salt + client_host.encode("utf-8", errors="ignore")).hexdigest()[:16]
    event = {
        "event_id": f"audit-{secrets.token_hex(8)}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "category": category[:64], "severity": severity[:16], "action": action[:32],
        "method": method[:12], "path": path[:160], "status_code": int(status_code),
        "client_fingerprint": fingerprint,
    }
    with _lock:
        _events.append(event)
        _counts[category[:64]] += 1
    _logger.warning("security_event %s", json.dumps(event, separators=(",", ":"), ensure_ascii=True))
    return dict(event)

def security_audit_summary() -> dict:
    with _lock:
        return {"retained_events": len(_events), "capacity": _events.maxlen, "counts": dict(_counts)}

def recent_security_events(limit: int = 50) -> list[dict]:
    bounded = max(1, min(int(limit), 100))
    with _lock:
        return [dict(event) for event in list(_events)[-bounded:]]
