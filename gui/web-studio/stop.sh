#!/usr/bin/env bash
# 停止本机 Web Studio（默认监听 127.0.0.1:8765，与 server.py 一致）。
#
# 用法：
#   ./gui/web-studio/stop.sh
#   ./gui/web-studio/stop.sh 8766          # 指定端口
#   WEB_STUDIO_PORT=8766 ./gui/web-studio/stop.sh
#
# 依赖：macOS / Linux 上的 lsof（系统一般自带）。

set -euo pipefail

PORT="${1:-${WEB_STUDIO_PORT:-8765}}"

pids="$(lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)"
if [[ -z "${pids}" ]]; then
  echo "Web Studio：端口 ${PORT} 上无监听进程，无需停止。"
  exit 0
fi

echo "Web Studio：将结束监听端口 ${PORT} 的进程：${pids}"
# shellcheck disable=SC2086
kill ${pids} 2>/dev/null || true

sleep 0.4
still="$(lsof -t -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null || true)"
if [[ -n "${still}" ]]; then
  echo "Web Studio：进程未退出，发送 SIGKILL：${still}"
  # shellcheck disable=SC2086
  kill -9 ${still} 2>/dev/null || true
fi

echo "Web Studio：已停止（端口 ${PORT}）。"
