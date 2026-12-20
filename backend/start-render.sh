#!/usr/bin/env bash
set -euo pipefail

OPA_ADDR="127.0.0.1:8181"
OPA_HEALTH_URL="http://127.0.0.1:8181/health"
POLICY_DIR="/app/policies"

opa run --server --addr="${OPA_ADDR}" --log-level=error "${POLICY_DIR}" &
OPA_PID=$!

UVICORN_PID=""

cleanup() {
  local exit_code=$?
  if [[ -n "${UVICORN_PID}" ]] && kill -0 "${UVICORN_PID}" 2>/dev/null; then
    kill -TERM "${UVICORN_PID}" 2>/dev/null || true
    wait "${UVICORN_PID}" 2>/dev/null || true
  fi
  if kill -0 "${OPA_PID}" 2>/dev/null; then
    kill -TERM "${OPA_PID}" 2>/dev/null || true
    wait "${OPA_PID}" 2>/dev/null || true
  fi
  exit "${exit_code}"
}

trap cleanup TERM INT EXIT

# Wait for OPA loopback health before starting FastAPI
ready=0
for _ in $(seq 1 50); do
  if ! kill -0 "${OPA_PID}" 2>/dev/null; then
    echo "ERROR: OPA exited before becoming healthy." >&2
    exit 1
  fi
  if python -c "import urllib.request, sys; sys.exit(0 if urllib.request.urlopen('${OPA_HEALTH_URL}', timeout=1).status == 200 else 1)" 2>/dev/null; then
    ready=1
    break
  fi
  sleep 0.2
done

if [[ "${ready}" -ne 1 ]]; then
  echo "ERROR: OPA did not become healthy on ${OPA_ADDR} within timeout." >&2
  exit 1
fi

uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" &
UVICORN_PID=$!

# Fail fast if either OPA or FastAPI exits so the container never runs without policy enforcement
wait -n "${OPA_PID}" "${UVICORN_PID}"
STATUS=$?
echo "ERROR: Critical process exited (status=${STATUS}); shutting down container." >&2
exit "${STATUS}"
