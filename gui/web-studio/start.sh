#!/usr/bin/env bash
# 启动本机 Web Studio（默认 http://127.0.0.1:8765）。
#
# 用法（请在 macOS「终端」或 iTerm 里执行，不要依赖 Cursor Agent 后台任务）：
#   ./gui/web-studio/start.sh
#   WEB_STUDIO_PORT=8766 ./gui/web-studio/start.sh
#   ./gui/web-studio/start.sh --foreground    # 当前窗口前台运行（Ctrl+C 停止）
#
# 停止：./gui/web-studio/stop.sh

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${WEB_STUDIO_PORT:-8765}"
LOG="${WEB_STUDIO_LOG:-/tmp/web-studio-server.log}"
PIDFILE="${WEB_STUDIO_PIDFILE:-/tmp/web-studio-server.pid}"
FOREGROUND=0

for arg in "$@"; do
  case "$arg" in
    --foreground|-f) FOREGROUND=1 ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
  esac
done

pids="$(lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)"
if [[ -n "${pids}" ]]; then
  echo "Web Studio 已在运行：http://127.0.0.1:${PORT}（PID ${pids}）"
  exit 0
fi

cd "${ROOT}"

if [[ "${FOREGROUND}" -eq 1 ]]; then
  echo "Web Studio 前台启动：http://127.0.0.1:${PORT}（Ctrl+C 停止）"
  exec python3 gui/web-studio/server.py --port "${PORT}"
fi

# 双 fork 脱离当前 shell，避免 Cursor Agent 子进程退出时连带结束服务
python3 - <<'PY' "${PORT}" "${LOG}" "${PIDFILE}" "${ROOT}"
import os, subprocess, sys, time
from pathlib import Path

port = sys.argv[1]
log_path = Path(sys.argv[2])
pidfile = Path(sys.argv[3])
root = Path(sys.argv[4])
server = root / "gui/web-studio/server.py"

if os.fork():
    sys.exit(0)
os.setsid()
if os.fork():
    sys.exit(0)

log = open(log_path, "a", encoding="utf-8")
proc = subprocess.Popen(
    [sys.executable, str(server), "--port", port],
    cwd=str(root),
    stdout=log,
    stderr=log,
    stdin=subprocess.DEVNULL,
    start_new_session=True,
)
pidfile.write_text(str(proc.pid), encoding="utf-8")
PY

sleep 1
if lsof -iTCP:"${PORT}" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Web Studio 已启动：http://127.0.0.1:${PORT}（PID $(cat "${PIDFILE}")，日志 ${LOG}）"
else
  echo "Web Studio 启动失败，请查看日志：${LOG}" >&2
  tail -20 "${LOG}" >&2 || true
  exit 1
fi
