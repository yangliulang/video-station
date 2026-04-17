#!/usr/bin/env python3
"""
Config Studio — 阶段 A：本地 Web 控制台，读写 scene 下 JSON5、触发渲染、预览成片。

在 video-work 根目录执行：
  pip install -r tools/config-studio/requirements.txt
  python3 tools/config-studio/server.py
浏览器打开 http://127.0.0.1:8765
"""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

import json5
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
VIDEO_WORK = HERE.parent.parent


def _within_dir(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def safe_scene_config_path(rel: str) -> Path:
    rel = rel.strip().replace("\\", "/")
    if ".." in rel or rel.startswith("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    p = (VIDEO_WORK / rel).resolve()
    scene_root = (VIDEO_WORK / "scene").resolve()
    if not _within_dir(p, scene_root):
        raise HTTPException(status_code=400, detail="须位于 scene/ 下")
    if p.suffix.lower() not in (".json5", ".json"):
        raise HTTPException(status_code=400, detail="仅支持 .json / .json5")
    return p


def safe_output_video_path(rel: str) -> Path:
    rel = rel.strip().replace("\\", "/")
    if ".." in rel or rel.startswith("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    p = (VIDEO_WORK / "output" / rel).resolve()
    out_root = (VIDEO_WORK / "output").resolve()
    if not _within_dir(p, out_root):
        raise HTTPException(status_code=400, detail="须位于 output/ 下")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    if p.suffix.lower() not in (".mp4", ".webm", ".mov", ".mkv"):
        raise HTTPException(status_code=400, detail="不支持的预览类型")
    return p


def deep_merge(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = dict(base)
    for k, v in patch.items():
        if (
            k in out
            and isinstance(out[k], dict)
            and isinstance(v, dict)
            and v is not None
        ):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


app = FastAPI(title="Video Config Studio", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_jobs: dict[str, dict[str, Any]] = {}
_jobs_lock = threading.Lock()


class SaveBody(BaseModel):
    path: str = Field(..., description="相对 video-work，如 scene/石油.json5")
    config: dict[str, Any]


class RenderBody(BaseModel):
    template: str = Field(..., description="scene 下模版路径")
    mode: str = Field("full", description="full | pipeline07")
    extra_args: list[str] = Field(default_factory=list)


class DuplicateBody(BaseModel):
    source_path: str = Field(..., description="已存在的 scene 下模版")
    target_path: str = Field(..., description="新路径，如 scene/新稿.json5")
    overwrite: bool = Field(False, description="目标已存在时是否覆盖")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "video_work": str(VIDEO_WORK)}


@app.get("/api/templates")
def list_templates() -> dict[str, list[dict[str, str]]]:
    scene = VIDEO_WORK / "scene"
    if not scene.is_dir():
        return {"templates": []}
    out: list[dict[str, str]] = []
    for p in sorted(scene.glob("*.json5")):
        rel = p.relative_to(VIDEO_WORK).as_posix()
        out.append({"path": rel, "name": p.name})
    for p in sorted(scene.glob("*.json")):
        rel = p.relative_to(VIDEO_WORK).as_posix()
        out.append({"path": rel, "name": p.name})
    # 去重（理论上 json/json5 不同扩展名不会同名冲突）
    seen: set[str] = set()
    uniq: list[dict[str, str]] = []
    for item in out:
        if item["path"] not in seen:
            seen.add(item["path"])
            uniq.append(item)
    return {"templates": uniq}


@app.get("/api/config")
def get_config(path: str = Query(..., description="相对路径 scene/xxx.json5")) -> JSONResponse:
    p = safe_scene_config_path(path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    try:
        data = json5.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"解析失败: {e}") from e
    return JSONResponse(content={"path": path, "config": data})


@app.put("/api/config")
def put_config(body: SaveBody) -> dict[str, Any]:
    p = safe_scene_config_path(body.path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json5.dumps(body.config, indent=2, ensure_ascii=False)
    p.write_text(text + "\n", encoding="utf-8")
    return {"ok": True, "path": body.path, "bytes": len(text.encode("utf-8"))}


@app.post("/api/config/patch")
def patch_config(path: str, patch: dict[str, Any]) -> dict[str, Any]:
    """合并 patch 到现有文件再保存（用于表单只改部分键）。"""
    p = safe_scene_config_path(path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    try:
        current = json5.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"解析失败: {e}") from e
    if not isinstance(current, dict):
        raise HTTPException(status_code=400, detail="根须为对象")
    merged = deep_merge(current, patch)
    text = json5.dumps(merged, indent=2, ensure_ascii=False)
    p.write_text(text + "\n", encoding="utf-8")
    return {"ok": True, "path": path}


@app.post("/api/duplicate")
def duplicate_template(body: DuplicateBody) -> dict[str, Any]:
    """复制模版文件（字节级复制，可暂时保留源文件中的注释直至在 UI 中保存）。"""
    src = safe_scene_config_path(body.source_path)
    dst = safe_scene_config_path(body.target_path)
    if not src.is_file():
        raise HTTPException(status_code=404, detail="源文件不存在")
    if dst.exists() and not body.overwrite:
        raise HTTPException(
            status_code=409,
            detail="目标已存在，若需覆盖请设 overwrite=true",
        )
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    rel = dst.relative_to(VIDEO_WORK).as_posix()
    return {"ok": True, "path": rel}


def _pipeline07_intermediate_path(template_rel: str) -> str:
    stem = Path(template_rel).stem
    return f"scene/.{stem}.minimax.pipeline.json"


def _run_render_job(job_id: str, cmd: list[str], cwd: Path) -> None:
    log: list[str] = []
    with _jobs_lock:
        _jobs[job_id] = {
            "status": "running",
            "log": log,
            "exit_code": None,
            "cmd": cmd,
        }

    def append(line: str) -> None:
        with _jobs_lock:
            log.append(line)
            if len(log) > 8000:
                del log[:4000]

    try:
        env = os.environ.copy()
        nvm = Path.home() / ".nvm/versions/node/v22.22.1/bin"
        if nvm.is_dir():
            env["PATH"] = f"{nvm}:{env.get('PATH', '')}"

        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            append(line.rstrip("\n"))
        code = proc.wait()
        with _jobs_lock:
            _jobs[job_id]["exit_code"] = code
            _jobs[job_id]["status"] = "done" if code == 0 else "error"
    except Exception as e:
        append(f"[config-studio] 异常: {e}")
        with _jobs_lock:
            _jobs[job_id]["exit_code"] = -1
            _jobs[job_id]["status"] = "error"


@app.post("/api/render")
def start_render(body: RenderBody) -> dict[str, str]:
    safe_scene_config_path(body.template)
    mode = body.mode.strip().lower()
    if mode not in ("full", "pipeline07"):
        raise HTTPException(status_code=400, detail="mode 须为 full 或 pipeline07")

    py = os.environ.get("PYTHON", "python3")
    if mode == "full":
        cmd = [
            py,
            "scripts/render_from_template.py",
            body.template,
            "-y",
            *body.extra_args,
        ]
    else:
        mid = _pipeline07_intermediate_path(body.template)
        mid_path = VIDEO_WORK / mid
        if not mid_path.is_file():
            raise HTTPException(
                status_code=400,
                detail=f"缺少中间配置，请先跑全流程生成：{mid}",
            )
        cmd = [py, "scripts/render/pipeline_07_render_video.py", mid, *body.extra_args]

    job_id = str(uuid.uuid4())
    t = threading.Thread(
        target=_run_render_job,
        args=(job_id, cmd, VIDEO_WORK),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        j = _jobs.get(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="任务不存在")
    return dict(j)


@app.get("/api/preview")
def preview_video(path: str = Query(..., description="相对 output/，如 2026-04-17/石油/video.mp4")):
    p = safe_output_video_path(path)
    return FileResponse(
        p,
        media_type="video/mp4",
        filename=p.name,
    )


static_dir = HERE / "static"
if static_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
