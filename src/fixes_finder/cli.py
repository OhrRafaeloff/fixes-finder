"""Command-line entry point: `uv run fixes-finder <command>`."""

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(prog="fixes-finder")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-config", help="verify the API key for LLM_PROVIDER is set")
    # Later milestones add: build-dataset, baseline, run-agent, eval, site
    args = parser.parse_args()

    if args.command == "check-config":
        from fixes_finder.config import Settings, get_api_key

        settings = Settings()
        get_api_key(settings, settings.llm_provider)
        print(f"OK: API key for '{settings.llm_provider}' is set.")


if __name__ == "__main__":
    main()
