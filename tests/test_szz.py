"""Tests for the SZZ baseline: diff parsing, blame parsing, and a tiny real repo."""

from datetime import UTC, datetime
from pathlib import Path

from gitutil import commit, git

from fixes_finder.baseline.diff_parse import to_ranges, touched_old_lines
from fixes_finder.baseline.szz import blamed_commits, szz_top3
from fixes_finder.dataset.models import Case

DIFF = """\
diff --git a/drivers/.../en_main.c b/drivers/.../en_main.c
--- a/drivers/net/ethernet/mellanox/mlx5/core/en_main.c
+++ b/drivers/net/ethernet/mellanox/mlx5/core/en_main.c
@@ -120,3 +120,4 @@ static int mlx5e_open(struct net_device *dev)
-a
-b
-c
+x
@@ -200,0 +202,2 @@ static void f(void)
+if (!p)
+	return;
@@ -300 +303 @@
-old
+new
diff --git a/new.c b/new.c
--- /dev/null
+++ b/new.c
@@ -0,0 +1 @@
+hello
"""


def test_touched_old_lines() -> None:
    assert touched_old_lines(DIFF) == {
        "drivers/net/ethernet/mellanox/mlx5/core/en_main.c": [120, 121, 122, 200, 300]
    }  # 3 changed lines, 1 neighbour of an insertion, 1 line with no ",count"; new.c skipped


def test_to_ranges() -> None:
    assert to_ranges([9, 3, 4, 5, 4]) == [(3, 5), (9, 9)]


def test_blamed_commits_counts_lines() -> None:
    a, b = "a" * 40, "b" * 40
    porcelain = f"{a} 1 1 2\nauthor X\n\tline\n{a} 2 2\n\tline\n{b} 7 3 1\n\tline\n"
    assert blamed_commits(porcelain) == {a: 2, b: 1}


def test_szz_finds_the_commit_that_wrote_the_changed_line(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q")
    f = "drivers/net/ethernet/mellanox/mlx5/core/en_main.c"
    commit(tmp_path, f, "one\ntwo\nthree\n", "add file", "2026-01-01T00:00:00+00:00")
    bug = commit(tmp_path, f, "one\nTWO-buggy\nthree\n", "break it", "2026-02-01T00:00:00+00:00")
    fix = commit(tmp_path, f, "one\ntwo-fixed\nthree\n", "fix it", "2026-09-01T00:00:00+00:00")
    case = Case(
        fix_sha=fix,
        parent_sha=bug,  # the fix's parent happens to be the buggy commit here
        author_date=datetime(2026, 9, 1, tzinfo=UTC),
        split="test",
        message="fix it",
        targets=[bug],
        target_subjects=["break it"],
    )
    assert szz_top3(tmp_path, case) == [bug]
