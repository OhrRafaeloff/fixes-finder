"""Read a unified diff and list which OLD lines the fix touched.

A fix usually changes or deletes the buggy lines. Those lines, in the version
before the fix, are where the bug lives, so they are what we `git blame`.

Diff made with `-U0` (zero context lines). A hunk header looks like:
    @@ -120,3 +120,4 @@ static int mlx5e_open(...)
        ^^^^^^ old file: starts at line 120, 3 lines changed/deleted
               ^^^^^^ new file: starts at line 120, 4 lines
"""

import re

# "-120,3" or "-120" (count 1 when the ",3" part is missing)
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


def touched_old_lines(diff: str) -> dict[str, list[int]]:
    """Map each changed file (old path) to the old line numbers the diff touched.

    - Changed/deleted lines: blame those exact lines.
    - Pure insertions (old count 0): blame the line just before the insertion,
      since new code is often added to fix what the code around it got wrong.
    New files are skipped: they have no history to blame.
    """
    result: dict[str, list[int]] = {}
    path: str | None = None
    for line in diff.splitlines():
        if line.startswith("--- "):
            old = line[4:]
            path = old[2:] if old.startswith("a/") else None  # "/dev/null" = new file
            continue
        match = HUNK_RE.match(line)
        if not match or path is None:
            continue
        start = int(match.group(1))
        count = int(match.group(2)) if match.group(2) is not None else 1
        # count 0 = pure insertion after line `start` (0 = top of file): blame that line
        lines = list(range(start, start + count)) if count > 0 else [max(start, 1)]
        result.setdefault(path, []).extend(lines)
    return result


def to_ranges(lines: list[int]) -> list[tuple[int, int]]:
    """[3, 4, 5, 9] -> [(3, 5), (9, 9)]. Fewer `-L` arguments for git blame."""
    ranges: list[tuple[int, int]] = []
    for n in sorted(set(lines)):
        if ranges and n == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], n)  # extend the current run
        else:
            ranges.append((n, n))  # start a new run
    return ranges
