"""Command-line entry point: `uv run fixes-finder <command>`."""

import argparse
import tomllib
from pathlib import Path
from typing import Any


def load_toml(path: Path = Path("config.toml")) -> dict[str, Any]:
    """Read the non-secret settings file (never .env)."""
    with path.open("rb") as f:
        return tomllib.load(f)


def main() -> None:
    parser = argparse.ArgumentParser(prog="fixes-finder")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-config", help="verify the API key for LLM_PROVIDER is set")
    build = sub.add_parser("build-dataset", help="write data/dev.jsonl and data/test.jsonl")
    build.add_argument("--repo", type=Path, help="kernel clone (default: config.toml)")
    build.add_argument("--out", type=Path, default=Path("data"))
    base = sub.add_parser("baseline", help="run SZZ (git blame) on a split")
    base.add_argument("--split", choices=["dev", "test"], default="dev")
    base.add_argument("--repo", type=Path, help="kernel clone (default: config.toml)")
    score = sub.add_parser("score", help="top-1/top-3 accuracy of a results file")
    score.add_argument("--method", default="szz")
    score.add_argument("--split", choices=["dev", "test"], default="dev")
    agent = sub.add_parser("run-agent", help="run the LLM agent on a split (resumable)")
    agent.add_argument("--split", choices=["dev", "test"], default="dev")
    agent.add_argument("--limit", type=int, default=5, help="max new cases this run")
    agent.add_argument("--max-steps", type=int, default=12)
    agent.add_argument(
        "--no-blame-hint", dest="blame_hint", action="store_false", help="don't show blame evidence"
    )
    report = sub.add_parser("report", help="write results/summary-<split>.json (no LLM calls)")
    report.add_argument("--split", choices=["dev", "test"], default="dev")
    args = parser.parse_args()

    if args.command == "report":
        import json

        from fixes_finder.dataset.build import read_jsonl
        from fixes_finder.eval.report import summarize

        repo = Path(load_toml()["paths"]["kernel_repo"])
        cases = read_jsonl(Path("data") / f"{args.split}.jsonl")
        summary = summarize(repo, args.split, cases)
        out = Path("results") / f"summary-{args.split}.json"
        out.write_text(json.dumps(summary, indent=2) + "\n", "utf-8", newline="\n")
        for method, m in summary["methods"].items():
            print(f"{method:40} n={m['cases']:3}  top-1 {m['top1']:.0%}  top-3 {m['top3']:.0%}")
        print(f"wrote {out}")
        return

    if args.command == "run-agent":
        from fixes_finder.agent.prompt import SYSTEM_PROMPT
        from fixes_finder.agent.run import run_split
        from fixes_finder.agent.tools import TOOL_SPECS
        from fixes_finder.config import Settings, get_api_key
        from fixes_finder.dataset.build import read_jsonl
        from fixes_finder.llm.cache import DiskCache
        from fixes_finder.llm.gemini import GeminiChat, make_client
        from fixes_finder.llm.throttle import RateLimiter

        cfg = load_toml()
        model = cfg["llm"]["gemini_model"]
        limits = cfg["rate_limits"][model.replace(".", "-")]
        client = make_client(get_api_key(Settings(), "gemini"))  # clear error if key missing
        limiter = RateLimiter(rpm=limits["rpm"], tpm=limits["tpm"])  # shared by all cases
        cache = DiskCache(Path("data/cache"))
        method = f"agent-{model}" + ("+blame" if args.blame_hint else "")

        def new_chat() -> GeminiChat:
            return GeminiChat(client, model, SYSTEM_PROMPT, TOOL_SPECS, limiter, cache)

        run_split(
            repo=Path(cfg["paths"]["kernel_repo"]),
            cases=read_jsonl(Path("data") / f"{args.split}.jsonl"),
            new_chat=new_chat,
            method=method,
            out=Path("results") / f"{method}-{args.split}.jsonl",
            trace_dir=Path("traces") / method / args.split,
            max_steps=args.max_steps,
            limit=args.limit,
            blame_hint=args.blame_hint,
        )
        return

    if args.command == "score":
        from fixes_finder.dataset.build import read_jsonl
        from fixes_finder.dataset.models import Prediction
        from fixes_finder.eval.metrics import accuracy_at_k

        targets = {c.fix_sha: c.targets for c in read_jsonl(Path("data") / f"{args.split}.jsonl")}
        lines = (Path("results") / f"{args.method}-{args.split}.jsonl").read_text("utf-8")
        preds = [Prediction.model_validate_json(line) for line in lines.splitlines() if line]
        pairs = [(p.predictions, targets[p.fix_sha]) for p in preds]
        print(f"{args.method} on {args.split} ({len(pairs)} cases)")
        for k in (1, 3):
            print(f"  top-{k}: {accuracy_at_k(pairs, k):.0%}")
        return

    if args.command == "baseline":
        from fixes_finder.baseline.szz import szz_top3
        from fixes_finder.dataset.build import read_jsonl
        from fixes_finder.dataset.models import Prediction
        from fixes_finder.gitrepo import GitError

        repo = args.repo or Path(load_toml()["paths"]["kernel_repo"])
        cases = read_jsonl(Path("data") / f"{args.split}.jsonl")
        out = Path("results") / f"szz-{args.split}.jsonl"
        out.parent.mkdir(exist_ok=True)
        with out.open("w", encoding="utf-8", newline="\n") as f:
            for i, case in enumerate(cases, 1):
                pred = Prediction(fix_sha=case.fix_sha, method="szz", predictions=[])
                try:
                    pred.predictions = szz_top3(repo, case)
                except GitError as exc:  # record the failure, keep going
                    pred.error = str(exc)[:300]
                f.write(pred.model_dump_json() + "\n")
                print(f"\r{i}/{len(cases)}", end="", flush=True)
        print(f"\nwrote {out}")
        return

    if args.command == "build-dataset":
        from fixes_finder.dataset.build import build_cases, write_jsonl

        repo = args.repo or Path(load_toml()["paths"]["kernel_repo"])
        cases, drops = build_cases(repo)
        for split in ("dev", "test"):
            rows = [c for c in cases if c.split == split]
            write_jsonl(rows, args.out / f"{split}.jsonl")
            print(f"{split}: {len(rows)} cases -> {args.out / f'{split}.jsonl'}")
        print("dropped:", dict(drops) or "nothing")

    elif args.command == "check-config":
        from fixes_finder.config import Settings, get_api_key

        settings = Settings()
        get_api_key(settings, settings.llm_provider)
        print(f"OK: API key for '{settings.llm_provider}' is set.")


if __name__ == "__main__":
    main()
