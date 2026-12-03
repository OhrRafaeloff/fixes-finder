"""Prose for the PDF report. Numbers here must match results/summary-*.json."""

NARRATIVE: dict[str, list[str]] = {
    "intro": [
        "When a Linux kernel bug is fixed, the patch carries a <b>Fixes:</b> tag naming the "
        "commit that introduced the bug. Stable-kernel maintainers rely on it to decide "
        "which releases need the fix, but authors often forget it or get it wrong.",
        "<b>fixes-finder</b> takes real bug fixes from the Mellanox/NVIDIA <b>mlx5</b> "
        "networking driver, removes the tag, and asks an LLM agent to find the "
        "bug-introducing commit by investigating git history. The answer is scored "
        "against the real tag, and compared with <b>SZZ</b>, the standard git-blame "
        "baseline from software-engineering research.",
    ],
    "how": [
        "<b>Dataset:</b> every mlx5 commit with a Fixes: tag since 2025, split by date. "
        "Dev = Jan 2025 to May 2026 (tuning allowed), test = Aug 2026 onward, scored once. "
        "The two-month gap keeps related fixes from leaking across the split.",
        "<b>Masking:</b> the Fixes: line, the target's SHA and its subject are removed from "
        "the message, so the answer is never handed over.",
        "<b>Agent:</b> starts from the fix diff and the git-blame evidence for the changed "
        "lines, then uses five read-only, sandboxed git tools that cannot see the fix "
        "itself or anything newer. It returns up to three ranked guesses.",
        "<b>Checking:</b> every guessed SHA is resolved in the real repo; hallucinated or "
        "too-new commits are dropped before scoring.",
    ],
    "results": [],  # filled in by make_report.main from the summary
    "misses": [],
    "engineering": [
        "<b>Provider-agnostic agent loop</b> behind a small Chat interface; the Gemini adapter "
        "keeps the model's thought signatures intact between tool calls.",
        "<b>Runs on a free tier:</b> a client-side rate limiter (requests and tokens per "
        "minute), retry with exponential backoff and jitter, an on-disk response cache, and "
        "resumable runs that pick up where a daily quota stopped them.",
        "<b>Leak-proof evaluation:</b> time-based split, masked messages, tools pinned to "
        "the fix's parent commit, and a test set that was run exactly once.",
        "<b>Tested without the network:</b> 65 tests build tiny real git repos and use stub "
        "LLM clients; CI blocks sockets, lints, type-checks (mypy strict) and scans for "
        "secrets (gitleaks, also as a pre-commit hook).",
        "<b>Full traces</b> of every tool call, token count and timing for each case, and a "
        "failure taxonomy computed from them.",
    ],
    "limits": [
        "One driver and one small, cheap model; tens of cases per split, so differences of a "
        "few cases are within noise.",
        "The model may have seen kernel history during training. The test fixes are recent "
        "(Aug 2026 onward), but the commits it must find can be years older.",
        "Next: compare stronger models (Claude, DeepSeek) on the same harness, let the agent "
        "follow code through refactors (git log -L), and widen to more drivers.",
    ],
}
