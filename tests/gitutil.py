"""Helpers that build tiny real git repos for tests."""

import os
import subprocess
from pathlib import Path


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=True, text=True
    )
    return out.stdout.strip()


def commit(repo: Path, path: str, text: str, message: str, date: str) -> str:
    """Write `text` to `path`, commit it with a fixed date, return the new SHA."""
    file = repo / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    git(repo, "add", path)
    # Fixed author and committer dates, so the test controls which split a commit lands in.
    env = {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
    who = ["-c", "user.name=T", "-c", "user.email=t@example.com"]
    subprocess.run(
        ["git", "-C", str(repo), *who, "commit", "-q", "-m", message], check=True, env=env
    )
    return git(repo, "rev-parse", "HEAD")
