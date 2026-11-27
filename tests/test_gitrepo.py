import subprocess
from pathlib import Path

import pytest

from fixes_finder.gitrepo import GitError, run_git


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A throwaway local git repo with one commit (no network)."""

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    git("config", "user.email", "test@example.com")
    git("config", "user.name", "Test")
    (tmp_path / "a.txt").write_text("hello\n")
    git("add", "a.txt")
    git("commit", "-q", "-m", "first commit")
    return tmp_path


def test_returns_stdout(repo: Path) -> None:
    assert run_git(["log", "--format=%s"], repo) == "first commit\n"


def test_failure_raises_git_error(repo: Path) -> None:
    with pytest.raises(GitError, match="failed"):
        run_git(["show", "no-such-revision"], repo)


def test_truncates_long_output(repo: Path) -> None:
    out = run_git(["log", "--format=%s"], repo, max_chars=5)
    assert out.startswith("first")
    assert "truncated" in out
