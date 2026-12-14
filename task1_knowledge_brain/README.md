# Knowledge Brain

FastAPI support knowledge service. Run all capstone services with `bash start.sh` from the repository root, or install this package and start `uvicorn app.main:app --reload --port 8001` from this folder.

## Endpoints

- `GET /` — single-page question and expert-answer interface.
- `GET /health` — service health.
- `POST /ingest` — ingest a bounded sitemap batch; accepts optional `max_pages` and `delay_seconds`.
- `POST /sync` — compare the sitemap, detect changed pages, and remove deleted articles from the local search index. Scanning resumes from the saved cursor.
- `POST /ask` — retrieves article chunks and image alt/caption notes, then asks Claude for a concise grounded answer with citations. Low-confidence questions are saved as open items in `data/human_tasks.json`.
- `POST /learn` — saves an expert answer into the searchable knowledge base and resolves its matching human task.

Example request bodies:

```json
{"question":"How do I update a member profile?"}
```

```json
{"task_id":"optional-task-id","question":"How do I update a member profile?","answer":"Verified steps go here.","source_label":"expert_override"}
```

`KB_SITEMAP_URL`, `KB_MAX_PAGES` (default 20), `KB_REQUEST_DELAY_SECONDS`, `ANTHROPIC_API_KEY`, and `ANTHROPIC_MODEL` (default `claude-sonnet-4-5`) are configurable in the root `.env`. The service persists crawled articles and resume state in the shared `data/` directory. When the sitemap cannot be reached, explicitly labeled local demo guidance remains available; it is not official vendor documentation.