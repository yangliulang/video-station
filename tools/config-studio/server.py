#!/usr/bin/env python3
"""
Config Studio — 阶段 A：本地 Web 控制台，读写 scene 下 JSON5、触发渲染、预览成片。

在 video-work 根目录执行：
  pip install -r tools/config-studio/requirements.txt
  python3 tools/config-studio/server.py
浏览器打开 http://127.0.0.1:8765
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any, Callable

import json5
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
VIDEO_WORK = HERE.parent.parent
PRESETS_DIR = HERE / "presets"
MAX_DIFF_LINES = 4500
DEV_RELOAD_EXTS = {".py", ".js", ".css", ".html", ".svg"}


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


def safe_workspace_relpath(rel: str) -> Path:
    """相对 video-work 的路径；禁止 .. 与绝对路径；返回已 resolve 的 Path（须落在项目根内）。"""
    rel = rel.strip().replace("\\", "/")
    if rel.startswith("/") or ".." in rel.split("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    root = VIDEO_WORK.resolve()
    p = (root / rel).resolve()
    if not _within_dir(p, root):
        raise HTTPException(status_code=400, detail="路径须位于项目根内")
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


def _ensure_presets_dir() -> None:
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)


def safe_preset_stem(name: str) -> str:
    name = name.strip()
    if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$", name):
        raise HTTPException(
            status_code=400,
            detail="预设名须为字母数字开头，可含 -/_，长度 1–64",
        )
    return name


def validate_config_dict(c: Any) -> dict[str, Any]:
    """返回 { ok, errors[], warnings[] }，供保存前自检。"""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(c, dict):
        errors.append("根须为 JSON 对象")
        return {"ok": False, "errors": errors, "warnings": warnings}
    scenes = c.get("scenes")
    if not isinstance(scenes, list) or len(scenes) == 0:
        errors.append("scenes 须为非空数组")
    else:
        for i, sc in enumerate(scenes):
            if not isinstance(sc, dict):
                errors.append(f"scenes[{i}] 须为对象")
                continue
            br = sc.get("bridge_after")
            if br is not None and not isinstance(br, (dict, list)):
                errors.append(f"scenes[{i}].bridge_after 须为对象或数组")
    on = c.get("output_name")
    if on is None or not str(on).strip():
        warnings.append("output_name 为空，成片与播放器路径可能未设置")
    for key in (
        "hotwords_defaults",
        "hooks_defaults",
        "scene_title_defaults",
        "default_assets",
    ):
        v = c.get(key)
        if v is None:
            continue
        if not isinstance(v, dict):
            errors.append(f"{key} 须为 JSON 对象")
    return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings}


def dumps_scene_file(obj: dict[str, Any]) -> str:
    """写入 scene 下模版：用标准 JSON 序列化，保证所有对象键均为双引号字符串。

    不使用 json5.dumps(quote_keys=…)：部分环境下仍可能对合法标识符键省略引号；
    stdlib json.dumps 与 JSON 规范一致，嵌套对象键也会全部加引号。
    """
    return json.dumps(
        obj,
        indent=2,
        ensure_ascii=False,
        allow_nan=False,
    )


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
_job_procs: dict[str, subprocess.Popen] = {}


def _iter_dev_reload_watch_files() -> list[Path]:
    files: list[Path] = []
    server_file = HERE / "server.py"
    if server_file.is_file():
        files.append(server_file)
    if static_dir.is_dir():
        for p in sorted(static_dir.rglob("*")):
            if not p.is_file():
                continue
            if p.suffix.lower() not in DEV_RELOAD_EXTS:
                continue
            files.append(p)
    return files


def _compute_dev_reload_token() -> str:
    """返回基于 server.py 与 static 目录文件元数据的稳定摘要，用于前端热刷新。"""
    h = hashlib.sha1()
    for p in _iter_dev_reload_watch_files():
        try:
            st = p.stat()
        except OSError:
            continue
        rel = p.relative_to(HERE).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(str(st.st_mtime_ns).encode("utf-8"))
        h.update(str(st.st_size).encode("utf-8"))
    return h.hexdigest()


class SaveBody(BaseModel):
    path: str = Field(..., description="相对 video-work，如 scene/石油.json5")
    config: dict[str, Any]


class RenderBody(BaseModel):
    template: str = Field(..., description="scene 下模版路径")
    mode: str = Field("full", description="full | pipeline07")
    extra_args: list[str] = Field(default_factory=list)
    studio_debug_scene_index: int | None = Field(
        default=None,
        description=(
            "仅 full 模式：渲染成功且为单镜试跑时，将 output/output_name 成片复制到 "
            "同目录 _studio_debug/scene_NNN.mp4（NNN 为 1-based 分镜号），同镜反复渲染覆盖该文件"
        ),
    )


class DuplicateBody(BaseModel):
    source_path: str = Field(..., description="已存在的 scene 下模版")
    target_path: str = Field(..., description="新路径，如 scene/新稿.json5")
    overwrite: bool = Field(False, description="目标已存在时是否覆盖")


class ValidateBody(BaseModel):
    config: dict[str, Any]


class DiffDiskBody(BaseModel):
    path: str = Field(..., description="scene 下模版路径")
    config: dict[str, Any]


class PresetPutBody(BaseModel):
    name: str = Field(..., description="预设文件名（不含 .json）")
    config: dict[str, Any] = Field(..., description="写入预设的 JSON 对象")


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "video_work": str(VIDEO_WORK)}


@app.get("/api/dev/reload-token")
def dev_reload_token() -> JSONResponse:
    """供前端轮询；当 token 变化时刷新页面。"""
    return JSONResponse(
        content={"token": _compute_dev_reload_token()},
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@app.get("/api/workspace/browse")
def workspace_browse(
    path: str = Query("", description="相对 video-work 的目录，空串表示项目根"),
) -> dict[str, Any]:
    """列出项目根下某目录的子项，供前端选择素材根或相对路径（避免手填拼写错误）。"""
    root = VIDEO_WORK.resolve()
    p = safe_workspace_relpath(path) if path.strip() else root
    if p.is_file():
        p = p.parent
    if not p.is_dir():
        raise HTTPException(status_code=404, detail="目录不存在")
    if p == root:
        path_out = ""
        parent: str | None = None
    else:
        path_out = p.relative_to(root).as_posix()
        par = p.parent
        parent = "" if par == root else par.relative_to(root).as_posix()
    entries: list[dict[str, str]] = []
    max_n = 2500
    try:
        kids = sorted(
            p.iterdir(),
            key=lambda x: (not x.is_dir(), x.name.lower()),
        )
    except OSError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
    for child in kids[:max_n]:
        if child.name.startswith("."):
            continue
        try:
            rel_full = child.relative_to(root).as_posix()
        except ValueError:
            continue
        entries.append(
            {
                "name": child.name,
                "rel": rel_full,
                "type": "dir" if child.is_dir() else "file",
            }
        )
    return {
        "path": path_out,
        "parent": parent,
        "entries": entries,
        "truncated": len(kids) > max_n,
    }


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
    text = dumps_scene_file(body.config)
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
    text = dumps_scene_file(merged)
    p.write_text(text + "\n", encoding="utf-8")
    return {"ok": True, "path": path}


@app.post("/api/validate")
def post_validate(body: ValidateBody) -> dict[str, Any]:
    """检查配置结构（保存 / 渲染前的轻量校验）。"""
    r = validate_config_dict(body.config)
    return r


@app.post("/api/diff-disk")
def post_diff_disk(body: DiffDiskBody) -> dict[str, Any]:
    """将内存中的 config 与磁盘上已保存文件做 unified diff（规范化 JSON 后逐行对比）。"""
    p = safe_scene_config_path(body.path)
    if not p.is_file():
        raise HTTPException(status_code=404, detail="磁盘文件不存在")
    try:
        disk_obj = json5.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"磁盘文件解析失败: {e}") from e
    if not isinstance(disk_obj, dict):
        raise HTTPException(status_code=400, detail="磁盘根须为对象")
    editor_obj = body.config
    if not isinstance(editor_obj, dict):
        raise HTTPException(status_code=400, detail="内存配置根须为对象")

    text_a = json.dumps(disk_obj, ensure_ascii=False, indent=2, sort_keys=True)
    text_b = json.dumps(editor_obj, ensure_ascii=False, indent=2, sort_keys=True)
    diff_lines = list(
        difflib.unified_diff(
            text_a.splitlines(),
            text_b.splitlines(),
            fromfile="disk/" + body.path,
            tofile="editor/memory",
            lineterm="",
        )
    )
    total = len(diff_lines)
    joined = "\n".join(diff_lines) + ("\n" if diff_lines else "")
    if total > MAX_DIFF_LINES:
        head = "\n".join(diff_lines[:MAX_DIFF_LINES]) + "\n"
        diff_text = head + f"... [已截断，共 {total} 行，可在本地用 diff 工具完整对比]\n"
    else:
        diff_text = joined
    same = disk_obj == editor_obj
    return {"same": same, "diff": diff_text, "line_count": total}


@app.get("/api/presets")
def list_presets() -> dict[str, list[dict[str, Any]]]:
    _ensure_presets_dir()
    out: list[dict[str, Any]] = []
    for p in sorted(PRESETS_DIR.glob("*.json")):
        st = p.stat()
        out.append(
            {
                "name": p.stem,
                "bytes": st.st_size,
                "mtime": int(st.st_mtime),
            }
        )
    return {"presets": out}


@app.get("/api/preset/{name}")
def get_preset(name: str) -> JSONResponse:
    stem = safe_preset_stem(name)
    fp = PRESETS_DIR / f"{stem}.json"
    if not fp.is_file():
        raise HTTPException(status_code=404, detail="预设不存在")
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"预设 JSON 无效: {e}") from e
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="预设根须为对象")
    return JSONResponse(content=data)


@app.put("/api/preset")
def put_preset(body: PresetPutBody) -> dict[str, Any]:
    _ensure_presets_dir()
    stem = safe_preset_stem(body.name)
    fp = PRESETS_DIR / f"{stem}.json"
    text = json.dumps(body.config, indent=2, ensure_ascii=False) + "\n"
    fp.write_text(text, encoding="utf-8")
    return {"ok": True, "name": stem, "path": fp.relative_to(HERE).as_posix()}


@app.delete("/api/preset/{name}")
def delete_preset(name: str) -> dict[str, Any]:
    stem = safe_preset_stem(name)
    fp = PRESETS_DIR / f"{stem}.json"
    if not fp.is_file():
        raise HTTPException(status_code=404, detail="预设不存在")
    fp.unlink()
    return {"ok": True, "name": stem}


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


def _studio_debug_clip_dst(
    video_work: Path, output_name: str, scene_index: int
) -> Path | None:
    """与 output/{output_name} 同父目录下的调试成片路径；须落在 output/ 内。"""
    rel = str(output_name or "").strip().replace("\\", "/")
    if not rel or ".." in rel or rel.startswith("/"):
        return None
    out_video = (video_work / "output" / rel).resolve()
    out_root = (video_work / "output").resolve()
    if not _within_dir(out_video, out_root):
        return None
    dbg_dir = (out_video.parent / "_studio_debug").resolve()
    if not _within_dir(dbg_dir, out_root):
        return None
    dst = dbg_dir / f"scene_{scene_index + 1:03d}.mp4"
    if not _within_dir(dst, out_root):
        return None
    return dst


_SCENE_DEBUG_MP4 = re.compile(r"^scene_(\d+)\.mp4$", re.IGNORECASE)


def _studio_debug_dir(video_work: Path, output_name: str) -> Path | None:
    rel = str(output_name or "").strip().replace("\\", "/")
    if not rel or ".." in rel or rel.startswith("/"):
        return None
    parent = Path(rel).parent
    dbg = (video_work / "output" / parent / "_studio_debug").resolve()
    out_root = (video_work / "output").resolve()
    if not _within_dir(dbg, out_root):
        return None
    return dbg


def _ordered_studio_debug_clips(debug_dir: Path, n_scenes: int) -> list[Path]:
    """须存在 scene_001 … scene_{n_scenes}，与模版分镜总数一致；按编号升序拼接。"""
    if n_scenes < 1:
        raise ValueError("分镜数为 0，无法拼接")
    if not debug_dir.is_dir():
        raise FileNotFoundError(
            f"_studio_debug 目录不存在: {debug_dir.as_posix()}"
        )
    found: dict[int, Path] = {}
    for p in debug_dir.iterdir():
        if not p.is_file():
            continue
        m = _SCENE_DEBUG_MP4.match(p.name)
        if not m:
            continue
        idx = int(m.group(1))
        found[idx] = p
    missing = [i for i in range(1, n_scenes + 1) if i not in found]
    if missing:
        raise ValueError(
            "缺少调试分镜成片 scene_NNN.mp4，缺编号 "
            + ", ".join(str(i) for i in missing)
            + f"；共需 {n_scenes} 条（目录 {debug_dir.as_posix()}）"
        )
    stray = sorted(i for i in found if i < 1 or i > n_scenes)
    if stray:
        raise ValueError(
            f"_studio_debug 中存在超出当前模版分镜数的编号: {stray}（模版共 {n_scenes} 镜）"
        )
    return [found[i] for i in range(1, n_scenes + 1)]


def _prepare_studio_concat(
    video_work: Path, template_path: Path, job_id: str
) -> tuple[list[str], list[Path], Path]:
    """返回 (ffmpeg argv, 任务结束后需删除的临时文件, 子进程 cwd 须为 _studio_debug)。"""
    raw = template_path.read_text(encoding="utf-8")
    cfg = json5.loads(raw)
    if not isinstance(cfg, dict):
        raise ValueError("模版根须为对象")
    scenes = cfg.get("scenes")
    if not isinstance(scenes, list) or len(scenes) < 1:
        raise ValueError("scenes 须为非空数组")
    n_scenes = len(scenes)
    on = cfg.get("output_name")
    if on is None or not str(on).strip():
        raise ValueError("根级 output_name 为空，无法确定成片路径与 _studio_debug 目录")
    out_rel = str(on).strip().replace("\\", "/")
    if ".." in out_rel or out_rel.startswith("/"):
        raise ValueError("output_name 非法")
    dst = (video_work / "output" / out_rel).resolve()
    out_root = (video_work / "output").resolve()
    if not _within_dir(dst, out_root):
        raise ValueError("output_name 路径须位于 output/ 下")
    dbg = _studio_debug_dir(video_work, out_rel)
    if dbg is None:
        raise ValueError("无法解析 _studio_debug 目录")
    clips = _ordered_studio_debug_clips(dbg, n_scenes)
    for c in clips:
        if c.parent.resolve() != dbg.resolve():
            raise ValueError("调试片段须位于同一 _studio_debug 目录")
    list_path = dbg / f"_studio_concat.{job_id}.txt"
    lines = [f"file '{c.name}'" for c in clips]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ff = shutil.which("ffmpeg")
    if not ff:
        list_path.unlink(missing_ok=True)
        raise RuntimeError("未找到 ffmpeg，请安装并加入 PATH")
    dst.parent.mkdir(parents=True, exist_ok=True)
    # 必须显式 -map：MP4 常带「封面」第二路 Video（mjpeg）。若只用 -c copy，ffmpeg 可能把
    # 封面流当作输出视频、丢掉主 H.264，结果只剩「有声的奇怪 MP4」。0:v:0 / 0:a:0 取首路视频与首路音频。
    cmd = [
        ff,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-c",
        "copy",
        str(dst),
    ]
    return cmd, [list_path], dbg


def _capture_studio_debug_clip(
    video_work: Path,
    template_rel: str,
    scene_index: int,
    append: Callable[[str], None],
) -> None:
    """渲染成功后：将主成片复制为按分镜索引命名的调试文件（同镜覆盖）。"""
    cfg_path = video_work / template_rel.replace("\\", "/")
    try:
        cfg_path = cfg_path.resolve()
    except OSError:
        append(f"[config-studio] studio_debug: 无法解析模版路径 {template_rel!r}")
        return
    if not cfg_path.is_file():
        append(f"[config-studio] studio_debug: 模版不存在，跳过落盘: {template_rel}")
        return
    try:
        raw = cfg_path.read_text(encoding="utf-8")
        cfg = json5.loads(raw)
    except Exception as e:
        append(f"[config-studio] studio_debug: 读模版失败，跳过: {e}")
        return
    if not isinstance(cfg, dict):
        append("[config-studio] studio_debug: 模版根须为对象，跳过")
        return
    on = cfg.get("output_name")
    if on is None or not str(on).strip():
        append("[config-studio] studio_debug: output_name 为空，跳过调试成片落盘")
        return
    src = (video_work / "output" / str(on).strip().replace("\\", "/")).resolve()
    out_root = (video_work / "output").resolve()
    if not _within_dir(src, out_root):
        append("[config-studio] studio_debug: output_name 路径非法，跳过")
        return
    if not src.is_file():
        append(
            f"[config-studio] studio_debug: 主成片不存在（可能渲染未写出），跳过: "
            f"{src.relative_to(video_work)}"
        )
        return
    dst = _studio_debug_clip_dst(video_work, str(on).strip(), scene_index)
    if dst is None:
        append("[config-studio] studio_debug: 无法计算调试成片路径，跳过")
        return
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        append(
            f"[config-studio] studio_debug: 已保存调试分镜成片 "
            f"{dst.relative_to(video_work).as_posix()}"
        )
    except OSError as e:
        append(f"[config-studio] studio_debug: 复制失败: {e}")


def _run_bg_cmd_job(
    job_id: str,
    cmd: list[str],
    proc_cwd: Path,
    *,
    studio_debug: dict[str, Any] | None = None,
    cleanup_paths: list[Path] | None = None,
) -> None:
    log: list[str] = []
    with _jobs_lock:
        _jobs[job_id] = {
            "status": "running",
            "log": log,
            "exit_code": None,
            "cmd": cmd,
            "studio_debug": studio_debug,
        }

    def append(line: str) -> None:
        with _jobs_lock:
            log.append(line)
            if len(log) > 8000:
                del log[:4000]

    proc: subprocess.Popen | None = None
    code: int | None = None
    try:
        env = os.environ.copy()
        nvm = Path.home() / ".nvm/versions/node/v22.22.1/bin"
        if nvm.is_dir():
            env["PATH"] = f"{nvm}:{env.get('PATH', '')}"

        proc = subprocess.Popen(
            cmd,
            cwd=str(proc_cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )
        with _jobs_lock:
            _job_procs[job_id] = proc
        assert proc.stdout is not None
        for line in proc.stdout:
            append(line.rstrip("\n"))
        code = proc.wait()
    except Exception as e:
        append(f"[config-studio] 异常: {e}")
        code = -1
    finally:
        studio_capture: tuple[str, int] | None = None
        with _jobs_lock:
            _job_procs.pop(job_id, None)
            if job_id in _jobs:
                j = _jobs[job_id]
                if j.get("status") != "cancelled":
                    j["exit_code"] = code if code is not None else -1
                    j["status"] = "done" if code == 0 else "error"
                    sd = j.get("studio_debug")
                    if (
                        code == 0
                        and isinstance(sd, dict)
                        and sd.get("template")
                        and sd.get("scene_index") is not None
                    ):
                        try:
                            si = int(sd["scene_index"])
                        except (TypeError, ValueError):
                            si = -1
                        if si >= 0:
                            studio_capture = (str(sd["template"]), si)
        if studio_capture is not None:
            tpl, si = studio_capture
            extra_lines: list[str] = []

            def append_unlocked(line: str) -> None:
                extra_lines.append(line)

            _capture_studio_debug_clip(VIDEO_WORK, tpl, si, append_unlocked)
            if extra_lines:
                with _jobs_lock:
                    if job_id in _jobs:
                        log_ref = _jobs[job_id]["log"]
                        for ln in extra_lines:
                            log_ref.append(ln)
                            if len(log_ref) > 8000:
                                del log_ref[:4000]
        for cp in cleanup_paths or ():
            try:
                cp.unlink(missing_ok=True)
            except OSError:
                pass


class StudioConcatBody(BaseModel):
    template: str = Field(
        ...,
        description="scene 下模版路径，用于读取 output_name、分镜数及 _studio_debug 校验",
    )


@app.post("/api/studio-concat")
def start_studio_concat(body: StudioConcatBody) -> dict[str, str]:
    """将 output 下 `_studio_debug/scene_NNN.mp4` 按顺序无损拼接为根级 output_name 成片。"""
    p = safe_scene_config_path(body.template)
    job_id = str(uuid.uuid4())
    try:
        cmd, cleanup, proc_cwd = _prepare_studio_concat(VIDEO_WORK, p, job_id)
    except (ValueError, FileNotFoundError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    t = threading.Thread(
        target=_run_bg_cmd_job,
        args=(job_id, cmd, proc_cwd),
        kwargs={"studio_debug": None, "cleanup_paths": cleanup},
        daemon=True,
    )
    t.start()
    return {"job_id": job_id}


@app.post("/api/render")
def start_render(body: RenderBody) -> dict[str, str]:
    safe_scene_config_path(body.template)
    mode = body.mode.strip().lower()
    if mode not in ("full", "pipeline07"):
        raise HTTPException(status_code=400, detail="mode 须为 full 或 pipeline07")
    if body.studio_debug_scene_index is not None:
        if mode != "full":
            raise HTTPException(
                status_code=400,
                detail="studio_debug_scene_index 仅支持 mode=full",
            )
        if body.studio_debug_scene_index < 0:
            raise HTTPException(
                status_code=400,
                detail="studio_debug_scene_index 须 >= 0",
            )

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
    studio_debug: dict[str, Any] | None = None
    if mode == "full" and body.studio_debug_scene_index is not None:
        studio_debug = {
            "template": body.template.strip().replace("\\", "/"),
            "scene_index": int(body.studio_debug_scene_index),
        }
    t = threading.Thread(
        target=_run_bg_cmd_job,
        args=(job_id, cmd, VIDEO_WORK),
        kwargs={"studio_debug": studio_debug, "cleanup_paths": None},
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
    out = dict(j)
    out.pop("cmd", None)
    out.pop("studio_debug", None)
    return out


def _cancel_render_job_impl(job_id: str) -> dict[str, Any]:
    """向子进程发送 SIGTERM；任务记为 cancelled，供前端停止轮询。"""
    with _jobs_lock:
        j = _jobs.get(job_id)
        proc = _job_procs.get(job_id)
        if not j:
            raise HTTPException(status_code=404, detail="任务不存在")
        if j.get("status") != "running":
            return {"ok": True, "already_finished": True}
        log = j["log"]
        log.append("[config-studio] 用户已终止渲染（向子进程发送 SIGTERM）")
        j["status"] = "cancelled"
        j["exit_code"] = -1
    if proc:
        try:
            proc.terminate()
        except OSError:
            pass
    return {"ok": True}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_render_job(job_id: str) -> dict[str, Any]:
    return _cancel_render_job_impl(job_id)


@app.post("/api/jobs/{job_id}")
def cancel_render_job_post_alias(job_id: str) -> dict[str, Any]:
    """与 POST …/cancel 相同。部分客户端误对 /api/jobs/{id} 发 POST 时否则会 405。"""
    return _cancel_render_job_impl(job_id)


@app.get("/api/preview")
def preview_video(path: str = Query(..., description="相对 output/，如 2026-04-17/石油/video.mp4")):
    p = safe_output_video_path(path)
    return FileResponse(
        p,
        media_type="video/mp4",
        filename=p.name,
        headers={
            # 预览成片可能被同路径反复覆盖；强制禁用缓存，避免播放器拿到旧内容。
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


static_dir = HERE / "static"


class NoCacheStaticFiles(StaticFiles):
    """Config Studio 静态资源禁用缓存，避免开发态拿到旧 JS/CSS/HTML。"""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        resp = await super().get_response(path, scope)
        if getattr(resp, "status_code", 0) == 200:
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        return resp


@app.get("/favicon.ico")
def favicon_ico() -> RedirectResponse:
    """浏览器默认请求 /favicon.ico；重定向到与页头一致的 SVG，避免 404。"""
    return RedirectResponse(url="/favicon.svg", status_code=307)


if static_dir.is_dir():
    app.mount("/", NoCacheStaticFiles(directory=str(static_dir), html=True), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, reload=False)


if __name__ == "__main__":
    main()
