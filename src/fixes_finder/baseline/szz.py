"""The SZZ algorithm (Sliwerski, Zimmermann, Zeller, 2005), the standard baseline.

Idea: the lines a fix changes were probably written by the commit that caused
the bug. So: blame those lines in the version just before the fix, and vote.
The commit that wrote the most touched lines ranks first.

Known weaknesses (good interview talking points):
- the buggy commit may not be the last one to touch the line (refactors, renames)
- a fix that only ADDS code (e.g. a missing check) has no buggy line to blame
- whitespace or comment changes "steal" blame; `-w` helps with whitespace only
"""

import re
from collections import Counter
from pathlib import Path

from fixes_finder.baseline.diff_parse import to_ranges, touched_old_lines
from fixes_finder.dataset.build import MLX5_PATHS
from fixes_finder.dataset.models import Case
from fixes_finder.gitrepo import run_git

# In `--line-porcelain` output each blamed line starts with: <40-hex sha> <old> <new>
BLAME_HEADER_RE = re.compile(r"^([0-9a-f]{40}) \d+ \d+")


def blamed_commits(porcelain: str) -> Counter[str]:
    """Count how many lines each commit owns in `git blame --line-porcelain` output."""
    votes: Counter[str] = Counter()
    for line in porcelain.splitlines():
        match = BLAME_HEADER_RE.match(line)
        if match:
            votes[match.group(1)] += 1
    return votes


def szz_votes(repo: Path, case: Case) -> Counter[str]:
    """Blame every old line the fix touched; return line counts per commit."""
    diff = run_git(["diff", "-U0", "--no-color", case.parent_sha, case.fix_sha], repo)
    votes: Counter[str] = Counter()
    for path, lines in touched_old_lines(diff).items():
        # Only mlx5 files: our clone only has their history downloaded, and
        # blaming anything else would fetch from the network one file at a time.
        if not any(path.startswith(p + "/") for p in MLX5_PATHS):
            continue
        ranges = [arg for a, b in to_ranges(lines) for arg in ("-L", f"{a},{b}")]
        porcelain = run_git(
            ["blame", "-w", "--line-porcelain", *ranges, case.parent_sha, "--", path],
            repo,
            timeout=120,
        )
        votes.update(blamed_commits(porcelain))
    return votes


def szz_top3(repo: Path, case: Case) -> list[str]:
    """The 3 commits that own the most touched lines, best first."""
    return [sha for sha, _ in szz_votes(repo, case).most_common(3)]
