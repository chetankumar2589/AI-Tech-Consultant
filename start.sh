#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

KNOWLEDGE_BRAIN_PORT="${KNOWLEDGE_BRAIN_PORT:-8001}"
INBOX_AGENT_PORT="${INBOX_AGENT_PORT:-3002}"
SCOPE_AGENT_PORT="${SCOPE_AGENT_PORT:-8003}"
PIDS=()
PYTHON_BIN="${PYTHON_BIN:-}"
NODE_BIN="${NODE_BIN:-}"

if [[ -z "$PYTHON_BIN" ]]; then
  if command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
  else
    PYTHON_BIN="python"
  fi
fi

if [[ -z "$NODE_BIN" ]]; then
  if command -v node >/dev/null 2>&1; then
    NODE_BIN="node"
  elif command -v node.exe >/dev/null 2>&1; then
    NODE_BIN="node.exe"
  else
    echo "Node.js is required but neither node nor node.exe is on PATH." >&2
    exit 1
  fi
fi

cleanup() {
  trap - INT TERM EXIT
  if ((${#PIDS[@]})); then
    kill "${PIDS[@]}" 2>/dev/null || true
    wait "${PIDS[@]}" 2>/dev/null || true
  fi
}
trap cleanup INT TERM EXIT

setup_python() {
  local service="$1"
  local venv="$service/.venv"
  local python_path="$venv/bin/python"
  if [[ -x "$venv/Scripts/python.exe" ]]; then
    python_path="$venv/Scripts/python.exe"
  fi
  if [[ ! -x "$python_path" ]]; then
    "$PYTHON_BIN" -m venv "$venv"
    if [[ -x "$venv/Scripts/python.exe" ]]; then
      python_path="$venv/Scripts/python.exe"
    fi
  fi
  "$python_path" -m pip install --disable-pip-version-check -e "$service"
  printf '%s\n' "$python_path"
}

echo "Preparing Python services..."
KNOWLEDGE_PYTHON="$(setup_python task1_knowledge_brain | tail -n 1)"
SCOPE_PYTHON="$(setup_python task3_scope_agent | tail -n 1)"

echo "Preparing inbox agent..."
(cd task2_inbox_agent && npm install --no-audit --no-fund)

echo "Starting services..."
"$KNOWLEDGE_PYTHON" -m uvicorn app.main:app --app-dir task1_knowledge_brain --host 0.0.0.0 --port "$KNOWLEDGE_BRAIN_PORT" &
PIDS+=("$!")
(cd task2_inbox_agent && PORT="$INBOX_AGENT_PORT" exec "$NODE_BIN" node_modules/tsx/dist/cli.mjs src/index.ts) &
PIDS+=("$!")
"$SCOPE_PYTHON" -m uvicorn app.main:app --app-dir task3_scope_agent --host 0.0.0.0 --port "$SCOPE_AGENT_PORT" &
PIDS+=("$!")

echo "Knowledge Brain: http://localhost:${KNOWLEDGE_BRAIN_PORT}"
echo "Inbox Agent:    http://localhost:${INBOX_AGENT_PORT}"
echo "Scope Agent:    http://localhost:${SCOPE_AGENT_PORT}"
if wait -n "${PIDS[@]}"; then
  status=0
else
  status=$?
fi
echo "A service exited (status ${status}); stopping the remaining services." >&2
exit "$status"