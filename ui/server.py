#!/usr/bin/env python3
"""Local review console for the compliance-review skill.

  make ui          -> http://127.0.0.1:8765

Paste a GitHub pull-request link. The console fetches the PR (title, description, base and head),
checks out the head commit in a local cache, and runs the same run_checks.py the skill and CI run.
The checks only parse files (YAML, JSON, Python AST); nothing from the PR is executed.

Uses the `gh` CLI when it is installed and logged in (private repos work); otherwise the public
GitHub API and `git clone` over https. Standard library only. Binds to 127.0.0.1.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import shutil
import tempfile
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

REPO = Path(__file__).resolve().parents[1]
UI = Path(__file__).resolve().parent
SKILL = REPO / ".claude/skills/compliance-review"
RECEIPTS = SKILL / "receipts"
DEMO = REPO / "demo"
DIFF_FILE = re.compile(r"^diff --git a/\S+ b/(\S+)", re.M)
MAX_DIFF = 512 * 1024
CACHE = REPO / ".cache" / "github"
PR_URL = re.compile(r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})/pull/(\d{1,7})(?:[/?#].*)?$")
_repo_lock = threading.Lock()


class ReviewError(Exception):
    def __init__(self, status: int, message: str, detail: str = ""):
        super().__init__(message)
        self.status, self.message, self.detail = status, message, detail


def _run(cmd: list[str], cwd: Path | None = None, timeout: int = 180) -> str:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise ReviewError(502, f"`{cmd[0]} {cmd[1]}` failed", (proc.stderr or proc.stdout).strip()[-400:])
    return proc.stdout


def _have_gh() -> bool:
    if not shutil.which("gh"):
        return False
    return subprocess.run(["gh", "auth", "status"], capture_output=True).returncode == 0


def fetch_pr_meta(owner: str, repo: str, number: str) -> dict:
    if _have_gh():
        data = json.loads(_run(["gh", "api", f"repos/{owner}/{repo}/pulls/{number}"]))
    else:
        req = urllib.request.Request(f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "compliance-review-console"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.load(r)
        except Exception as err:  # noqa: BLE001
            raise ReviewError(502, "Could not load the PR from GitHub (private repo? install and log in to gh).", str(err))
    return {"title": data.get("title") or "", "body": data.get("body") or "", "state": data.get("state"),
            "merged": bool(data.get("merged_at")), "base_ref": data["base"]["ref"], "head_sha": data["head"]["sha"],
            "author": (data.get("user") or {}).get("login"), "html_url": data.get("html_url")}


def checkout_pr(owner: str, repo: str, number: str, clone_url: str | None = None) -> Path:
    """Clone (or update) the repo into the cache and check out the PR head. Returns the work tree."""
    dest = CACHE / f"{owner}__{repo}"
    url = clone_url or f"https://github.com/{owner}/{repo}.git"
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if clone_url is None and _have_gh():
            _run(["gh", "repo", "clone", f"{owner}/{repo}", str(dest), "--", "--filter=blob:none", "--quiet"])
        else:
            _run(["git", "clone", "--filter=blob:none", "--quiet", url, str(dest)])
    _run(["git", "fetch", "--quiet", "--force", "origin",
          "+refs/heads/*:refs/remotes/origin/*", f"+refs/pull/{number}/head:refs/remotes/origin/pr/{number}"], cwd=dest)
    _run(["git", "checkout", "--quiet", "--force", "--detach", f"origin/pr/{number}"], cwd=dest)
    _run(["git", "clean", "-fdxq"], cwd=dest)
    return dest


def find_project(tree: Path, wanted: str | None) -> str:
    """The directory holding the pipeline (prompts/ + tools/registry.yaml)."""
    def ok(d: Path) -> bool:
        return (d / "tools" / "registry.yaml").exists() or any((d / "prompts").glob("*.md"))
    if wanted:
        wanted = wanted.strip().strip("/") or "."
        if ".." in Path(wanted).parts or not (tree / wanted).is_dir():
            raise ReviewError(400, f"Project folder {wanted!r} not found in the PR.")
        return wanted
    candidates = [tree, tree / "sample-project"] + sorted(p.parent.parent for p in tree.glob("*/tools/registry.yaml"))
    for d in candidates:
        if d.is_dir() and ok(d):
            rel = d.relative_to(tree).as_posix()
            return rel or "."
    raise ReviewError(422, "This repository does not look like a compliance pipeline "
                           "(no prompts/*.md or tools/registry.yaml found). Set the project folder if it lives elsewhere.")


def review_github_pr(url: str, llm: str, project: str | None = None, clone_url: str | None = None) -> dict:
    m = PR_URL.match((url or "").strip())
    if not m:
        raise ReviewError(400, "Enter a GitHub pull request link like https://github.com/owner/repo/pull/123")
    owner, repo, number = m.groups()
    if llm not in ("mock", "none"):
        raise ReviewError(400, "llm must be 'mock' or 'none'")
    meta = fetch_pr_meta(owner, repo, number)
    with _repo_lock:
        tree = checkout_pr(owner, repo, number, clone_url)
        base = f"origin/{meta['base_ref']}"
        proj = find_project(tree, project)
        diff = _run(["git", "diff", f"{base}...HEAD"], cwd=tree)
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as fh:
            fh.write(meta["body"])
            body_file = fh.name
        try:
            proc = subprocess.run(
                [sys.executable, str(SKILL / "run_checks.py"), "--repo", str(tree), "--project", proj,
                 "--base", base, "--head", "HEAD", "--pr-body-file", body_file, "--llm", llm,
                 "--receipts-dir", str(RECEIPTS), "--json"],
                cwd=tree, capture_output=True, text=True, timeout=120)
        finally:
            Path(body_file).unlink(missing_ok=True)
    try:
        receipt = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise ReviewError(500, "run_checks.py failed", (proc.stderr.strip().splitlines() or [""])[-1])
    receipt["source"].update({"pr_url": meta["html_url"] or url, "repo": f"{owner}/{repo}", "pr": int(number)})
    Path(RECEIPTS / f"review-{receipt['sha']}.json").write_text(json.dumps(receipt, indent=2) + "\n")
    receipt["_pr"] = {"title": meta["title"], "description": meta["body"], "author": meta["author"],
                      "state": "merged" if meta["merged"] else meta["state"], "url": meta["html_url"] or url,
                      "files": DIFF_FILE.findall(diff), "diff": diff[:MAX_DIFF]}
    return receipt


def split_pr(text: str) -> dict:
    first = text.find("diff --git")
    header = text[:first].strip() if first > 0 else ""
    m = re.search(r"^Title:\s*(.+)$", header, re.M)
    title = m.group(1).strip() if m else "Untitled change"
    body = re.sub(r"^Title:.*\n?", "", header, count=1, flags=re.M).strip()
    return {"title": title, "description": body, "files": DIFF_FILE.findall(text), "diff": text[first:] if first >= 0 else text}


def list_prs() -> list[dict]:
    out = []
    for p in sorted(DEMO.glob("*.diff")):
        pr = split_pr(p.read_text())
        out.append({"id": p.name, "title": pr["title"], "files": pr["files"]})
    return out


def run_review(diff_text: str, llm: str, name: str | None) -> tuple[int, dict]:
    if llm not in ("mock", "none"):
        return 400, {"error": "llm must be 'mock' or 'none'"}
    tmp = None
    if name:
        patch = DEMO / Path(name).name
        if not patch.exists():
            return 404, {"error": f"no demo PR named {name}"}
        patch_arg = str(patch.relative_to(REPO))
    else:
        if not diff_text.strip() or "diff --git" not in diff_text:
            return 400, {"error": "Paste a unified diff (git diff output) that starts with 'diff --git'."}
        if len(diff_text) > MAX_DIFF:
            return 413, {"error": "Diff is too large for the console (512 KB max)."}
        tmp = tempfile.NamedTemporaryFile("w", suffix=".diff", delete=False)
        tmp.write(diff_text if diff_text.endswith("\n") else diff_text + "\n")
        tmp.close()
        patch_arg = tmp.name
    try:
        proc = subprocess.run(
            [sys.executable, str(SKILL / "run_checks.py"), "--repo", str(REPO), "--project", "sample-project",
             "--patch", patch_arg, "--llm", llm, "--json"],
            cwd=REPO, capture_output=True, text=True, timeout=60)
    finally:
        if tmp:
            Path(tmp.name).unlink(missing_ok=True)
    try:
        receipt = json.loads(proc.stdout)
    except json.JSONDecodeError:
        detail = proc.stderr.strip().splitlines()[-1:] or ["unknown error"]
        if "git apply" in proc.stderr or "CalledProcessError" in proc.stderr:
            return 422, {"error": "This diff does not apply cleanly to sample-project at the current commit.", "detail": detail[0]}
        return 500, {"error": "run_checks.py failed", "detail": detail[0]}
    if not name:
        receipt["source"]["patch"] = "(pasted diff)"
    return 200, receipt


def list_receipts() -> list[dict]:
    rows = []
    for p in RECEIPTS.glob("review-*.json"):
        try:
            r = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        rows.append({"sha": r.get("sha"), "verdict": r.get("verdict"), "generated_at": r.get("generated_at"),
                     "source": r.get("source", {}),
                     "title": r.get("source", {}).get("pr_url") or r.get("source", {}).get("patch"),
                     "failed": [c["rule"] for c in r.get("checks", []) if c["status"] == "fail"]})
    return sorted(rows, key=lambda r: r["generated_at"] or "", reverse=True)[:30]


class Handler(BaseHTTPRequestHandler):
    server_version = "compliance-review-ui"

    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, status: int, body: bytes, ctype: str):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj) -> None:
        self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path in ("/", "/index.html"):
            return self._send(200, (UI / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path == "/app.js":
            return self._send(200, (UI / "app.js").read_bytes(), "text/javascript; charset=utf-8")
        if url.path == "/api/prs":
            return self._json(200, list_prs())
        if url.path == "/api/pr":
            name = Path(q.get("id", [""])[0]).name
            p = DEMO / name
            if not name or not p.exists():
                return self._json(404, {"error": "not found"})
            return self._json(200, {"id": name, **split_pr(p.read_text())})
        if url.path == "/api/receipts":
            return self._json(200, list_receipts())
        if url.path == "/api/receipt":
            sha = re.sub(r"[^\w-]", "", q.get("sha", [""])[0])
            p = RECEIPTS / f"review-{sha}.json"
            return self._json(200, json.loads(p.read_text())) if sha and p.exists() else self._json(404, {"error": "not found"})
        self._json(404, {"error": "not found"})

    def do_POST(self):
        if urlparse(self.path).path != "/api/review":
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_DIFF + 4096:
            return self._json(413, {"error": "request too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "invalid JSON"})
        if body.get("url"):
            try:
                return self._json(200, review_github_pr(body["url"], body.get("llm", "mock"), body.get("project") or None))
            except ReviewError as err:
                return self._json(err.status, {"error": err.message, "detail": err.detail})
            except subprocess.TimeoutExpired:
                return self._json(504, {"error": "Timed out talking to GitHub or running the checks."})
        status, payload = run_review("", body.get("llm", "mock"), body.get("id"))
        if status == 200:
            payload["_pr"] = {"id": body.get("id"), **split_pr((DEMO / Path(body.get("id") or "x").name).read_text())}
        self._json(status, payload)

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"compliance review console: http://127.0.0.1:{args.port}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
