# Scope Agent

FastAPI service on port 8003 for converting meeting transcripts into an estimate-backed Statement of Work.

Run all capstone services with `bash start.sh` from the repository root, or install this package and start `uvicorn app.main:app --reload --port 8003` from this folder. The browser workbench is served at `/`.

## Pipeline and endpoints

1. Agent 1 extracts requirements and consultant questions, then checks each requirement against Task 1 at `KNOWLEDGE_BRAIN_URL/ask`. Unverified built-in capabilities are marked for human review, not assumed to be custom work.
2. Agent 2 produces task-level hours, assumptions, and risks. Local estimates are available when Claude is not configured.
3. Agent 3 produces a draft proposal summary and totals. `POST /scope/finalize` rejects a SOW until a human approves it with `POST /scope/approve`.

- `POST /scope/initial` accepts `{"transcript":"..."}` or `{"transcript_file":"meeting_1.txt"}`.
- `POST /scope/update` accepts `{"existing_scope":{...},"transcript_file":"meeting_2.txt"}` and returns added/modified/removed items, change orders with extra hours, and an updated draft SOW.
- `GET /scope/current` returns the saved SOW; `GET /scope/samples` returns the bundled meeting transcripts.
- `POST /scope/approve` accepts `{"sow_id":"...","human_approved":true}`; `POST /scope/finalize` accepts `{"sow_id":"..."}`.

The saved SOW defaults to `data/current_sow.json`. Set `ANTHROPIC_API_KEY` and `ANTHROPIC_MODEL` in the root `.env` to enable Claude-powered agent outputs. Set `KNOWLEDGE_BRAIN_URL` to override the Task 1 endpoint.