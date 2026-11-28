"""Run read-only git commands safely and return their output as text."""

import os
import subprocess
from pathlib import Path


class GitError(RuntimeError):
    """A git command failed, timed out, or could not be started."""

    def __init__(self, message: str, returncode: int | None = None) -> None:
        super().__init__(message)
        # Git's exit code, or None if git never ran (timeout, not installed).
        # Some commands use exit 1 as an answer, e.g. `merge-base --is-ancestor`.
        self.returncode = returncode


def run_git(
    args: list[str],
    repo: Path,
    *,
    timeout: float = 60.0,
    max_chars: int | None = None,
) -> str:
    """Run `git -C <repo> <args...>` and return stdout as text.

    - args is a list, never one string, and no shell is used: nothing in an
      argument can be interpreted as a second command.
    - If max_chars is set, longer output is cut and a note says how much was cut.
    """
    cmd = ["git", "-C", str(repo), *args]
    # Never wait for a password prompt; fail instead.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {' '.join(args)} timed out after {timeout}s") from exc
    except FileNotFoundError as exc:
        raise GitError("git executable not found on PATH") from exc

    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise GitError(
            f"git {' '.join(args)} failed (exit {proc.returncode}): {stderr[:500]}",
            returncode=proc.returncode,
        )

    out = proc.stdout.decode("utf-8", errors="replace")
    if max_chars is not None and len(out) > max_chars:
        cut = len(out) - max_chars
        out = out[:max_chars] + f"\n[... truncated {cut} characters ...]"
    return out
