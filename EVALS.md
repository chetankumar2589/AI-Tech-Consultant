# Evaluation report

Run `python evals/run_evals.py` with the three local services running. The script prints a copy-ready suite summary and per-case table. To use non-default local ports, set `EVAL_TASK1_URL`, `EVAL_TASK2_URL`, and `EVAL_TASK3_URL`.

## Measures

- **Accuracy:** percentage of expected-behavior checks that pass. This is a small, curated smoke set, not a statistically meaningful model benchmark.
- **Schema compliance:** percentage of checks whose JSON/HTML/API shape matches the expected contract.
- **Latency:** client-observed wall time for each check in milliseconds, including network and any model call on that request.
- **Estimated tokens and cost:** rough estimate from visible request/response sizes plus a fixed prompt allowance per model call. It is not provider-reported usage. Defaults assume Claude Sonnet 4.5 at $3 per million input tokens and $15 per million output tokens; change `EVAL_INPUT_USD_PER_MILLION` / `EVAL_OUTPUT_USD_PER_MILLION` if your model pricing differs.

## Latest run

Run date: 2026-12-14. All three local services were running. No Anthropic key was configured, so the Task 1/Task 3 deterministic fallback paths ran; there were no model calls and estimated token cost was $0. This is a local smoke/contract run, not a Claude quality benchmark. The raw per-case measurements are in [evals/latest_results.json](evals/latest_results.json).

| Suite | Cases | Passed | Accuracy | Schema | Mean latency (ms) | Est. input tokens | Est. output tokens | Est. cost (USD) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Task 1 · Knowledge Brain | 9 | 9 | 100.0% | 100.0% | 2081.2 | 0 | 0 | $0.000000 |
| Task 2 · Inbox Agent | 8 | 8 | 100.0% | 100.0% | 511.6 | 0 | 0 | $0.000000 |
| Task 3 · Scope Agent | 20 | 20 | 100.0% | 100.0% | 914.3 | 0 | 0 | $0.000000 |
| **Overall** | **37** | **37** | **100.0%** | **100.0%** | **1111.1** | **0** | **0** | **$0.000000** |

All 37 checks passed. Mean latency is the arithmetic mean across cases; local HTTP timing can vary by machine and shell/network setup. Cost uses the configured default Sonnet rate but is zero here because no model calls were made.

## Coverage notes

The runner contains 37 checks across the three services. Task 1 checks health, UI/OpenAPI shape, request validation, and cited retrieval for profile, billing, and search questions. Task 3 runs both sample meetings, checks feature-check and estimate schemas, verifies the change report and totals, and tests human approval gates. Task 2 currently has no classification or reply endpoint, so its checks cover health wiring, strict TypeScript/dependency configuration, and the 12-email fixture—not inbox-agent answer quality.

The scope checks create and then safely restore a temporary SOW when the saved file still matches the evaluation run. Task 1's ask calls can create temporary human-review tasks; the runner removes only task IDs returned by those calls. If the service data directory is overridden or changes concurrently, inspect the cleanup note printed after the report.
