"""The agent's tools: they work, and they refuse anything outside the sandbox."""

from pathlib import Path

import pytest
from gitutil import commit, git

from fixes_finder.agent.tools import ToolBox

F = "drivers/net/ethernet/mellanox/mlx5/core/en_main.c"


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, str]:
    """old -> bug -> parent -> fix -> future. The toolbox is pinned at `parent`."""
    git(tmp_path, "init", "-q")
    shas = {
        "old": commit(tmp_path, F, "a\nb\nc\n", "add file", "2026-01-01T00:00:00+00:00"),
        "bug": commit(tmp_path, F, "a\nB\nc\n", "net/mlx5e: break b", "2026-02-01T00:00:00+00:00"),
        "parent": commit(tmp_path, "README", "x", "unrelated", "2026-03-01T00:00:00+00:00"),
        "fix": commit(tmp_path, F, "a\nb\nc\n", "net/mlx5e: fix b", "2026-09-01T00:00:00+00:00"),
    }
    shas["path"] = str(tmp_path)
    return shas


def box(r: dict[str, str]) -> ToolBox:
    return ToolBox(Path(r["path"]), r["parent"])


def test_blame_points_at_the_bug(repo: dict[str, str]) -> None:
    out = box(repo).call("git_blame", {"path": F, "start": 2, "end": 2})
    assert out.startswith(repo["bug"][:7])


def test_read_file_shows_the_pre_fix_version(repo: dict[str, str]) -> None:
    out = box(repo).call("read_file", {"path": F})
    assert "B" in out and "    2 B" in out


def test_log_and_grep(repo: dict[str, str]) -> None:
    t = box(repo)
    assert "break b" in t.call("git_log", {"path": F})
    assert "fix b" not in t.call("git_log", {})  # the fix is in the future
    assert f"{F}:2:B" in t.call("grep_code", {"pattern": "B"})


def test_show_refuses_the_fix_itself(repo: dict[str, str]) -> None:
    t = box(repo)
    assert "break b" in t.call("git_show", {"sha": repo["bug"][:12]})
    assert t.call("git_show", {"sha": repo["fix"]}).startswith("ERROR: ")  # no peeking


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("read_file", {"path": "README"}),  # outside mlx5
        ("read_file", {"path": f"{F}/../../../../../../README"}),  # ".." escape
        ("git_show", {"sha": "--output=/tmp/x"}),  # option injection
        ("git_show", {"sha": "HEAD"}),  # not a hex sha
        ("no_such_tool", {}),
        ("git_blame", {"path": F}),  # missing arguments
    ],
)
def test_bad_requests_become_error_text(
    repo: dict[str, str], tool: str, args: dict[str, str]
) -> None:
    assert box(repo).call(tool, args).startswith("ERROR: ")
