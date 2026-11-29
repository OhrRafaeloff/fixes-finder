"""The agent's 5 read-only git tools, all pinned to the fix's parent commit.

Safety rules (each one is an interview talking point):
- Pinned: every command reads history at `parent_sha` or older. The fix itself
  and anything after it are unreachable, so the agent can't peek at the answer.
- Allowlist: only mlx5 paths. Our clone only has their history, and it keeps
  the agent focused.
- No injection: SHAs must be hex, paths can't contain "..", arguments are a list
  (no shell), and options end with `--end-of-options` or `--`.
- Errors come back as text ("ERROR: ..."), so the model can correct itself.
"""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fixes_finder.dataset.build import MLX5_PATHS, is_ancestor, resolve_sha
from fixes_finder.gitrepo import GitError, run_git
from fixes_finder.llm.base import ToolSpec

SHA_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")
MAX_BLAME_LINES = 120
MAX_READ_LINES = 200


class ToolError(Exception):
    """A bad request from the model. Its message is shown to the model."""


class ToolBox:
    def __init__(self, repo: Path, parent_sha: str, max_chars: int = 8000) -> None:
        self.repo = repo
        self.parent = parent_sha
        self.max_chars = max_chars  # cap per tool output, to keep prompts small
        self.calls: list[dict[str, Any]] = []  # trace of every call, for debugging
        self._tools: dict[str, Callable[..., str]] = {
            "git_log": self.git_log,
            "git_show": self.git_show,
            "git_blame": self.git_blame,
            "grep_code": self.grep_code,
            "read_file": self.read_file,
        }

    # --- entry point -----------------------------------------------------------

    def call(self, name: str, args: dict[str, Any]) -> str:
        """Run one tool by name. Never raises: problems become an "ERROR: ..." string."""
        try:
            if name not in self._tools:
                raise ToolError(f"unknown tool {name!r}")
            output = self._tools[name](**args)
        except TypeError as exc:  # wrong or missing arguments
            output = f"ERROR: bad arguments for {name}: {exc}"
        except (ToolError, GitError) as exc:
            output = f"ERROR: {exc}"
        self.calls.append({"tool": name, "args": args, "output_chars": len(output)})
        return output

    # --- checks ----------------------------------------------------------------

    def _path(self, path: str) -> str:
        path = path.replace("\\", "/").strip().lstrip("/")
        if ".." in path.split("/"):
            raise ToolError("path may not contain '..'")
        if not any(path == p or path.startswith(p + "/") for p in MLX5_PATHS):
            raise ToolError(f"path must be under one of: {', '.join(MLX5_PATHS)}")
        return path

    def resolve_commit(self, sha: str) -> str:
        """Full SHA, but only for commits at or before the parent (no peeking ahead)."""
        if not SHA_RE.match(sha):
            raise ToolError("sha must be 7-40 hex characters")
        full = resolve_sha(self.repo, sha)
        if full is None:
            raise ToolError(f"no commit {sha} (missing or ambiguous)")
        if not is_ancestor(self.repo, full, self.parent):
            raise ToolError(f"commit {sha} is not in the history before this fix")
        return full

    def _git(self, args: list[str]) -> str:
        out = run_git(args, self.repo, timeout=60, max_chars=self.max_chars)
        return out if out.strip() else "(no output)"

    # --- the tools ---------------------------------------------------------------

    def git_log(self, path: str | None = None, grep: str | None = None, max_count: int = 20) -> str:
        args = ["log", "--no-merges", "--format=%h %ad %s", "--date=short"]
        args.append(f"--max-count={min(int(max_count), 50)}")
        if grep:
            args += ["-i", f"--grep={grep}"]
        paths = [self._path(path)] if path else MLX5_PATHS
        return self._git([*args, "--end-of-options", self.parent, "--", *paths])

    def git_show(self, sha: str, path: str | None = None) -> str:
        full = self.resolve_commit(sha)
        paths = [self._path(path)] if path else MLX5_PATHS
        args = ["show", "--format=commit %H%nAuthor: %an%nDate: %ad%n%n%B", "--stat", "-p"]
        return self._git([*args, "--end-of-options", full, "--", *paths])

    def git_blame(self, path: str, start: int, end: int) -> str:
        start, end = int(start), int(end)
        if start < 1 or end < start:
            raise ToolError("need 1 <= start <= end")
        end = min(end, start + MAX_BLAME_LINES - 1)
        rng = f"{start},{end}"
        return self._git(["blame", "-w", "-s", "-L", rng, self.parent, "--", self._path(path)])

    def grep_code(self, pattern: str, path: str | None = None) -> str:
        paths = [self._path(path)] if path else MLX5_PATHS
        out = self._git(["grep", "-n", "-I", "-e", pattern, self.parent, "--", *paths])
        return out.replace(f"{self.parent}:", "")  # drop the long SHA prefix on every line

    def read_file(self, path: str, start: int = 1, end: int | None = None) -> str:
        start = max(int(start), 1)
        end = min(int(end) if end else start + MAX_READ_LINES - 1, start + MAX_READ_LINES - 1)
        text = run_git(["show", f"{self.parent}:{self._path(path)}"], self.repo)
        lines = text.splitlines()[start - 1 : end]
        numbered = [f"{n:5} {line}" for n, line in enumerate(lines, start)]
        return "\n".join(numbered) or "(no lines in that range)"


def _schema(props: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {"type": "object", "properties": props, "required": required}


STR = {"type": "string"}
INT = {"type": "integer"}
PATH_HELP = {"type": "string", "description": "repo path under drivers/net/ethernet/mellanox/mlx5"}

TOOL_SPECS = [
    ToolSpec(
        name="git_log",
        description="List commits (short sha, date, subject), newest first, before the fix. "
        "Optionally only those touching `path` or whose message matches `grep`.",
        parameters=_schema({"path": PATH_HELP, "grep": STR, "max_count": INT}, []),
    ),
    ToolSpec(
        name="git_show",
        description="Show one older commit: message, changed files and diff.",
        parameters=_schema({"sha": STR, "path": PATH_HELP}, ["sha"]),
    ),
    ToolSpec(
        name="git_blame",
        description="For lines start..end of a file (as it was just before the fix), "
        "show which commit last changed each line. At most 120 lines.",
        parameters=_schema({"path": PATH_HELP, "start": INT, "end": INT}, ["path", "start", "end"]),
    ),
    ToolSpec(
        name="grep_code",
        description="Search file contents (just before the fix) for a regex. "
        "Returns path:line:text.",
        parameters=_schema({"pattern": STR, "path": PATH_HELP}, ["pattern"]),
    ),
    ToolSpec(
        name="read_file",
        description="Read lines start..end of a file as it was just before the fix (max 200).",
        parameters=_schema({"path": PATH_HELP, "start": INT, "end": INT}, ["path"]),
    ),
]
