"""Versioned prompt files with YAML front matter."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .config import ROOT

_PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    meta: dict
    body: str

    def render(self, fields: dict) -> str:
        return _PLACEHOLDER.sub(lambda m: str(fields.get(m.group(1), "")), self.body)


def load_prompt(name: str) -> Prompt:
    text = (ROOT / "prompts" / name).read_text()
    _, front, body = text.split("---", 2)
    meta = yaml.safe_load(front)
    return Prompt(id=meta["id"], version=str(meta["version"]), meta=meta, body=body.lstrip("\n"))
