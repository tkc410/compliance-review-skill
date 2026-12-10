"""Shared types and helpers for the checks."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


class Skip(Exception):
    """Raised by a check that cannot apply to this context (e.g. no PR description given)."""


@dataclass
class Finding:
    file: str
    line: int
    message: str
    fix: str

    def as_dict(self) -> dict:
        return {"file": self.file, "line": self.line, "message": self.message, "fix": self.fix}


@dataclass
class Context:
    root: Path                         # project root being reviewed (e.g. sample-project/)
    changed: set[str] | None = None    # project-relative paths changed by the PR; None = full scan
    pr_body: str | None = None
    diff_text: str = ""
    display_prefix: str = ""           # prefix for file paths in findings (repo-relative display)
    _cache: dict = field(default_factory=dict)

    def path(self, rel: str) -> Path:
        return self.root / rel

    def show(self, rel: str) -> str:
        return f"{self.display_prefix}{rel}"

    def yaml(self, rel: str) -> dict:
        p = self.path(rel)
        if rel not in self._cache:
            self._cache[rel] = (yaml.safe_load(p.read_text()) or {}) if p.exists() else None
        return self._cache[rel]

    def files(self, pattern: str) -> list[Path]:
        return sorted(self.root.glob(pattern))

    def rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    def touched(self, *prefixes: str) -> bool:
        if self.changed is None:
            return True
        return any(c.startswith(prefixes) for c in self.changed)


def front_matter(path: Path) -> tuple[dict, str, int]:
    """(meta, body, body_start_line) for a markdown file with --- YAML front matter."""
    text = path.read_text()
    if not text.startswith("---"):
        return {}, text, 1
    _, front, body = text.split("---", 2)
    return (yaml.safe_load(front) or {}), body, front.count("\n") + 2


def line_of(path: Path, needle: str | re.Pattern) -> int:
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if (needle.search(line) if isinstance(needle, re.Pattern) else needle in line):
            return n
    return 1


def parse_py(path: Path) -> ast.Module | None:
    try:
        return ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return None


def call_name(node: ast.Call) -> str:
    f = node.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


def names_in(node: ast.AST) -> set[str]:
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.add(n.value)
    return out
