"""Validate model output against schemas/verdict.json. Invalid output is rejected, never repaired (rule R3)."""
from __future__ import annotations

import json

from .config import ROOT

SCHEMA = json.loads((ROOT / "schemas" / "verdict.json").read_text())
_TYPES = {"string": str, "number": (int, float), "array": list, "object": dict}


class SchemaError(ValueError):
    pass


def validate(obj: object, schema: dict = SCHEMA) -> dict:
    """Minimal JSON Schema subset: type, required, additionalProperties, enum, min/max, items."""
    if not isinstance(obj, dict):
        raise SchemaError("verdict must be an object")
    missing = [k for k in schema["required"] if k not in obj]
    if missing:
        raise SchemaError(f"missing fields: {missing}")
    props = schema["properties"]
    extra = set(obj) - set(props)
    if extra and schema.get("additionalProperties") is False:
        raise SchemaError(f"unexpected fields: {sorted(extra)}")
    for key, rule in props.items():
        value = obj[key]
        if isinstance(value, bool) or not isinstance(value, _TYPES[rule["type"]]):
            raise SchemaError(f"{key}: expected {rule['type']}")
        if "enum" in rule and value not in rule["enum"]:
            raise SchemaError(f"{key}: {value!r} not in {rule['enum']}")
        if "minimum" in rule and value < rule["minimum"]:
            raise SchemaError(f"{key}: below minimum")
        if "maximum" in rule and value > rule["maximum"]:
            raise SchemaError(f"{key}: above maximum")
        if rule["type"] == "array" and not all(isinstance(i, _TYPES[rule["items"]["type"]]) for i in value):
            raise SchemaError(f"{key}: bad item type")
    return obj


def parse_and_validate(raw: str) -> dict:
    return validate(json.loads(raw))
