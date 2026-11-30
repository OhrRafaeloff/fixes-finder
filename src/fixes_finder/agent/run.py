"""Run the agent over a split: resumable, budgeted, with a trace file per case."""

import json
import time
from collections.abc import Callable
from pathlib import Path

from fixes_finder.agent.loop import run_agent
from fixes_finder.agent.prompt import blame_evidence, first_message, parse_answer
from fixes_finder.agent.tools import ToolBox, ToolError
from fixes_finder.baseline.szz import szz_votes
from fixes_finder.dataset.build import MLX5_PATHS, commit_subject
from fixes_finder.dataset.models import Case, Prediction
from fixes_finder.gitrepo import run_git
from fixes_finder.llm.base import Chat
from fixes_finder.llm.retry import RetriesExhaustedError

MAX_DIFF_CHARS = 12_000


def fix_diff(repo: Path, case: Case) -> str:
    """The fix's diff (mlx5 files only), as the agent sees it."""
    args = ["diff", "--no-color", case.parent_sha, case.fix_sha, "--", *MLX5_PATHS]
    return run_git(args, repo, max_chars=MAX_DIFF_CHARS)


def solve_case(
    repo: Path,
    case: Case,
    chat: Chat,
    method: str,
    max_steps: int,
    trace_dir: Path,
    blame_hint: bool = True,
) -> Prediction:
    toolbox = ToolBox(repo, case.parent_sha)
    evidence = None
    if blame_hint:  # start from SZZ's raw data: who last touched the changed lines
        votes = szz_votes(repo, case).most_common(5)
        evidence = blame_evidence([(sha, n, commit_subject(repo, sha)) for sha, n in votes])
    task = first_message(case.message, fix_diff(repo, case), evidence)
    started = time.monotonic()
    final = run_agent(chat, toolbox, task, max_steps)
    answer = parse_answer(final.text)

    predictions: list[str] = []
    for sha in answer.candidates if answer else []:
        try:
            full = toolbox.resolve_commit(sha)  # same checks as the tools: real, older commit
        except ToolError:
            continue  # hallucinated or future SHA: drop it
        if full not in predictions:
            predictions.append(full)

    trace = {
        "fix_sha": case.fix_sha,
        "method": method,
        "seconds": round(time.monotonic() - started, 1),
        "tool_calls": toolbox.calls,
        "final_text": final.text,
        "predictions": predictions,
        "usage": chat.usage.model_dump(),
    }
    trace_dir.mkdir(parents=True, exist_ok=True)
    (trace_dir / f"{case.fix_sha[:12]}.json").write_text(json.dumps(trace, indent=2), "utf-8")
    error = None if answer else "no parseable answer"
    return Prediction(fix_sha=case.fix_sha, method=method, predictions=predictions, error=error)


def run_split(
    repo: Path,
    cases: list[Case],
    new_chat: Callable[[], Chat],
    method: str,
    out: Path,
    trace_dir: Path,
    max_steps: int = 12,
    limit: int | None = None,
    blame_hint: bool = True,
) -> int:
    """Solve cases not already in `out`. Returns how many were solved this run."""
    done: set[str] = set()
    if out.exists():  # resume: skip cases a previous run already finished
        done = {json.loads(line)["fix_sha"] for line in out.read_text("utf-8").splitlines() if line}
    todo = [c for c in cases if c.fix_sha not in done][:limit]
    out.parent.mkdir(parents=True, exist_ok=True)

    solved = 0
    for i, case in enumerate(todo, 1):
        try:
            pred = solve_case(repo, case, new_chat(), method, max_steps, trace_dir, blame_hint)
        except RetriesExhaustedError as exc:
            print(f"\nstopping: {exc}\nre-run the same command later to resume.")
            break
        with out.open("a", encoding="utf-8", newline="\n") as f:  # append = crash-safe progress
            f.write(pred.model_dump_json() + "\n")
        solved += 1
        print(f"{i}/{len(todo)} {case.fix_sha[:12]} -> {[p[:12] for p in pred.predictions]}")
    return solved
