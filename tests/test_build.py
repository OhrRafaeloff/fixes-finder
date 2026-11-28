"""Tests for the dataset builder. Most use fake text; one builds a tiny real git repo."""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from fixes_finder.dataset.build import (
    MASK_SHA,
    MASK_SUBJECT,
    build_cases,
    mask_message,
    parse_log_records,
    read_jsonl,
    strip_fixes_lines,
    write_jsonl,
)
from fixes_finder.dataset.split import assign_split

# --- split -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2024-12-31T23:00:00+00:00", None),  # too old
        ("2025-01-01T00:00:00+00:00", "dev"),
        ("2026-05-31T12:00:00+00:00", "dev"),
        ("2026-06-15T12:00:00+00:00", None),  # buffer month
        ("2026-08-01T00:00:00+00:00", "test"),
        ("2026-07-31T22:00:00-05:00", "test"),  # 03:00 UTC on Aug 1
    ],
)
def test_assign_split(when: str, expected: str | None) -> None:
    assert assign_split(datetime.fromisoformat(when)) == expected


# --- parsing git log output --------------------------------------------------


def test_parse_log_records() -> None:
    raw = (
        "\x1eaaa\x00ppp\x002026-08-02T10:00:00+02:00\x00subj\n\nbody\n\x1ebbb\x00qqq rrr\x00"
        "2025-03-01T00:00:00+00:00\x00other\n"
    )
    [(sha1, parents1, date1, msg1), (sha2, parents2, _, _)] = parse_log_records(raw)
    assert (sha1, parents1, msg1) == ("aaa", ["ppp"], "subj\n\nbody")
    assert date1.astimezone(UTC).hour == 8
    assert (sha2, parents2) == ("bbb", ["qqq", "rrr"])


# --- removing and masking the answer ----------------------------------------


def test_strip_removes_tag_and_its_wrapped_line() -> None:
    msg = (
        "Subject\n\nBody.\n\n"
        "Fixes: 05ac2c0b7438 ('net/mlx5: Fix race and\nhealth work')\n"
        "Signed-off-by: X"
    )
    assert strip_fixes_lines(msg) == "Subject\n\nBody.\n\nSigned-off-by: X"


def test_strip_keeps_prose_mentioning_fixes() -> None:
    msg = 'Subject\n\nThis fixes the bug.\nFixes: abc1234 ("x")'
    assert strip_fixes_lines(msg) == "Subject\n\nThis fixes the bug."


def test_mask_hides_target_sha_and_subject_but_not_other_shas() -> None:
    target = "9d608a40c2d4" + "0" * 28
    msg = (
        'Subject\n\nCommit 9d608a40c2d4 ("net/mlx5e: TC, track peer flows") broke it.\n'
        "Related to deadbeef123.\n"
        'Fixes: 9d608a40c2d4 ("net/mlx5e: TC, track peer flows")\n'
    )
    out = mask_message(msg, [target], ["net/mlx5e: TC, track peer flows"])
    assert "9d608a40c2d4" not in out and "track peer flows" not in out
    assert MASK_SHA in out and MASK_SUBJECT in out
    assert "deadbeef123" in out  # not the answer, so it stays as a clue


# --- end to end on a tiny real repo ------------------------------------------


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=True, text=True
    )
    return out.stdout.strip()


def commit(repo: Path, path: str, text: str, message: str, date: str) -> str:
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


def test_build_cases_end_to_end(tmp_path: Path) -> None:
    """Needs your parse_fixes_tags. This fails with NotImplementedError until you write it."""
    git(tmp_path, "init", "-q")
    f = "drivers/net/ethernet/mellanox/mlx5/core/en_main.c"
    bug = commit(tmp_path, f, "v1\n", "net/mlx5e: Add feature", "2026-07-01T00:00:00+00:00")
    commit(
        tmp_path,
        f,
        "v2\n",
        f'net/mlx5e: Fix feature\n\nFixes: {bug[:12]} ("net/mlx5e: Add feature")\n'
        'Fixes: 1234567 ("does not exist")\n',
        "2026-09-01T00:00:00+00:00",
    )

    cases, drops = build_cases(tmp_path)

    [case] = cases
    assert case.split == "test" and case.targets == [bug]
    assert bug[:12] not in case.message and "Fixes:" not in case.message
    assert drops["tag_sha_unresolved"] == 1

    out = tmp_path / "out" / "test.jsonl"
    write_jsonl(cases, out)
    assert read_jsonl(out) == cases  # what we save is exactly what we load back
