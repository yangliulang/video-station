#!/usr/bin/env bash
# Web Studio (gui/web-studio/server.py) — start | stop | restart | status
# Run from anywhere; resolves video-work root via git or relative path.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(git -C "${SCRIPT_DIR}" rev-parse --show-toplevel 2>/dev/null || true)"
if [[ -z "${ROOT}" ]]; then
  ROOT="$(cd "${SCRIPT_DIR}/../../../.." && pwd)"
fi

SERVER_PY="${ROOT}/gui/web-studio/server.py"
STOP_SH="${ROOT}/gui/web-studio/stop.sh"
RUNTIME_DIR="${ROOT}/gui/web-studio/.runtime"
LOG_FILE="${RUNTIME_DIR}/server.log"

PORT="${WEB_STUDIO_PORT:-8765}"
HOST="127.0.0.1"
EXTRA_SERVER_ARGS=()
ACTION=""

usage() {
  cat <<'EOF'
Usage: manage.sh <start|stop|restart|status> [options]

Actions:
  start    Start server in background if port is free
  stop     Stop process listening on the port (calls gui/web-studio/stop.sh)
  restart  stop then start
  status   Print whether the port is listening

Options:
  --port PORT       Listen port (default: 8765 or WEB_STUDIO_PORT)
  --host HOST       Bind host (default: 127.0.0.1)
  --reload          Pass --reload to server.py (API hot reload)
  --debug           Pass --debug (frontend hot-refresh token polling)
  --foreground      Run in foreground (do not detach; for debugging)

Environment:
  WEB_STUDIO_PORT   Default port when --port is omitted
EOF
}

listening_pids() {
  lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true
}

cmd_status() {
  local pids
  pids="$(listening_pids)"
  if [[ -n "${pids}" ]]; then
    echo "Web Studio: running on http://${HOST}:${PORT} (pid: ${pids})"
    return 0
  fi
  echo "Web Studio: not running (port ${PORT} is free)"
  return 1
}

cmd_stop() {
  WEB_STUDIO_PORT="${PORT}" bash "${STOP_SH}" "${PORT}"
}

cmd_start() {
  local pids
  pids="$(listening_pids)"
  if [[ -n "${pids}" ]]; then
    echo "Web Studio: already running on port ${PORT} (pid: ${pids}). Use 'restart' to reload."
    return 0
  fi

  if [[ ! -f "${SERVER_PY}" ]]; then
    echo "error: missing ${SERVER_PY}" >&2
    exit 1
  fi

  mkdir -p "${RUNTIME_DIR}"

  if [[ "${FOREGROUND}" == "1" ]]; then
    echo "Web Studio: starting in foreground http://${HOST}:${PORT}"
    cd "${ROOT}"
    if ((${#EXTRA_SERVER_ARGS[@]})); then
      exec python3 "${SERVER_PY}" --host "${HOST}" --port "${PORT}" "${EXTRA_SERVER_ARGS[@]}"
    else
      exec python3 "${SERVER_PY}" --host "${HOST}" --port "${PORT}"
    fi
  fi

  echo "Web Studio: starting http://${HOST}:${PORT} (log: ${LOG_FILE})"
  cd "${ROOT}"
  if ((${#EXTRA_SERVER_ARGS[@]})); then
    nohup python3 "${SERVER_PY}" --host "${HOST}" --port "${PORT}" "${EXTRA_SERVER_ARGS[@]}" \
      >>"${LOG_FILE}" 2>&1 &
  else
    nohup python3 "${SERVER_PY}" --host "${HOST}" --port "${PORT}" \
      >>"${LOG_FILE}" 2>&1 &
  fi
  disown 2>/dev/null || true

  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.3
    pids="$(listening_pids)"
    if [[ -n "${pids}" ]]; then
      echo "Web Studio: started (pid: ${pids})"
      return 0
    fi
  done

  echo "Web Studio: start issued but port ${PORT} not listening yet. Check ${LOG_FILE}" >&2
  return 1
}

cmd_restart() {
  cmd_stop || true
  sleep 0.5
  cmd_start
}

FOREGROUND=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    start|stop|restart|status)
      ACTION="$1"
      shift
      ;;
    --port)
      PORT="$2"
      shift 2
      ;;
    --host)
      HOST="$2"
      shift 2
      ;;
    --reload)
      EXTRA_SERVER_ARGS+=(--reload)
      shift
      ;;
    --debug)
      EXTRA_SERVER_ARGS+=(--debug)
      shift
      ;;
    --foreground)
      FOREGROUND=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "error: unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
done

if [[ -z "${ACTION}" ]]; then
  usage >&2
  exit 1
fi

case "${ACTION}" in
  start) cmd_start ;;
  stop) cmd_stop ;;
  restart) cmd_restart ;;
  status) cmd_status ;;
esac
