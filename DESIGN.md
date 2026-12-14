# Design notes

## Problem, in plain words

A small directory-business platform gets repetitive support questions and changing project requests. The capstone turns support material into cited answers, gives an inbox workflow a place to grow, and converts client calls into an estimate-backed proposal that a person must approve.

## What we chose

- **Knowledge Brain:** a small local JSON corpus, polite bounded sitemap crawling, resumable progress, keyword-ranked chunks, image notes, and Claude-grounded answers with citations. Expert answers are saved so later questions can reuse them.
- **Scope Agent:** three focused agent steps—clarify requirements and check built-in features, estimate work, then write a draft proposal. Existing estimates stay stable when unrelated scope changes. A scope update identifies changes and change-order hours.
- **Human review:** uncertain support answers become open tasks. A SOW cannot be finalized until a person approves that exact draft; a new version resets approval.
- **Local first:** FastAPI and Express services use small dependency sets, local JSON state, and fallback behavior when credentials or upstream services are missing.

## What we dropped for the starter

- No vector database, embeddings, hosted queue, or separate database server; the starter is easier to run locally and has a smaller setup burden.
- No automatic email sending, CRM mutation, payment processing, or production directory changes.
- No claim that sample fallback content is official vendor guidance.
- Task 2 is intentionally still an Express health-check scaffold. Email classification, draft replies, and an inbox API remain future work.
- No automatic approval: an AI-generated proposal stays a draft until a human approves it.

## Architecture

```text
                  ┌─────────────────────────────┐
                  │ Browser                      │
                  │ Task 1 Q&A  ·  Task 3 SOW UI │
                  └──────────────┬──────────────┘
                                 │ HTTP / JSON
       ┌─────────────────────────┼──────────────────────────┐
       ▼                         ▼                          ▼
┌───────────────┐       ┌────────────────┐         ┌────────────────┐
│ Task 1        │       │ Task 2         │         │ Task 3         │
│ Knowledge     │       │ Inbox Agent    │         │ Scope Agent    │
│ FastAPI :8001 │       │ Express :3002  │         │ FastAPI :8003  │
└──────┬────────┘       └────────────────┘         └───────┬────────┘
       │                                                   │
       ├── sitemap / sample corpus                         ├── Agent 1 ──┐
       ├── article + human-task JSON                       ├── Agent 2   │
       └── Claude for grounded answers                     └── Agent 3   │
       ▲                                                              │
       └──────────── Task 3 asks Task 1 about built-in features ◄──────┘
                              │
                              ▼
                    data/current_sow.json
                    (draft → approved → final)
```

## Model routing

All model calls use `ANTHROPIC_MODEL` (default `claude-sonnet-4-5`) and `ANTHROPIC_API_KEY`. Task 1 retrieves candidate text first, then asks Claude to answer only from those excerpts and return confidence plus a human-review flag. Task 3 routes a transcript to the clarifier, requirements to the estimator, and the estimated scope to the proposal writer. Agent 1 also asks Task 1 about each requirement; it does not trust an undocumented feature as confirmed. Without a key, Task 3 uses clearly labeled local estimate/parse fallbacks and Task 1 creates a review item rather than inventing an answer.

## Failure modes and next steps

- **Sitemap blocked or offline:** retain stored articles, record sync error, and use the explicitly labeled sample corpus. Review failed URLs and retry the next sync.
- **Knowledge Brain unavailable to Task 3:** record feature availability as unverified and ask a consultant to confirm it before custom estimates are committed.
- **Claude timeout, invalid JSON, or low confidence:** use deterministic local fallback where available; keep the answer/SOW in draft and request human review.
- **Unknown provider, CRM fields, or permissions:** expose them as clarification questions and assumptions; get client access and test credentials before implementation.
- **Local JSON is not multi-user storage:** move to a transactional database and add locking/authentication before concurrent or production use.
- **Search is keyword-based:** evaluate curated question/article pairs, then consider embeddings only if measured retrieval quality needs them.
- **Task 2 is not an implemented agent yet:** add typed classify/reply endpoints, human review, and its own accuracy set before measuring inbox automation quality.
