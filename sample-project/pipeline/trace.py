"""Decision traces. The trace is the audit record, not the chat log (rule R7)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .config import ROOT


@dataclass(frozen=True)
class TraceRecord:
    input_hash: str
    retrieval_hits: list
    prompt_version: str
    model_id: str
    schema_result: str
    confidence: float | None
    action: str
    principal: str
    lane: str = ""
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def trace_path() -> Path:
    return Path(os.environ.get("TRACE_DIR", ROOT / "traces")) / "decisions.jsonl"


def write_trace(record: TraceRecord) -> None:
    path = trace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        fh.write(json.dumps(asdict(record)) + "\n")
