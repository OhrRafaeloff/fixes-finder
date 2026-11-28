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
    # Later milestones add: baseline, run-agent, eval, site
    args = parser.parse_args()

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
