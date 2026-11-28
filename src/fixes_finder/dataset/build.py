"""Turn mlx5 fix commits in the kernel repo into evaluation cases (`Case` rows).

Pipeline for each fix commit:
  1. find its `Fixes:` tags             (parse_fixes_tags, the part you write)
  2. resolve each short SHA to a full one, and check it is an older ancestor
  3. remove the tags and mask the answer in the message, so the agent can't read it
  4. put it in dev or test by author date
Anything we drop is counted, so the README can say exactly what was left out and why.
"""

import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from fixes_finder.dataset.fixes_tag import parse_fixes_tags
from fixes_finder.dataset.models import Case
from fixes_finder.dataset.split import DEV_START, assign_split
from fixes_finder.gitrepo import GitError, run_git

MLX5_PATHS = ["drivers/net/ethernet/mellanox/mlx5", "include/linux/mlx5"]

# Separators for `git log --format`: \x1e starts a new commit, \x00 splits its fields.
# Neither byte can appear in a commit message, so splitting on them is safe.
RECORD_SEP = "\x1e"
FIELD_SEP = "\x00"
LOG_FORMAT = "%x1e%H%x00%P%x00%aI%x00%B"  # full SHA, parent SHAs, ISO author date, message

HEX_RE = re.compile(r"\b[0-9a-f]{7,40}\b")  # anything that looks like a (short) SHA
MASK_SHA = "<masked-sha>"
MASK_SUBJECT = "<masked-subject>"


def list_fix_commits(repo: Path) -> list[tuple[str, list[str], datetime, str]]:
    """Return (sha, parents, author_date, message) for every mlx5 commit with a Fixes: line."""
    raw = run_git(
        [
            "log",
            "--no-merges",
            # --since filters by commit date, which is never earlier than the author
            # date, so no dev/test commit is missed. assign_split() filters exactly later.
            f"--since={DEV_START.isoformat()}",
            "--grep=^Fixes:",  # message has a line starting with "Fixes:"
            f"--format={LOG_FORMAT}",
            "--end-of-options",
            "HEAD",
            "--",
            *MLX5_PATHS,
        ],
        repo,
        timeout=300,
    )
    return parse_log_records(raw)


def parse_log_records(raw: str) -> list[tuple[str, list[str], datetime, str]]:
    """Split `git log --format=LOG_FORMAT` output into one tuple per commit."""
    commits = []
    for record in raw.split(RECORD_SEP):
        if not record.strip():
            continue  # text before the first separator is empty
        sha, parents, date, message = record.split(FIELD_SEP, 3)
        commits.append((sha, parents.split(), datetime.fromisoformat(date), message.strip()))
    return commits


def resolve_sha(repo: Path, short_sha: str) -> str | None:
    """Full SHA of the commit `short_sha` names, or None if missing or ambiguous."""
    try:
        out = run_git(
            ["rev-parse", "--verify", "--quiet", "--end-of-options", f"{short_sha}^{{commit}}"],
            repo,
        )
    except GitError:
        return None
    return out.strip() or None


def is_ancestor(repo: Path, older: str, newer: str) -> bool:
    """True if `older` is in the history of `newer` (or is the same commit)."""
    try:
        run_git(["merge-base", "--is-ancestor", older, newer], repo)
    except GitError as exc:
        if exc.returncode == 1:  # exit 1 means "no", not "broken"
            return False
        raise
    return True


def commit_subject(repo: Path, sha: str) -> str:
    """First line of a commit's message."""
    return run_git(["log", "-1", "--format=%s", "--end-of-options", sha], repo).strip()


def strip_fixes_lines(message: str) -> str:
    """Remove every `Fixes:` line, plus lines a long tag wrapped onto.

    A wrapped tag looks like:  Fixes: 05ac2c0b7438 ('net/mlx5: Fix race between ... and
                               health work')
    We keep dropping lines until the parentheses balance again (at most 2 extra lines).
    """
    kept: list[str] = []
    open_parens = 0
    extra_lines = 0
    for line in message.splitlines():
        if open_parens > 0 and extra_lines < 2:  # still inside a wrapped tag
            open_parens += line.count("(") - line.count(")")
            extra_lines += 1
            continue
        if line.lower().startswith("fixes:"):
            open_parens = line.count("(") - line.count(")")
            extra_lines = 0
            continue
        open_parens = 0
        kept.append(line)
    return "\n".join(kept).strip()


def mask_message(message: str, targets: list[str], subjects: list[str]) -> str:
    """Strip the tags, then hide any other mention of the answer in the body."""
    text = strip_fixes_lines(message)
    for subject in subjects:
        if subject:
            text = text.replace(subject, MASK_SUBJECT)

    def hide_target_sha(match: re.Match[str]) -> str:
        word = match.group(0)
        # Mask only if it is a prefix of a real target; other SHAs are fair clues.
        return MASK_SHA if any(t.startswith(word) for t in targets) else word

    return HEX_RE.sub(hide_target_sha, text)


def build_cases(repo: Path) -> tuple[list[Case], Counter[str]]:
    """Build all dev and test cases. Also returns counts of what was dropped and why."""
    cases: list[Case] = []
    drops: Counter[str] = Counter()

    for sha, parents, author_date, message in list_fix_commits(repo):
        split = assign_split(author_date)
        if split is None:
            drops["outside_date_windows"] += 1
            continue
        parent = parents[0]  # --no-merges guarantees exactly one parent

        tags = parse_fixes_tags(message)
        if not tags:
            drops["tag_unparseable"] += 1  # git's grep matched, our parser didn't
            continue

        targets: list[str] = []
        for tag in tags:
            full = resolve_sha(repo, tag.sha)
            if full is None:
                drops["tag_sha_unresolved"] += 1
            elif not is_ancestor(repo, full, parent):
                drops["tag_sha_not_ancestor"] += 1  # e.g. points at a commit in another branch
            elif full not in targets:
                targets.append(full)
        if not targets:
            drops["no_valid_target"] += 1
            continue

        subjects = [commit_subject(repo, t) for t in targets]
        cases.append(
            Case(
                fix_sha=sha,
                parent_sha=parent,
                author_date=author_date,
                split=split,
                message=mask_message(message, targets, subjects),
                targets=targets,
                target_subjects=subjects,
            )
        )

    cases.sort(key=lambda c: c.author_date)  # oldest first, so files diff cleanly
    return cases, drops


def write_jsonl(cases: list[Case], path: Path) -> None:
    """One JSON object per line. Easy to append to, stream, and diff in git."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for case in cases:
            f.write(case.model_dump_json() + "\n")


def read_jsonl(path: Path) -> list[Case]:
    """Inverse of write_jsonl: pydantic re-checks every field as it loads."""
    with path.open(encoding="utf-8") as f:
        return [Case.model_validate_json(line) for line in f if line.strip()]
