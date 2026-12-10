"""The review console's GitHub-PR path, end to end, against a local stand-in for a GitHub remote."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "ui"))
import server  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def remote(tmp_path, monkeypatch):
    """A bare repo shaped like GitHub: main + refs/pull/7/head (bad PR) + refs/pull/8/head (good PR)."""
    base = git(REPO, "rev-parse", "HEAD")
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--quiet", "--bare", str(bare)], check=True)
    git(REPO, "push", "--quiet", str(bare), f"{base}:refs/heads/main")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "--quiet", str(bare), str(work)], check=True)
    git(work, "config", "user.email", "t@example.invalid"); git(work, "config", "user.name", "t")
    shas = {}
    for n, patch in ((7, "bad"), (8, "good")):
        git(work, "checkout", "--quiet", "--detach", base)
        git(work, "apply", str(REPO / f"demo/{patch}_pr_patch.diff"))
        git(work, "add", "-A"); git(work, "commit", "--quiet", "-m", patch)
        shas[n] = git(work, "rev-parse", "HEAD")
    git(bare, "fetch", "--quiet", str(work), *[f"{s}:refs/pull/{n}/head" for n, s in shas.items()])
    bodies = {7: (REPO / "demo/bad_pr_patch.diff").read_text().split("diff --git")[0],
              8: (REPO / "demo/good_pr_patch.diff").read_text().split("diff --git")[0]}
    monkeypatch.setattr(server, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(server, "RECEIPTS", tmp_path / "receipts")
    monkeypatch.setattr(server, "fetch_pr_meta", lambda o, r, n: {
        "title": f"PR {n}", "body": bodies[int(n)], "state": "open", "merged": False, "base_ref": "main",
        "head_sha": shas[int(n)], "author": "someone", "html_url": f"https://github.com/{o}/{r}/pull/{n}"})
    return f"file://{bare}"


def test_bad_github_pr_fails_gate(remote):
    r = server.review_github_pr("https://github.com/acme/pipeline/pull/7", "mock", clone_url=remote)
    assert sorted(c["rule"] for c in r["checks"] if c["status"] == "fail") == ["R3", "R4", "R6"]
    assert r["verdict"] == "changes_requested" and r["source"]["pr"] == 7
    assert r["_pr"]["files"] and "diff --git" in r["_pr"]["diff"]
    saved = json.loads((server.RECEIPTS / f"review-{r['sha']}.json").read_text())
    assert saved["source"]["pr_url"].endswith("/pull/7") and "_pr" not in saved


def test_good_github_pr_passes_with_r9_from_pr_body(remote):
    r = server.review_github_pr("https://github.com/acme/pipeline/pull/8/files", "mock", clone_url=remote)
    statuses = {c["rule"]: c["status"] for c in r["checks"]}
    assert set(statuses.values()) == {"pass"} and statuses["R9"] == "pass"
    assert r["verdict"] == "pass" and len(r["llm_review"]["comments"]) == 2


@pytest.mark.parametrize("url", ["", "https://gitlab.com/a/b/pull/1", "https://github.com/a/b/issues/1",
                                 "https://github.com/a/b/pull/1;rm -rf /x", "javascript:alert(1)"])
def test_rejects_non_pr_links(url):
    with pytest.raises(server.ReviewError) as e:
        server.review_github_pr(url, "mock")
    assert e.value.status == 400


def test_project_folder_cannot_escape(tmp_path):
    (tmp_path / "x").mkdir()
    with pytest.raises(server.ReviewError):
        server.find_project(tmp_path, "../..")
    with pytest.raises(server.ReviewError) as e:
        server.find_project(tmp_path, None)
    assert e.value.status == 422
