# ai-tech-consultant

A local capstone monorepo for support knowledge, an inbox-agent starter, and client-scope planning.

## Setup and one-command run

Requirements: Python 3.11+, Node.js 20+ with npm, and Bash (Git Bash or WSL on Windows).

1. Copy `.env.example` to `.env`.
2. Optionally add `ANTHROPIC_API_KEY` for Claude-backed answers and proposal generation.
3. From the repository root, run `bash start.sh`.

On first run, the script creates isolated Python environments, installs the small service dependency sets, installs the inbox dependencies, and starts all services. Use Ctrl+C to stop them.

| Service | Address | Purpose |
|---|---|---|
| Knowledge Brain | `http://localhost:8001` | Sitemap knowledge, cited answers, expert learning |
| Inbox Agent | `http://localhost:3002` | TypeScript/Express starter and sample inbox data |
| Scope Agent | `http://localhost:8003` | Meeting-to-SOW pipeline and approval UI |

Open the Task 1 and Task 3 addresses in a browser for their user interfaces. API details are documented in each service's README. Meeting notes and sample emails are under `data/`.

## Architecture

Task 1 ingests support material and answers questions with citations. Task 3 checks Task 1 for existing platform capabilities, estimates requested work, and drafts a SOW that requires human approval. Task 2 currently provides an Express health-check scaffold; its email classification workflow is future work. See [DESIGN.md](DESIGN.md) for the architecture and trade-offs.

## Evaluation

Start the services, then run `python evals/run_evals.py`. The standard-library script runs 30+ behavior, schema, and wiring checks, reports latency and rough token-cost estimates, and removes its own temporary task/SOW artifacts when safe. Set `EVAL_TASK1_URL`, `EVAL_TASK2_URL`, or `EVAL_TASK3_URL` to use different local addresses. See [EVALS.md](EVALS.md) for metric assumptions and the report table.