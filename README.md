# fixes-finder

[![CI](https://github.com/OhrRafaeloff/fixes-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/OhrRafaeloff/fixes-finder/actions/workflows/ci.yml)

**Can an LLM agent find the commit that introduced a Linux kernel bug, given only the fix?**

Kernel bug fixes carry a `Fixes:` tag naming the commit that introduced the bug. Stable
maintainers use it to decide which releases need the fix, but it is often missing or wrong.
fixes-finder takes real fixes from NVIDIA's **mlx5** networking driver, strips the tag, and
lets an LLM agent investigate git history with read-only tools. Its answer is scored against
the real tag and against **SZZ**, the standard git-blame baseline.

📄 **[Read the 3-page report (PDF)](docs/fixes-finder-report.pdf)**

![pipeline](docs/img/pipeline.png)

## Results

<!-- results:start -->
| Split | Cases | Agent top-1 | Agent top-3 | SZZ top-1 | SZZ top-3 | Agent only right | SZZ only right | Median tokens / time |
|---|---|---|---|---|---|---|---|---|
| dev | 25 | **68%** | 80% | 56% | 60% | 3 | 0 | 18k / 18s |
| test | 82 | **65%** | 66% | 48% | 62% | 17 | 3 | 29k / 31s |

Agent = Gemini 3.5 Flash-Lite (free tier) + blame evidence. Both methods scored on the same cases.
<!-- results:end -->

![accuracy](docs/img/accuracy.png)

**Why misses happen.** Most misses, for both methods, are cases where the real culprit is not
among the commits `git blame` names for the changed lines: the fix only *adds* code (a
missing check has no old line to blame), or a later refactor rewrote the buggy lines.

![misses](docs/img/misses.png)

## How it works

| Piece | What it does | Code |
|---|---|---|
| Dataset | Every mlx5 commit with a `Fixes:` tag since 2025. Split by **author date**: dev = Jan 2025 – May 2026, test = Aug 2026 onward, with a 2-month buffer so related fixes can't leak across. The message is masked (tag, target SHA and subject removed). | [dataset/](src/fixes_finder/dataset/) |
| SZZ baseline | `git diff -U0` → old lines the fix touched → `git blame -w` at the parent → vote. | [baseline/szz.py](src/fixes_finder/baseline/szz.py) |
| Agent | Gets the masked message, the fix diff and the blame evidence; then calls tools until it answers with up to 3 ranked SHAs. | [agent/](src/fixes_finder/agent/) |
| Tools | `git_log`, `git_show`, `git_blame`, `grep_code`, `read_file`, all pinned to the fix's **parent** commit, limited to mlx5 paths, output-capped. Errors go back to the model, never crash the run. | [agent/tools.py](src/fixes_finder/agent/tools.py) |
| LLM layer | Provider-agnostic `Chat` protocol; Gemini adapter (thought signatures preserved), client-side rate limiter (RPM + TPM), retry with backoff + jitter, on-disk cache. | [llm/](src/fixes_finder/llm/) |
| Eval | top-1 / top-3, head-to-head on identical cases, failure taxonomy, cost and latency from per-case traces. | [eval/](src/fixes_finder/eval/) |

**Design choices worth defending**
- **Blame evidence up front.** In a 5-case pilot the agent without it scored 2/5 (SZZ 4/5): it
  almost never called `git_blame` and guessed from commit titles. Seeding the first message
  with blame results, plus a warning that the last toucher is often just a refactor, fixed that.
- **Hallucinations can't score.** Every guessed SHA is resolved in the repo and must be an
  ancestor of the fix; anything else is dropped.
- **Test set touched once.** All prompt changes were made on dev.

## Run it

```bash
uv sync
cp .env.example .env            # then put your own GEMINI_API_KEY in .env
uv run fixes-finder check-config
uv run fixes-finder build-dataset             # needs a kernel clone, see config.toml
uv run fixes-finder baseline --split dev      # SZZ
uv run fixes-finder run-agent --split dev --limit 25   # resumable; re-run to continue
uv run fixes-finder report --split dev        # results/summary-dev.json
uv run --group report python scripts/make_report.py    # charts + PDF
```

The kernel clone is a blobless, sparse checkout of the mlx5 directories of `torvalds/linux`
(see `config.toml`). Everything runs on the Gemini free tier.

## Quality

- 65 tests: tiny real git repos for git logic, stub clients for the LLM layer. CI runs them with
  **network disabled** (`pytest-socket`), plus `ruff`, `mypy --strict` and a `gitleaks` scan.
- API keys live only in `.env` (gitignored); a `gitleaks` pre-commit hook blocks accidental commits.

## Limitations

- One driver, one small model, tens of cases per split: a few cases of difference is noise.
- The model may have seen older kernel history in training; the test fixes are recent, but the
  commits it must find can be years old.
- Next: stronger models on the same harness (Claude and DeepSeek adapters plug into the same
  `Chat` protocol), following code through refactors (`git log -L`), more drivers.

## How this was built

Built with an AI pair programmer (Claude Code). I wrote core pieces myself (the `Fixes:` tag
parser, the top-k metric, the agent loop), and reviewed and can explain the rest.
