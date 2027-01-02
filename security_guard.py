"""Deterministic application security guard for OurPlanetAnalyzing.

This is a defensive baseline, not a substitute for an edge WAF, authentication,
or a maintained security testing programme.
"""
from __future__ import annotations

import re
import secrets
import threading
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import unquote


@dataclass(frozen=True)
class SecurityFinding:
    category: str
    severity: str
    action: str
    event_id: str


RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("path_traversal", "critical", ("../", "..\\")),
    ("xss", "high", ("<script", "javascript:", "onerror=", "onload=")),
    ("sql_injection", "high", ("union select", "or 1=1", "and 1=1", "drop table", "sleep(")),
    ("ssrf", "high", ("169.254.169.254", "metadata.google.internal", "127.0.0.1", "localhost")),
    ("command_injection", "high", (";cat /", "|cat /", "&& cat /", "$(cat /", "`cat /")),
)

SEVERITY_ACTION = {"critical": "block", "high": "block", "medium": "alert", "low": "log"}
_event_counts: Counter[str] = Counter()
_event_counts_lock = threading.Lock()


def _normalize(value: str) -> str:
    """Decode repeatedly to catch common nested URL-encoding variants."""
    normalized = value
    for _ in range(5):
        decoded = unquote(normalized)
        if decoded == normalized:
            break
        normalized = decoded
    return re.sub(r"\\s+", " ", normalized.lower())


def inspect_request(path: str, query: str = "", method: str = "", body: str = "") -> list[SecurityFinding]:
    """Inspect request metadata and bounded body text for high-confidence probes."""
    target = _normalize(f"{method} {path}?{query} {body}")
    findings: list[SecurityFinding] = []
    for category, severity, indicators in RULES:
        if any(indicator in target for indicator in indicators):
            with _event_counts_lock:
                _event_counts[category] += 1
            findings.append(SecurityFinding(
                category=category,
                severity=severity,
                action=SEVERITY_ACTION[severity],
                event_id=f"sec-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}",
            ))
    return findings


def security_summary() -> dict:
    with _event_counts_lock:
        events = dict(_event_counts)
    return {
        "enabled": True,
        "mode": "deterministic_guard",
        "enforcement": "high_confidence_request_blocking",
        "events": events,
        "note": "Baseline request-target inspection only; not a WAF or complete application security control.",
    }
