"""Transversal — Trazabilidad (C3, C9).

Cada evento lleva run_id y paso. Los argumentos se sanean antes de persistirlos.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

SENSITIVE_MARKERS = ("api_key", "apikey", "secret", "token", "password", "credential")


def sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "***REDACTED***" if any(m in str(key).lower() for m in SENSITIVE_MARKERS) else sanitize(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    return value


class Tracer:
    """Guarda eventos en memoria y, si recibe `path`, también como JSONL."""

    def __init__(self, path: Path | None = None):
        self.path = path
        self.events: list[dict] = []
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, run_id: str, step: int, event: str, **data: Any) -> None:
        record = {"ts": time.time(), "run_id": run_id, "step": step, "event": event, **sanitize(data)}
        self.events.append(record)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
