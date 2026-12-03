"""Summarize a split: accuracy, cost, head-to-head, and WHY each miss missed.

Reads only local files (results/*.jsonl, traces/, the kernel clone). No LLM calls.
Writes results/summary-<split>.json, which the README, charts and PDF are built from.
"""

import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from fixes_finder.baseline.szz import szz_votes
from fixes_finder.dataset.models import Case, Prediction
from fixes_finder.eval.metrics import accuracy_at_k, hit_at_k

# Why a top-1 guess missed. "Suspects" = every commit git blame names for the
# lines the fix changes (SZZ's raw evidence, also shown to the agent).
NO_ANSWER = "no answer"  # nothing usable came back
JUDGED_WRONG = "culprit was a suspect, picked another"  # evidence had it; ranking/judgment failed
BEYOND_BLAME = "culprit not in blame at all"  # e.g. fix only adds code, or a refactor hid it


def classify_miss(predictions: list[str], targets: list[str], suspects: set[str]) -> str:
    if not predictions:
        return NO_ANSWER
    if any(t in suspects for t in targets):
        return JUDGED_WRONG
    return BEYOND_BLAME


def read_predictions(path: Path) -> dict[str, Prediction]:
    lines = path.read_text("utf-8").splitlines()
    preds = (Prediction.model_validate_json(line) for line in lines if line)
    return {p.fix_sha: p for p in preds}


def cost_stats(trace_dir: Path, fix_shas: list[str]) -> dict[str, Any] | None:
    """Tokens, latency and tool use per case, from the (gitignored) trace files."""
    traces = []
    for sha in fix_shas:
        path = trace_dir / f"{sha[:12]}.json"
        if path.exists():
            traces.append(json.loads(path.read_text("utf-8")))
    if not traces:
        return None
    tokens = [t["usage"]["input_tokens"] + t["usage"]["output_tokens"] for t in traces]
    seconds = [t["seconds"] for t in traces]
    calls = [len(t["tool_calls"]) for t in traces]
    tools = Counter(c["tool"] for t in traces for c in t["tool_calls"])
    return {
        "cases": len(traces),
        "median_tokens": statistics.median(tokens),
        "total_tokens": sum(tokens),
        "median_seconds": statistics.median(seconds),
        "mean_tool_calls": round(statistics.mean(calls), 1),
        "tool_use": dict(tools.most_common()),
    }


def summarize(
    repo: Path,
    split: str,
    cases: list[Case],
    results_dir: Path = Path("results"),
    traces_dir: Path = Path("traces"),
) -> dict[str, Any]:
    by_sha = {c.fix_sha: c for c in cases}
    methods = {
        path.name.removesuffix(f"-{split}.jsonl"): read_predictions(path)
        for path in sorted(results_dir.glob(f"*-{split}.jsonl"))
    }
    suspects_cache: dict[str, set[str]] = {}

    def suspects(case: Case) -> set[str]:
        if case.fix_sha not in suspects_cache:
            suspects_cache[case.fix_sha] = set(szz_votes(repo, case))
        return suspects_cache[case.fix_sha]

    def score(preds: dict[str, Prediction], shas: list[str]) -> dict[str, Any]:
        rows = [(preds[sha], by_sha[sha]) for sha in shas]
        pairs = [(p.predictions, c.targets) for p, c in rows]
        misses = Counter(
            classify_miss(p.predictions, c.targets, suspects(c))
            for p, c in rows
            if not hit_at_k(p.predictions, c.targets, 1)
        )
        return {
            "cases": len(rows),
            "top1": accuracy_at_k(pairs, 1),
            "top3": accuracy_at_k(pairs, 3),
            "misses": dict(misses),
        }

    summary: dict[str, Any] = {"split": split, "cases_in_split": len(cases), "methods": {}}
    for method, preds in methods.items():
        shas = [sha for sha in preds if sha in by_sha]
        summary["methods"][method] = {
            **score(preds, shas),
            "cost": cost_stats(traces_dir / method / split, shas),
        }

    # Head-to-head vs SZZ on exactly the cases both methods answered. Compare
    # these numbers, not the per-method ones above, which may cover different cases.
    szz = methods.get("szz", {})
    summary["head_to_head"] = {}
    for method, preds in methods.items():
        if method == "szz":
            continue
        common = [sha for sha in preds if sha in szz and sha in by_sha]
        tally: Counter[str] = Counter()
        for sha in common:
            targets = by_sha[sha].targets
            a = hit_at_k(preds[sha].predictions, targets, 1)
            b = hit_at_k(szz[sha].predictions, targets, 1)
            tally["both" if a and b else "only agent" if a else "only szz" if b else "neither"] += 1
        summary["head_to_head"][method] = {
            "cases": len(common),
            **tally,
            "agent": score(preds, common),
            "szz": score(szz, common),
        }
    return summary
