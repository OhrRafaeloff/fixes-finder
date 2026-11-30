"""What the agent is told. Kept in one place so prompt changes are easy to diff."""

import json
import re

from pydantic import BaseModel, ValidationError

SYSTEM_PROMPT = """\
You are a Linux kernel engineer investigating the mlx5 driver (NVIDIA ConnectX NICs).
You get a bug-fix commit: its message and its diff. The "Fixes:" tag was removed.
Your job: find the earlier commit that INTRODUCED the bug this patch fixes.

You can only see history from before the fix. Use the tools to investigate:
- git_blame the lines the fix changes (and nearby lines), then git_show suspects
- for fixes that only ADD code (a missing check, a missing unlock), find which
  commit created the code path that needed it, not just who last touched nearby lines
- git_log with a path or grep to see how the code evolved

Be efficient: you have a limited number of tool calls.
When done, reply with ONLY this JSON, best suspect first, at most 3:
{"candidates": ["<sha>", "<sha>", "<sha>"], "reason": "<one sentence>"}
"""

FINAL_NUDGE = (
    "You are out of tool calls. Reply now with ONLY the JSON answer: "
    '{"candidates": [...], "reason": "..."}'
)


def first_message(message: str, diff: str, evidence: str | None = None) -> str:
    text = f"## Fix commit message\n\n{message}\n\n## Fix diff\n\n{diff}"
    if evidence:
        text += f"\n\n## Blame evidence\n\n{evidence}"
    return text


def blame_evidence(votes: list[tuple[str, int, str]]) -> str:
    """Describe who last touched the changed lines: [(sha, lines, subject), ...].

    This is the SZZ baseline's raw data. The agent's job is to judge it, not copy it:
    the last commit to touch a line is often a refactor, not the bug.
    """
    if not votes:
        return "git blame found no old lines to blame (the fix only adds new code or files)."
    rows = [f"- {sha[:12]} wrote {n} of the changed lines: {subject}" for sha, n, subject in votes]
    return (
        "Commits that last touched the lines this fix changes, in the version before "
        "the fix (most lines first). The last toucher is NOT always the culprit: check "
        "whether it really introduced the bug, or only moved or reformatted the code.\n"
        + "\n".join(rows)
    )


class Answer(BaseModel):
    candidates: list[str]
    reason: str = ""


JSON_RE = re.compile(r"\{.*\}", re.DOTALL)  # first "{" to last "}"


def parse_answer(text: str | None) -> Answer | None:
    """Pull the JSON answer out of the model's text (it may wrap it in ```json fences)."""
    if not text:
        return None
    match = JSON_RE.search(text)
    if not match:
        return None
    try:
        answer = Answer.model_validate(json.loads(match.group(0)))
    except (json.JSONDecodeError, ValidationError):
        return None
    answer.candidates = answer.candidates[:3]
    return answer
