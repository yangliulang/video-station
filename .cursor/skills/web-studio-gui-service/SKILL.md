---
name: web-studio-gui-service
description: Starts, restarts, stops, and checks the local Web Studio GUI service (gui/web-studio/server.py on http://127.0.0.1:8765). Use when the user asks to launch, restart, shut down, or verify Web Studio, Config Studio, or the scene JSON5 web console.
---

# Web Studio GUI Service

Manage the local **Web Studio** HTTP server: `gui/web-studio/server.py` (FastAPI + uvicorn, default **http://127.0.0.1:8765**).

## When to use

- User asks to **启动 / 重启 / 关闭 / 停止** Web Studio、GUI 服务、Config Studio、场景编辑 Web 控制台。
- After editing `gui/web-studio/server.py` API routes — **restart** is required (static/JS may hot-refresh without restart; server Python changes need restart).
- Before opening the browser to edit `scene/*.json5` templates.

## Prerequisites

All commands run from the **`video-work` repository root** (or use the bundled script, which resolves the root automatically).

First-time setup (only if imports fail):

```bash
pip install -r gui/web-studio/requirements.txt
```

## Preferred: manage script

Execute (make executable once if needed: `chmod +x .cursor/skills/web-studio-gui-service/scripts/manage.sh`):

```bash
.cursor/skills/web-studio-gui-service/scripts/manage.sh status
.cursor/skills/web-studio-gui-service/scripts/manage.sh start
.cursor/skills/web-studio-gui-service/scripts/manage.sh restart
.cursor/skills/web-studio-gui-service/scripts/manage.sh stop
```

| Action | Effect |
|--------|--------|
| `status` | Reports whether something is listening on the port |
| `start` | Starts in background if port is free; logs to `gui/web-studio/.runtime/server.log` |
| `stop` | Stops listener via `gui/web-studio/stop.sh` |
| `restart` | `stop` then `start` |

Options:

- `--port 8766` or env `WEB_STUDIO_PORT=8766`
- `--reload` — uvicorn reload for `server.py` / API changes during development
- `--debug` — enables frontend hot-refresh token polling
- `--foreground` — run attached in terminal (no `nohup`)

Development example:

```bash
.cursor/skills/web-studio-gui-service/scripts/manage.sh restart --reload --debug
```

## Manual equivalents

**Start** (foreground, from repo root):

```bash
python3 gui/web-studio/server.py
```

**Stop** (default port 8765):

```bash
./gui/web-studio/stop.sh
# or: ./gui/web-studio/stop.sh 8766
```

**Restart**: run `stop.sh`, wait ~0.5s, then `start` again (or use `manage.sh restart`).

## Agent workflow

1. Run `manage.sh status` to see current state.
2. For **start** / **restart**: run the script; on failure, read `gui/web-studio/.runtime/server.log` (last ~50 lines).
3. Confirm with `manage.sh status` or `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8765/` (expect `200` or `307`).
4. Tell the user the URL: `http://127.0.0.1:<port>/` (default **8765**).

Do **not** kill unrelated processes — only use `gui/web-studio/stop.sh` or `manage.sh stop` (they target the port listener via `lsof`).

## Notes

- **Working directory**: `server.py` assumes repo root is two levels above `gui/web-studio/`; always start from `video-work` root (the manage script `cd`s there).
- **Logs**: background runs append to `gui/web-studio/.runtime/server.log`.
- **Docs**: `gui/web-studio/README.md`, `docs/CONFIG_STUDIO.md`.
