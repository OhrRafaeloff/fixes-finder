"""The `Case` model: one row of the dataset, one line of a .jsonl file."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Split = Literal["dev", "test"]


class Case(BaseModel):
    """One evaluation case: a fix commit plus the commit(s) that introduced the bug."""

    fix_sha: str  # full 40-char SHA of the fix. Hidden from the agent.
    parent_sha: str  # the fix's parent. The agent's tools only see history up to here.
    author_date: datetime  # when the fix was written (decides dev vs test)
    split: Split
    # The fix's commit message with every `Fixes:` line removed and the target's
    # SHA and subject masked. This is what the agent reads.
    message: str
    targets: list[str]  # full SHAs of the bug-introducing commits = the answer key
    target_subjects: list[str]  # for reports only; never shown to the agent


class Prediction(BaseModel):
    """One method's answer for one case. The same shape for the baseline and the agent."""

    fix_sha: str  # which case this answers
    method: str  # e.g. "szz" or "agent:gemini-3.5-flash-lite"
    predictions: list[str]  # up to 3 full SHAs, best guess first
    error: str | None = None  # set if the method crashed on this case
