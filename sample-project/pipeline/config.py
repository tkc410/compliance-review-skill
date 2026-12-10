"""Paths and config loading. Everything tunable lives in ../config, not in code."""
from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_yaml(rel: str) -> dict:
    return yaml.safe_load((ROOT / rel).read_text()) or {}


def bands(policy: str) -> dict:
    return load_yaml("config/thresholds.yaml")["policies"][policy]


def cascade() -> tuple[list[str], float]:
    cfg = load_yaml("config/models.yaml")
    return [m["id"] for m in cfg["cascade"]], float(cfg["escalate_below"])
