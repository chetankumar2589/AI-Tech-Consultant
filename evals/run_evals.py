#!/usr/bin/env python3
"""Run repeatable smoke and behavior evaluations against the three local services.

Uses only the Python standard library. Start the services first (bash start.sh), then run
this script from any directory. The scope workflow writes a temporary SOW and the Task 1
ask cases may create temporary review tasks; matching test artifacts are cleaned up safely.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URLS = {
    "task1": os.getenv("EVAL_TASK1_URL", "http://localhost:8001").rstrip("/"),
    "task2": os.getenv("EVAL_TASK2_URL", "http://localhost:3002").rstrip("/"),
    "task3": os.getenv("EVAL_TASK3_URL", "http://localhost:8003").rstrip("/"),
}


@dataclass
class Result:
    suite: str
    name: str
    passed: bool
    schema_ok: bool
    latency_ms: float
    estimated_input_tokens: int = 0
    estimated_output_tokens: int = 0
    model_calls: int = 0
    note: str = ""


class EvaluationRun:
    def __init__(self, urls: dict[str, str], timeout: float, key_available: bool):
        self.urls = urls
        self.timeout = timeout
        self.key_available = key_available
        self.results: list[Result] = []
        self.created_task_ids: set[str] = set()
        self.scope_snapshot: bytes | None = None
        self.scope_snapshot_taken = False
        self.eval_sow_id: str | None = None
        self.eval_sow_updated_at: str | None = None
        self.eval_sow_final_version: int | None = None

    def record(
        self,
        suite: str,
        name: str,
        check: Callable[[], tuple[bool, bool, str]],
        *,
        input_payload: Any = None,
        output_payload: Any = None,
        model_calls: int = 0,
    ) -> Result:
        started = time.perf_counter()
        try:
            passed, schema_ok, note = check()
        except Exception as error:  # Keep a complete table even when one service is down.
            passed, schema_ok, note = False, False, f"{type(error).__name__}: {error}"
        latency_ms = (time.perf_counter() - started) * 1000
        input_tokens, output_tokens = estimate_tokens(input_payload, output_payload, model_calls)
        result = Result(
            suite=suite,
            name=name,
            passed=bool(passed),
            schema_ok=bool(schema_ok),
            latency_ms=latency_ms,
            estimated_input_tokens=input_tokens,
            estimated_output_tokens=output_tokens,
            model_calls=model_calls,
            note=note,
        )
        self.results.append(result)
        return result

    def request(self, suite: str, method: str, path: str, payload: Any = None) -> tuple[int, Any, str, float]:
        url = f"{self.urls[suite]}{path}"
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Accept": "application/json, text/html"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = response.read().decode("utf-8", errors="replace")
                content_type = response.headers.get("Content-Type", "")
                status = response.status
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", errors="replace")
            content_type = error.headers.get("Content-Type", "") if error.headers else ""
            status = error.code
        latency_ms = (time.perf_counter() - started) * 1000
        try:
            parsed: Any = json.loads(body) if "json" in content_type.lower() else body
        except json.JSONDecodeError:
            parsed = body
        return status, parsed, content_type, latency_ms


def estimate_tokens(input_payload: Any, output_payload: Any, model_calls: int) -> tuple[int, int]:
    """Approximate tokens from visible JSON bodies; not provider-reported usage."""
    if model_calls <= 0:
        return 0, 0
    in_chars = len(json.dumps(input_payload, ensure_ascii=False, default=str)) if input_payload is not None else 0
    out_chars = len(json.dumps(output_payload, ensure_ascii=False, default=str)) if output_payload is not None else 0
    # Include a fixed system-prompt allowance for each call. Outgoing agent calls are
    # fanned out, so the aggregate response is used once rather than multiplied.
    estimated_input = math.ceil(in_chars / 4 * model_calls + 400 * model_calls)
    estimated_output = math.ceil(out_chars / 4 + 80 * model_calls)
    return estimated_input, estimated_output


def read_dotenv_value(key: str) -> str | None:
    if key in os.environ:
        return os.environ[key]
    path = ROOT / ".env"
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() == key:
                return value.strip().strip("\"'")
    except OSError:
        return None
    return None


def resolve_data_file(env_key: str, default_name: str) -> Path:
    configured = read_dotenv_value(env_key)
    path = Path(configured).expanduser() if configured else ROOT / "data"
    if not path.is_absolute():
        path = ROOT / path
    return path / default_name


def configured_float(env_key: str, default: float) -> float:
    raw_value = read_dotenv_value(env_key)
    if not raw_value:
        return default
    try:
        return float(raw_value)
    except ValueError:
        return default


def restore_test_artifacts(run: EvaluationRun) -> list[str]:
    notes: list[str] = []
    if run.created_task_ids:
        task_file = resolve_data_file("KB_DATA_DIR", "human_tasks.json")
        try:
            tasks = json.loads(task_file.read_text(encoding="utf-8"))
            if isinstance(tasks, list):
                filtered = [task for task in tasks if task.get("task_id") not in run.created_task_ids]
                if len(filtered) != len(tasks):
                    task_file.write_text(json.dumps(filtered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                    notes.append(f"Removed {len(tasks) - len(filtered)} eval-created human task(s).")
        except (OSError, json.JSONDecodeError):
            notes.append(f"Could not clean eval-created tasks from {task_file}.")

    if run.scope_snapshot_taken and run.eval_sow_id:
        sow_file = resolve_data_file("SCOPE_DATA_DIR", "current_sow.json")
        try:
            current = json.loads(sow_file.read_text(encoding="utf-8"))
            same_eval_sow = current.get("sow_id") == run.eval_sow_id
            same_version = current.get("version") == run.eval_sow_final_version
            same_timestamp = current.get("updated_at") == run.eval_sow_updated_at
            if same_eval_sow and same_version and same_timestamp:
                if run.scope_snapshot is None:
                    sow_file.unlink(missing_ok=True)
                else:
                    sow_file.write_bytes(run.scope_snapshot)
                notes.append("Restored the pre-evaluation current SOW.")
            else:
                notes.append("Left current_sow.json untouched because it changed after the evaluation run.")
        except (OSError, json.JSONDecodeError):
            notes.append(f"Could not safely restore the SOW file at {sow_file}.")
    return notes


def nonempty_json_response(status: int, value: Any) -> bool:
    return status == 200 and isinstance(value, dict)


def run_task1(run: EvaluationRun, nonce: str) -> None:
    suite = "Task 1 · Knowledge Brain"
    state: dict[str, Any] = {}

    def health():
        status, value, _, _ = run.request("task1", "GET", "/health")
        state["health"] = value
        return status == 200 and isinstance(value, dict) and value.get("service") == "task1_knowledge_brain" and value.get("status") == "ok", isinstance(value, dict), f"HTTP {status}; {value}"
    run.record(suite, "Health endpoint and response contract", health)

    def ui():
        status, value, content_type, _ = run.request("task1", "GET", "/")
        okay = status == 200 and isinstance(value, str) and "Knowledge Brain" in value and "text/html" in content_type
        return okay, isinstance(value, str) and "<html" in value.lower(), f"HTTP {status}; {content_type}"
    run.record(suite, "Single-page UI served as HTML", ui)

    def openapi():
        status, value, _, _ = run.request("task1", "GET", "/openapi.json")
        paths = value.get("paths", {}) if isinstance(value, dict) else {}
        okay = status == 200 and all(path in paths for path in ("/ask", "/learn", "/sync"))
        return okay, isinstance(value, dict) and "openapi" in value, f"HTTP {status}; required paths present={okay}"
    run.record(suite, "Ask/learn/sync OpenAPI routes", openapi)

    invalid_question = {"question": "x"}
    def short_question():
        status, value, _, _ = run.request("task1", "POST", "/ask", invalid_question)
        okay = status == 422 and isinstance(value, dict)
        return okay, isinstance(value, dict) and "detail" in value, f"Expected 422 for short question; got HTTP {status}"
    run.record(suite, "Reject undersized question without processing", short_question, input_payload=invalid_question)

    invalid_sync = {"max_pages": 501}
    def sync_limit():
        status, value, _, _ = run.request("task1", "POST", "/sync", invalid_sync)
        okay = status == 422 and isinstance(value, dict)
        return okay, isinstance(value, dict) and "detail" in value, f"Expected 422 for max_pages > 500; got HTTP {status}"
    run.record(suite, "Validate sync page limit", sync_limit, input_payload=invalid_sync)

    cases = [
        ("profile", f"How do I update a member profile? eval {nonce} profile", "member profile"),
        ("billing", f"How can I check an invoice and request a subscription refund? eval {nonce} billing", "billing"),
        ("search", f"Why is a directory listing missing from search results? eval {nonce} search", "search"),
    ]
    for key, question, expected in cases:
        payload = {"question": question}
        result: dict[str, Any] = {}
        def ask_case(key=key, question=question, expected=expected, payload=payload, result=result):
            status, value, _, _ = run.request("task1", "POST", "/ask", payload)
            if isinstance(value, dict):
                result.update(value)
                task_id = value.get("task_id")
                if isinstance(task_id, str) and task_id:
                    run.created_task_ids.add(task_id)
            citations = value.get("citations", []) if isinstance(value, dict) else []
            citation_text = " ".join(
                f"{citation.get('title', '')} {citation.get('url', '')}"
                for citation in citations if isinstance(citation, dict)
            ).casefold()
            relevant = expected in citation_text or (key == "profile" and "member" in citation_text) or (key == "billing" and "subscription" in citation_text)
            schema = (
                isinstance(value, dict)
                and isinstance(value.get("answer"), str)
                and isinstance(value.get("confidence"), (int, float))
                and isinstance(value.get("needs_human"), bool)
                and isinstance(citations, list)
                and all(isinstance(item, dict) and isinstance(item.get("title"), str) and isinstance(item.get("url"), str) for item in citations)
            )
            passed = status == 200 and schema and relevant
            note = f"HTTP {status}; relevant citation={relevant}; needs_human={value.get('needs_human') if isinstance(value, dict) else 'n/a'}"
            return passed, schema, note
        run.record(suite, f"Ask retrieves relevant {key} evidence", ask_case, input_payload=payload, output_payload=result, model_calls=1 if run.key_available else 0)

    invalid_learn = {"question": "A valid question", "answer": "A valid answer", "source_label": "unverified"}
    def learn_label():
        status, value, _, _ = run.request("task1", "POST", "/learn", invalid_learn)
        okay = status == 422 and isinstance(value, dict)
        return okay, isinstance(value, dict) and "detail" in value, f"Expected 422 for unsupported source_label; got HTTP {status}"
    run.record(suite, "Restrict expert source labels", learn_label, input_payload=invalid_learn)


def run_task2(run: EvaluationRun) -> None:
    suite = "Task 2 · Inbox Agent"
    project = ROOT / "task2_inbox_agent"
    source = (project / "src" / "index.ts").read_text(encoding="utf-8")
    package = json.loads((project / "package.json").read_text(encoding="utf-8"))
    tsconfig = json.loads((project / "tsconfig.json").read_text(encoding="utf-8"))
    emails = json.loads((ROOT / "data" / "sample_emails.json").read_text(encoding="utf-8"))

    def health():
        status, value, _, _ = run.request("task2", "GET", "/health")
        okay = status == 200 and isinstance(value, dict) and value == {"service": "task2_inbox_agent", "status": "ok"}
        return okay, isinstance(value, dict) and set(value) == {"service", "status"}, f"HTTP {status}; {value}"
    run.record(suite, "Express health endpoint and JSON schema", health)

    def health_content_type():
        status, _, content_type, _ = run.request("task2", "GET", "/health")
        okay = status == 200 and "application/json" in content_type
        return okay, "application/json" in content_type, f"HTTP {status}; {content_type}"
    run.record(suite, "Health response content type", health_content_type)

    checks = [
        ("Strict TypeScript is enabled", lambda: tsconfig.get("compilerOptions", {}).get("strict") is True, "tsconfig strict=true"),
        ("Express, tsx, and Anthropic SDK declared", lambda: all(key in package.get(section, {}) for section, key in [("dependencies", "express"), ("devDependencies", "tsx"), ("dependencies", "@anthropic-ai/sdk")]), "package dependency declarations"),
        ("JSON middleware and health route registered", lambda: "express.json()" in source and 'app.get("/health"' in source, "starter server source"),
        ("Twelve customer email fixtures load", lambda: len(emails) == 12, f"fixture count={len(emails)}"),
        ("Email fixture covers required support categories", lambda: {"how-to", "billing", "billing-refund", "feature-request", "quote", "complaint", "follow-up"}.issubset({email.get("category") for email in emails}), ", ".join(sorted({str(email.get("category")) for email in emails}))),
        ("Every email has realistic required fields", lambda: all(all(isinstance(email.get(key), str) and email[key].strip() for key in ("id", "from", "subject", "body")) and len(email["body"]) >= 60 for email in emails), "12 fixture field/body checks"),
    ]
    for name, check, note in checks:
        run.record(suite, name, lambda check=check, note=note: (check(), True, note))


def run_task3(run: EvaluationRun) -> None:
    suite = "Task 3 · Scope Agent"
    state: dict[str, Any] = {}
    scope_file = resolve_data_file("SCOPE_DATA_DIR", "current_sow.json")
    try:
        run.scope_snapshot = scope_file.read_bytes()
    except FileNotFoundError:
        run.scope_snapshot = None
    except OSError:
        run.scope_snapshot = None
    run.scope_snapshot_taken = True

    def health():
        status, value, _, _ = run.request("task3", "GET", "/health")
        okay = status == 200 and isinstance(value, dict) and value.get("service") == "task3_scope_agent" and value.get("status") == "ok"
        return okay, isinstance(value, dict), f"HTTP {status}; {value}"
    run.record(suite, "Scope health endpoint and response schema", health)

    def ui():
        status, value, content_type, _ = run.request("task3", "GET", "/")
        okay = status == 200 and isinstance(value, str) and "Scope of Work Workbench" in value and "text/html" in content_type
        return okay, isinstance(value, str) and "<html" in value.lower(), f"HTTP {status}; {content_type}"
    run.record(suite, "SOW workbench served as HTML", ui)

    def samples():
        status, value, _, _ = run.request("task3", "GET", "/scope/samples")
        state["samples"] = value
        okay = status == 200 and isinstance(value, dict) and {"meeting_1.txt", "meeting_2.txt"}.issubset(value)
        schema = isinstance(value, dict) and all(isinstance(item, dict) and isinstance(item.get("transcript"), str) for item in value.values())
        return okay and schema, schema, f"HTTP {status}; sample names={list(value) if isinstance(value, dict) else 'n/a'}"
    run.record(suite, "Both meeting transcript samples returned", samples)

    def sample1_content():
        value = state.get("samples", {})
        transcript = value.get("meeting_1.txt", {}).get("transcript", "") if isinstance(value, dict) else ""
        passed = all(word in transcript.casefold() for word in ("search", "member", "payment"))
        return passed, isinstance(transcript, str), "meeting 1 has search, profiles, and payments"
    run.record(suite, "Meeting 1 contains baseline requests", sample1_content)

    def sample2_content():
        value = state.get("samples", {})
        transcript = value.get("meeting_2.txt", {}).get("transcript", "") if isinstance(value, dict) else ""
        passed = all(word in transcript.casefold() for word in ("crm", "availability", "photos"))
        return passed, isinstance(transcript, str), "meeting 2 includes CRM, profile changes, and dropped availability"
    run.record(suite, "Meeting 2 contains requested deltas", sample2_content)

    initial_payload = {"transcript_file": "meeting_1.txt"}
    def initial():
        status, value, _, _ = run.request("task3", "POST", "/scope/initial", initial_payload)
        if isinstance(value, dict):
            state["initial"] = value
            run.eval_sow_id = value.get("sow_id")
        required = {"sow_id", "scope_items", "total_estimated_hours", "human_approved", "status", "proposal_summary"}
        schema = isinstance(value, dict) and required.issubset(value) and isinstance(value.get("scope_items"), list)
        passed = status == 200 and schema and value.get("status") == "draft" and value.get("human_approved") is False
        if status != 200:
            state["initial_error"] = value
        return passed, schema, f"HTTP {status}; {value.get('total_estimated_hours') if isinstance(value, dict) else value} hours"
    initial_result = run.record(suite, "Generate initial SOW from meeting 1", initial, input_payload=initial_payload, model_calls=(6 if run.key_available else 0))
    initial_value = state.get("initial", {})
    if isinstance(initial_value, dict) and isinstance(initial_value.get("sow_id"), str):
        run.eval_sow_id = initial_value["sow_id"]
        for item in initial_value.get("scope_items", []):
            check = item.get("feature_check", {}) if isinstance(item, dict) else {}
            task_id = check.get("task_id") if isinstance(check, dict) else None
            if isinstance(task_id, str) and task_id:
                run.created_task_ids.add(task_id)

    def initial_items():
        items = initial_value.get("scope_items", []) if isinstance(initial_value, dict) else []
        ids = {item.get("item_id") for item in items if isinstance(item, dict)}
        passed = {"search_improvements", "member_profiles", "subscription_payments"}.issubset(ids)
        schema = all(isinstance(item, dict) and isinstance(item.get("tasks"), list) and isinstance(item.get("estimated_hours"), (int, float)) for item in items)
        return passed and schema, schema, f"item ids={sorted(str(item) for item in ids)}"
    run.record(suite, "Initial SOW covers the three requested work areas", initial_items)

    def feature_checks():
        items = initial_value.get("scope_items", []) if isinstance(initial_value, dict) else []
        checks = [item.get("feature_check") for item in items if isinstance(item, dict)]
        schema = bool(checks) and all(
            isinstance(check, dict)
            and check.get("status") in {"documented", "unknown", "unavailable"}
            and isinstance(check.get("confidence"), (int, float))
            and isinstance(check.get("citations"), list)
            for check in checks
        )
        return schema, schema, f"feature checks={len(checks)}; Task 1 status contract validated"
    run.record(suite, "Agent 1 feature checks carry status, confidence, and citations", feature_checks)

    def estimator_tasks():
        items = initial_value.get("scope_items", []) if isinstance(initial_value, dict) else []
        tasks = [task for item in items if isinstance(item, dict) for task in item.get("tasks", []) if isinstance(task, dict)]
        schema = bool(tasks) and all(
            isinstance(task.get("title"), str)
            and isinstance(task.get("hours"), (int, float))
            and task.get("hours", -1) >= 0
            and isinstance(task.get("assumptions"), list)
            and isinstance(task.get("risks"), list)
            for task in tasks
        )
        return schema, schema, f"validated tasks={len(tasks)} with hours, assumptions, and risks"
    run.record(suite, "Agent 2 task breakdown includes hours, assumptions, and risks", estimator_tasks)

    def initial_total():
        items = initial_value.get("scope_items", []) if isinstance(initial_value, dict) else []
        total = initial_value.get("total_estimated_hours") if isinstance(initial_value, dict) else None
        computed = sum(float(item.get("estimated_hours", 0)) for item in items if isinstance(item, dict))
        okay = isinstance(total, (int, float)) and abs(float(total) - computed) < 0.01 and total > 0
        return okay, isinstance(total, (int, float)), f"reported={total}; summed={computed:g}"
    run.record(suite, "Initial hours reconcile to task estimates", initial_total)

    initial_approved = initial_value.get("human_approved") if isinstance(initial_value, dict) else None
    run.record(suite, "Initial SOW cannot self-approve", lambda: (initial_approved is False, isinstance(initial_approved, bool), f"human_approved={initial_approved}"))

    update_payload: dict[str, Any] = {"existing_scope": initial_value, "transcript_file": "meeting_2.txt"}
    def update():
        if not isinstance(initial_value, dict) or not initial_value.get("sow_id"):
            return False, False, "Skipped because initial SOW failed."
        status, value, _, _ = run.request("task3", "POST", "/scope/update", update_payload)
        if isinstance(value, dict):
            state["update"] = value
            updated = value.get("updated_sow", {})
            if isinstance(updated, dict):
                run.eval_sow_id = updated.get("sow_id")
                run.eval_sow_final_version = updated.get("version")
        keys = {"added_items", "modified_items", "removed_items", "out_of_scope_change_orders", "updated_sow"}
        schema = isinstance(value, dict) and keys.issubset(value) and isinstance(value.get("updated_sow"), dict)
        return status == 200 and schema, schema, f"HTTP {status}; response keys={sorted(value) if isinstance(value, dict) else value}"
    run.record(suite, "Apply meeting 2 and return structured change report", update, input_payload=update_payload, model_calls=(5 if run.key_available else 0))
    update_value = state.get("update", {})
    updated_sow = update_value.get("updated_sow", {}) if isinstance(update_value, dict) else {}
    for item in updated_sow.get("scope_items", []) if isinstance(updated_sow, dict) else []:
        check = item.get("feature_check", {}) if isinstance(item, dict) else {}
        task_id = check.get("task_id") if isinstance(check, dict) else None
        if isinstance(task_id, str) and task_id:
            run.created_task_ids.add(task_id)

    def change_case(name: str, check: Callable[[], bool], note: str):
        run.record(suite, name, lambda: (check(), True, note))

    added = update_value.get("added_items", []) if isinstance(update_value, dict) else []
    change_case("Meeting 2 adds CRM synchronization", lambda: any(item.get("item_id") == "custom_crm_sync" for item in added if isinstance(item, dict)), f"added ids={[item.get('item_id') for item in added if isinstance(item, dict)]}")
    modified = update_value.get("modified_items", []) if isinstance(update_value, dict) else []
    change_case("Meeting 2 modifies member profile fields", lambda: any(item.get("item_id") == "member_profiles" for item in modified if isinstance(item, dict)), f"modified ids={[item.get('item_id') for item in modified if isinstance(item, dict)]}")
    removed = update_value.get("removed_items", []) if isinstance(update_value, dict) else []
    change_case("Meeting 2 records dropped availability field", lambda: any("availability" in str(item.get("item_id", "")).casefold() for item in removed if isinstance(item, dict)), f"removed ids={[item.get('item_id') for item in removed if isinstance(item, dict)]}")
    orders = update_value.get("out_of_scope_change_orders", []) if isinstance(update_value, dict) else []
    order_ok = any(item.get("item_id") == "custom_crm_sync" and isinstance(item.get("extra_hours"), (int, float)) and item.get("extra_hours", 0) > 0 for item in orders if isinstance(item, dict))
    change_case("CRM sync has a positive extra-hours change order", lambda: order_ok, f"change orders={[(item.get('item_id'), item.get('extra_hours')) for item in orders if isinstance(item, dict)]}")

    updated_items = updated_sow.get("scope_items", []) if isinstance(updated_sow, dict) else []
    total = updated_sow.get("total_estimated_hours") if isinstance(updated_sow, dict) else None
    computed = sum(float(item.get("estimated_hours", 0)) for item in updated_items if isinstance(item, dict))
    change_case("Updated total reconciles and approval resets", lambda: isinstance(total, (int, float)) and abs(float(total) - computed) < 0.01 and updated_sow.get("human_approved") is False, f"reported={total}; summed={computed:g}; approved={updated_sow.get('human_approved') if isinstance(updated_sow, dict) else None}")

    finalize_payload = {"sow_id": run.eval_sow_id or "missing"}
    def blocked_finalize():
        status, value, _, _ = run.request("task3", "POST", "/scope/finalize", finalize_payload)
        return status == 409 and isinstance(value, dict), isinstance(value, dict) and "detail" in value, f"Expected 409 before approval; got HTTP {status}"
    run.record(suite, "Finalization is blocked before human approval", blocked_finalize, input_payload=finalize_payload)

    def approve():
        status, value, _, _ = run.request("task3", "POST", "/scope/approve", {"sow_id": run.eval_sow_id or "missing", "human_approved": True})
        schema = isinstance(value, dict) and isinstance(value.get("human_approved"), bool)
        passed = status == 200 and schema and value.get("human_approved") is True and value.get("status") == "approved"
        if isinstance(value, dict):
            run.eval_sow_updated_at = value.get("updated_at")
            run.eval_sow_final_version = value.get("version")
        return passed, schema, f"HTTP {status}; approved={value.get('human_approved') if isinstance(value, dict) else value}"
    run.record(suite, "Human can approve the current SOW", approve, input_payload={"sow_id": run.eval_sow_id, "human_approved": True})

    def finalize():
        status, value, _, _ = run.request("task3", "POST", "/scope/finalize", {"sow_id": run.eval_sow_id or "missing"})
        schema = isinstance(value, dict) and value.get("status") == "finalized" and value.get("human_approved") is True
        if isinstance(value, dict):
            run.eval_sow_updated_at = value.get("updated_at")
            run.eval_sow_final_version = value.get("version")
        return status == 200 and schema, schema, f"HTTP {status}; status={value.get('status') if isinstance(value, dict) else value}"
    run.record(suite, "Approved SOW finalizes successfully", finalize, input_payload={"sow_id": run.eval_sow_id})


def money(value: float) -> str:
    return f"${value:.6f}"


def render_report(results: list[Result], input_rate: float, output_rate: float) -> str:
    total = len(results)
    passed = sum(result.passed for result in results)
    schema_passed = sum(result.schema_ok for result in results)
    total_input_tokens = sum(result.estimated_input_tokens for result in results)
    total_output_tokens = sum(result.estimated_output_tokens for result in results)
    total_cost = total_input_tokens * input_rate / 1_000_000 + total_output_tokens * output_rate / 1_000_000

    lines = [
        "EVALUATION RESULTS",
        "Accuracy here means passed expected-behavior checks / executed checks; schema compliance is reported separately.",
        "Latency is client-observed wall time per check. Token counts and USD cost are rough payload-based estimates, not Anthropic-reported usage.",
        "",
        "| Suite | Cases | Passed | Accuracy | Schema | Mean latency (ms) | Est. input tokens | Est. output tokens | Est. cost (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    suites = list(dict.fromkeys(result.suite for result in results))
    groups = [(suite, [result for result in results if result.suite == suite]) for suite in suites]
    groups.append(("OVERALL", results))
    for suite, group in groups:
        count = len(group)
        good = sum(result.passed for result in group)
        schema_good = sum(result.schema_ok for result in group)
        mean_latency = statistics.fmean(result.latency_ms for result in group) if group else 0.0
        input_tokens = sum(result.estimated_input_tokens for result in group)
        output_tokens = sum(result.estimated_output_tokens for result in group)
        cost = input_tokens * input_rate / 1_000_000 + output_tokens * output_rate / 1_000_000
        lines.append(
            f"| {suite} | {count} | {good} | {good / count * 100:.1f}% | {schema_good / count * 100:.1f}% | {mean_latency:.1f} | {input_tokens} | {output_tokens} | {money(cost)} |"
        )
    lines.extend(["", "CASE DETAIL", "", "| Suite | Test case | Pass | Schema | Latency (ms) | Est. input tokens | Est. output tokens | Est. cost (USD) | Note |", "|---|---|:---:|:---:|---:|---:|---:|---:|---|"])
    for result in results:
        cost = result.estimated_input_tokens * input_rate / 1_000_000 + result.estimated_output_tokens * output_rate / 1_000_000
        note = result.note.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {result.suite} | {result.name} | {'yes' if result.passed else 'no'} | {'yes' if result.schema_ok else 'no'} | {result.latency_ms:.1f} | {result.estimated_input_tokens} | {result.estimated_output_tokens} | {money(cost)} | {note} |"
        )
    lines.extend(["", f"Totals: {passed}/{total} passed ({passed / total * 100:.1f}% accuracy); schema compliance {schema_passed}/{total} ({schema_passed / total * 100:.1f}%); {total_input_tokens} estimated input tokens; {total_output_tokens} estimated output tokens; {money(total_cost)} estimated cost."])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task1-url", default=read_dotenv_value("EVAL_TASK1_URL") or DEFAULT_URLS["task1"])
    parser.add_argument("--task2-url", default=read_dotenv_value("EVAL_TASK2_URL") or DEFAULT_URLS["task2"])
    parser.add_argument("--task3-url", default=read_dotenv_value("EVAL_TASK3_URL") or DEFAULT_URLS["task3"])
    parser.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout in seconds (scope endpoints may call Claude).")
    parser.add_argument("--input-usd-per-million", type=float, default=configured_float("EVAL_INPUT_USD_PER_MILLION", 3.0))
    parser.add_argument("--output-usd-per-million", type=float, default=configured_float("EVAL_OUTPUT_USD_PER_MILLION", 15.0))
    parser.add_argument("--json-out", type=Path, help="Optionally save raw case metrics as JSON.")
    args = parser.parse_args()

    api_key = read_dotenv_value("ANTHROPIC_API_KEY")
    run = EvaluationRun(
        {"task1": args.task1_url.rstrip("/"), "task2": args.task2_url.rstrip("/"), "task3": args.task3_url.rstrip("/")},
        args.timeout,
        bool(api_key and api_key.strip()),
    )
    nonce = uuid.uuid4().hex[:8]
    try:
        run_task1(run, nonce)
        run_task2(run)
        run_task3(run)
    finally:
        cleanup_notes = restore_test_artifacts(run)

    print(render_report(run.results, args.input_usd_per_million, args.output_usd_per_million))
    if cleanup_notes:
        print("\nCleanup: " + " ".join(cleanup_notes))
    if args.json_out:
        payload = {
            "results": [result.__dict__ for result in run.results],
            "input_usd_per_million": args.input_usd_per_million,
            "output_usd_per_million": args.output_usd_per_million,
        }
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"\nRaw metrics written to {args.json_out}")
    return 0 if all(result.passed for result in run.results) else 1


if __name__ == "__main__":
    sys.exit(main())
