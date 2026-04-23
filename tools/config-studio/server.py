#!/usr/bin/env python3
"""
Config Studio — 阶段 A：本地 Web 控制台，读写 scene 下 JSON5、触发渲染、预览成片。

在 video-work 根目录执行：
  pip install -r tools/config-studio/requirements.txt
  python3 tools/config-studio/server.py
浏览器打开 http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import json5
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
VIDEO_WORK = HERE.parent.parent
PRESETS_DIR = HERE / "presets"
MAX_DIFF_LINES = 4500
DEV_RELOAD_EXTS = {".py", ".js", ".css", ".html", ".svg"}
INF_INITETALK_UPLOAD_ROOT = HERE / ".runtime" / "infinitetalk_uploads"
INF_RESULT_CACHE_ROOT = HERE / ".runtime" / "infinitetalk_results"
INF_ECS_ENV_PATH = HERE / "ecs.env"
INF_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg"}
# InfiniteTalk：参考素材可为图片（I2V）或视频（V2V）；统一保存为 face.<ext> 并在 input.json 里作为 cond_video。
INF_FACE_EXTS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
    ".avi",
}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


DEBUG_MODE = _env_bool("CONFIG_STUDIO_DEBUG", False)


def _inf_root() -> Path:
    raw = os.environ.get("INFINITETALK_ROOT", "/root/InfiniteTalk").strip()
    return Path(raw).expanduser().resolve()


def _inf_python() -> str:
    raw = os.environ.get("INFINITETALK_PYTHON", "").strip()
    if raw:
        return raw
    return os.environ.get("PYTHON", "python3")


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


def _safe_suffix(name: str) -> str:
    s = Path(name or "").suffix.lower()
    if len(s) > 10:
        return ""
    return s


def _assert_inf_file_exists(path: Path, label: str) -> None:
    if not path.is_file():
        raise HTTPException(status_code=400, detail=f"缺少 {label}: {path}")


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
_inf_ecs_cfg: dict[str, Any] | None = None
_inf_ecs_lock = threading.Lock()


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


class InfiniteTalkRenderBody(BaseModel):
    upload_id: str = Field(..., description="上传会话 ID，来自 /api/infinitetalk/upload")
    sample_steps: int = Field(20, ge=4, le=80)
    max_frame_num: int = Field(300, ge=81, le=2400)
    size: str = Field("infinitetalk-480", description="infinitetalk-480 | infinitetalk-720")
    mode: str = Field("streaming", description="clip | streaming")
    motion_frame: int = Field(9, ge=1, le=25)
    num_persistent_param_in_dit: int = Field(0, ge=0, le=1000000)
    prompt: str | None = None
    sample_shift: float | None = None
    sample_text_guide_scale: float | None = None
    sample_audio_guide_scale: float | None = None
    base_seed: int | None = None
    offload_model: bool | None = None
    use_teacache: bool = False
    teacache_thresh: float | None = None
    use_apg: bool = False
    apg_momentum: float | None = None
    apg_norm_threshold: float | None = None
    color_correction_strength: float | None = None
    scene_seg: bool = False
    quant: str | None = None
    quant_dir: str | None = None
    lora_dir: str | None = None
    lora_scale: float | None = None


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
    if not DEBUG_MODE:
        return JSONResponse(
            content={"enabled": False, "token": ""},
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    return JSONResponse(
        content={"enabled": True, "token": _compute_dev_reload_token()},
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


@app.post("/api/infinitetalk/upload")
async def infinitetalk_upload(
    audio: UploadFile = File(..., description="音频文件"),
    face: UploadFile = File(..., description="参考人脸：图片或短视频"),
) -> dict[str, Any]:
    audio_ext = _safe_suffix(audio.filename or "")
    face_ext = _safe_suffix(face.filename or "")
    if audio_ext not in INF_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail="音频格式不支持")
    if face_ext not in INF_FACE_EXTS:
        raise HTTPException(status_code=400, detail="参考人脸素材格式不支持（需常见图片或视频）")
    INF_INITETALK_UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    upload_id = str(uuid.uuid4())
    d = INF_INITETALK_UPLOAD_ROOT / upload_id
    d.mkdir(parents=True, exist_ok=True)
    audio_path = d / f"audio{audio_ext}"
    face_path = d / f"face{face_ext}"
    try:
        audio_bytes = await audio.read()
        face_bytes = await face.read()
    finally:
        await audio.close()
        await face.close()
    if not audio_bytes or not face_bytes:
        raise HTTPException(status_code=400, detail="上传文件为空")
    audio_path.write_bytes(audio_bytes)
    face_path.write_bytes(face_bytes)
    audio_sha1 = hashlib.sha1(audio_bytes).hexdigest()
    face_sha1 = hashlib.sha1(face_bytes).hexdigest()
    with _inf_ecs_lock:
        ecs_cfg = dict(_inf_ecs_cfg) if _inf_ecs_cfg else None
    if not ecs_cfg and INF_ECS_ENV_PATH.is_file():
        raw_map: dict[str, str] = {}
        for raw in INF_ECS_ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            raw_map[k.strip().upper()] = v.strip()
        ecs_cfg = {
            "remote_root": (raw_map.get("REMOTE_ROOT") or "/root/InfiniteTalk").rstrip("/"),
            "connected": False,
        }
    remote_preview: dict[str, str] | None = None
    remote_uploaded = False
    remote_error: str | None = None
    if ecs_cfg:
        remote_root = str(ecs_cfg.get("remote_root") or "/root/InfiniteTalk").rstrip("/")
        remote_job_dir = f"{remote_root}/outputs/config-studio/uploads/{upload_id}"
        remote_preview = {
            "remote_job_dir": remote_job_dir,
            "remote_audio_path": f"{remote_job_dir}/audio_input.wav",
            "remote_face_path": f"{remote_job_dir}/face{face_ext}",
            "remote_input_json": f"{remote_job_dir}/input.upload.json",
            "connected": "true" if ecs_cfg.get("connected", True) else "false",
        }
        try:
            normalized_audio = d / "audio_input.wav"
            ff = subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(audio_path),
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    str(normalized_audio),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if ff.returncode != 0 or not normalized_audio.is_file():
                raise RuntimeError("音频预处理失败")
            payload = {
                "prompt": "A person is talking naturally.",
                "cond_video": f"face{face_ext}",
                "cond_audio": {"person1": "audio_input.wav"},
            }
            input_json = d / "input.upload.json"
            input_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            c = _open_inf_ecs_client(ecs_cfg)
            sftp = c.open_sftp()
            try:
                _sftp_mkdir_p(sftp, remote_job_dir)
                sftp.put(str(face_path), remote_preview["remote_face_path"])
                sftp.put(str(normalized_audio), remote_preview["remote_audio_path"])
                sftp.put(str(input_json), remote_preview["remote_input_json"])
            finally:
                try:
                    sftp.close()
                except Exception:
                    pass
                try:
                    c.close()
                except Exception:
                    pass
            remote_uploaded = True
        except Exception as e:
            remote_error = str(e)
    return {
        "upload_id": upload_id,
        "audio_name": audio.filename,
        "face_name": face.filename,
        "audio_bytes": len(audio_bytes),
        "face_bytes": len(face_bytes),
        "stored_files": [audio_path.name, face_path.name],
        "upload_dir": d.relative_to(HERE).as_posix(),
        "audio_sha1": audio_sha1,
        "face_sha1": face_sha1,
        "remote_preview": remote_preview,
        "remote_uploaded": remote_uploaded,
        "remote_error": remote_error,
    }


@app.post("/api/infinitetalk/ecs-login")
def infinitetalk_ecs_login() -> dict[str, Any]:
    cfg = _load_inf_ecs_env_cfg()
    c = None
    try:
        c = _open_inf_ecs_client(cfg)
        cmd = "cd " + shlex.quote(cfg["remote_root"]) + " && pwd && test -f generate_infinitetalk.py && echo __OK__"
        _, stdout, stderr = c.exec_command(cmd)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        if "__OK__" not in out:
            raise HTTPException(
                status_code=400,
                detail=(
                    "ECS 登录成功，但 remote_root 校验失败；请确认该目录存在且含 generate_infinitetalk.py。\n"
                    + (out + "\n" + err).strip()
                ),
            )
    finally:
        try:
            if c:
                c.close()
        except Exception:
            pass
    with _inf_ecs_lock:
        global _inf_ecs_cfg
        _inf_ecs_cfg = cfg
    return {
        "ok": True,
        "host": cfg["host"],
        "port": cfg["port"],
        "username": cfg["username"],
        "remote_root": cfg["remote_root"],
        "remote_python": cfg["remote_python"],
        "auth": "key_path" if cfg.get("key_path") else "password",
    }


@app.get("/api/infinitetalk/ecs-login")
def infinitetalk_ecs_login_state() -> dict[str, Any]:
    with _inf_ecs_lock:
        cfg = dict(_inf_ecs_cfg) if _inf_ecs_cfg else None
    if not cfg:
        return {"connected": False}
    return {
        "connected": True,
        "host": cfg["host"],
        "port": cfg["port"],
        "username": cfg["username"],
        "remote_root": cfg["remote_root"],
        "remote_python": cfg["remote_python"],
        "auth": "key_path" if cfg.get("key_path") else "password",
    }


@app.delete("/api/infinitetalk/ecs-login")
def infinitetalk_ecs_logout() -> dict[str, Any]:
    with _inf_ecs_lock:
        global _inf_ecs_cfg
        _inf_ecs_cfg = None
    return {"ok": True, "connected": False}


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
    job_meta: dict[str, Any] | None = None,
) -> None:
    log: list[str] = []
    meta = dict(job_meta or {})
    started_at = time.time()
    with _jobs_lock:
        _jobs[job_id] = {
            "status": "running",
            "log": log,
            "exit_code": None,
            "cmd": cmd,
            "studio_debug": studio_debug,
            "started_at": started_at,
            "updated_at": started_at,
            **meta,
        }

    def append(line: str) -> None:
        with _jobs_lock:
            log.append(line)
            now = time.time()
            if job_id in _jobs:
                _jobs[job_id]["updated_at"] = now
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
                finished_at = time.time()
                j["finished_at"] = finished_at
                j["updated_at"] = finished_at
                st = j.get("started_at")
                if isinstance(st, (int, float)):
                    j["duration_sec"] = max(0.0, round(finished_at - float(st), 3))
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


def _resolve_inf_upload(upload_id: str) -> Path:
    uid = upload_id.strip()
    if not re.match(r"^[a-f0-9-]{8,64}$", uid):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    d = (INF_INITETALK_UPLOAD_ROOT / uid).resolve()
    if not _within_dir(d, INF_INITETALK_UPLOAD_ROOT):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    if not d.is_dir():
        raise HTTPException(status_code=404, detail="上传会话不存在")
    return d


def _load_inf_ecs_env_cfg() -> dict[str, Any]:
    if not INF_ECS_ENV_PATH.is_file():
        raise HTTPException(
            status_code=400,
            detail=f"未找到 ECS 配置文件：{INF_ECS_ENV_PATH}",
        )
    data: dict[str, str] = {}
    for raw in INF_ECS_ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[k.strip().upper()] = v.strip()
    host = data.get("IP", "").strip()
    password = data.get("PSW", "").strip()
    if not host or not password:
        raise HTTPException(
            status_code=400,
            detail="ecs.env 缺少必填项：IP 与 PSW",
        )
    port = int(data.get("PORT", "22") or "22")
    username = data.get("USER", "root").strip() or "root"
    remote_root = data.get("REMOTE_ROOT", "/root/InfiniteTalk").strip() or "/root/InfiniteTalk"
    remote_python = (
        data.get("REMOTE_PYTHON", "/root/miniconda3/envs/multitalk/bin/python").strip()
        or "/root/miniconda3/envs/multitalk/bin/python"
    )
    key_path = data.get("KEY_PATH", "").strip() or None
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "key_path": key_path,
        "remote_root": remote_root.rstrip("/"),
        "remote_python": remote_python,
    }


def _require_paramiko():
    try:
        import paramiko  # type: ignore
    except Exception as e:  # pragma: no cover
        raise HTTPException(
            status_code=500,
            detail="缺少 paramiko 依赖，请先在 config-studio 环境执行: pip install paramiko",
        ) from e
    return paramiko


def _build_inf_args_extra(body: InfiniteTalkRenderBody) -> list[str]:
    extra: list[str] = []
    if body.sample_shift is not None:
        extra.extend(["--sample_shift", str(body.sample_shift)])
    if body.sample_text_guide_scale is not None:
        extra.extend(["--sample_text_guide_scale", str(body.sample_text_guide_scale)])
    if body.sample_audio_guide_scale is not None:
        extra.extend(["--sample_audio_guide_scale", str(body.sample_audio_guide_scale)])
    if body.base_seed is not None:
        extra.extend(["--base_seed", str(body.base_seed)])
    if body.offload_model is not None:
        extra.extend(["--offload_model", "true" if body.offload_model else "false"])
    if body.use_teacache:
        extra.append("--use_teacache")
    if body.teacache_thresh is not None:
        extra.extend(["--teacache_thresh", str(body.teacache_thresh)])
    if body.use_apg:
        extra.append("--use_apg")
    if body.apg_momentum is not None:
        extra.extend(["--apg_momentum", str(body.apg_momentum)])
    if body.apg_norm_threshold is not None:
        extra.extend(["--apg_norm_threshold", str(body.apg_norm_threshold)])
    if body.color_correction_strength is not None:
        extra.extend(["--color_correction_strength", str(body.color_correction_strength)])
    if body.scene_seg:
        extra.append("--scene_seg")
    if body.quant:
        extra.extend(["--quant", body.quant.strip()])
        if body.quant_dir:
            extra.extend(["--quant_dir", body.quant_dir.strip()])
    if body.lora_dir:
        extra.extend(["--lora_dir", body.lora_dir.strip()])
    if body.lora_scale is not None:
        extra.extend(["--lora_scale", str(body.lora_scale)])
    return extra


def _open_inf_ecs_client(cfg: dict[str, Any]):
    paramiko = _require_paramiko()
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kwargs: dict[str, Any] = {
        "hostname": cfg["host"],
        "port": int(cfg["port"]),
        "username": cfg["username"],
        "timeout": 15,
        "banner_timeout": 15,
        "auth_timeout": 15,
    }
    if cfg.get("key_path"):
        kwargs["key_filename"] = cfg["key_path"]
    if cfg.get("password"):
        kwargs["password"] = cfg["password"]
    c.connect(**kwargs)
    return c


def _sftp_mkdir_p(sftp, remote_dir: str) -> None:
    parts = [p for p in remote_dir.split("/") if p]
    cur = "/"
    for p in parts:
        cur = cur.rstrip("/") + "/" + p
        try:
            sftp.stat(cur)
        except Exception:
            sftp.mkdir(cur)


def _run_infinitetalk_remote_job(
    job_id: str,
    body: InfiniteTalkRenderBody,
    upload_dir: Path,
    ecs_cfg: dict[str, Any],
) -> None:
    log: list[str] = []
    result_local = INF_RESULT_CACHE_ROOT / f"infinitetalk_{job_id}.mp4"
    INF_RESULT_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    started_at = time.time()
    with _jobs_lock:
        _jobs[job_id] = {
            "status": "running",
            "log": log,
            "exit_code": None,
            "kind": "infinitetalk",
            "remote": True,
            "result_path": str(result_local),
            "result_name": result_local.name,
            "started_at": started_at,
            "updated_at": started_at,
        }

    def append(line: str) -> None:
        with _jobs_lock:
            log.append(line)
            now = time.time()
            if job_id in _jobs:
                _jobs[job_id]["updated_at"] = now
            if len(log) > 8000:
                del log[:4000]

    client = None
    sftp = None
    code = -1
    try:
        face_files = list(upload_dir.glob("face.*"))
        audio_files = list(upload_dir.glob("audio.*"))
        if not face_files or not audio_files:
            raise RuntimeError("上传素材不完整（需音频 + 参考人脸图片或视频）")
        face = face_files[0]
        audio = audio_files[0]
        normalized_audio = upload_dir / "audio_input.wav"
        ff = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(audio),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(normalized_audio),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        if ff.returncode != 0 or not normalized_audio.is_file():
            raise RuntimeError("音频预处理失败")
        payload = {
            "prompt": (body.prompt or "A person is talking naturally.").strip()
            or "A person is talking naturally.",
            "cond_video": "face" + face.suffix.lower(),
            "cond_audio": {"person1": "audio_input.wav"},
        }
        input_json = upload_dir / "input.remote.json"
        input_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        append("[infinitetalk] 连接 ECS …")
        client = _open_inf_ecs_client(ecs_cfg)
        sftp = client.open_sftp()
        remote_root = str(ecs_cfg["remote_root"]).rstrip("/")
        remote_job_dir = f"{remote_root}/outputs/config-studio/uploads/{job_id}"
        _sftp_mkdir_p(sftp, remote_job_dir)
        append("[infinitetalk] 上传素材到 ECS …")
        remote_face = f"{remote_job_dir}/{payload['cond_video']}"
        remote_audio = f"{remote_job_dir}/audio_input.wav"
        remote_input_json = f"{remote_job_dir}/input.json"
        sftp.put(str(face), remote_face)
        sftp.put(str(normalized_audio), remote_audio)
        sftp.put(str(input_json), remote_input_json)

        remote_output_stem = f"{remote_root}/outputs/config-studio/infinitetalk_{job_id}"
        cmd = [
            str(ecs_cfg["remote_python"]),
            "generate_infinitetalk.py",
            "--ckpt_dir",
            f"{remote_root}/weights/Wan2.1-I2V-14B-480P",
            "--wav2vec_dir",
            f"{remote_root}/weights/chinese-wav2vec2-base",
            "--infinitetalk_dir",
            f"{remote_root}/weights/InfiniteTalk/single/infinitetalk.safetensors",
            "--input_json",
            remote_input_json,
            "--size",
            body.size.strip(),
            "--sample_steps",
            str(body.sample_steps),
            "--mode",
            body.mode.strip(),
            "--motion_frame",
            str(body.motion_frame),
            "--max_frame_num",
            str(body.max_frame_num),
            "--num_persistent_param_in_dit",
            str(body.num_persistent_param_in_dit),
            "--save_file",
            remote_output_stem,
            *_build_inf_args_extra(body),
        ]
        shell_cmd = "cd " + shlex.quote(remote_root) + " && " + " ".join(shlex.quote(x) for x in cmd)
        append("[infinitetalk] ECS 开始渲染 …")
        _, stdout, stderr = client.exec_command(shell_cmd, get_pty=True)
        chan = stdout.channel
        last_heartbeat = time.time()
        while True:
            had_output = False
            if chan.recv_ready():
                chunk = chan.recv(4096).decode("utf-8", errors="replace")
                for ln in chunk.splitlines():
                    append(ln)
                had_output = True
            if chan.recv_stderr_ready():
                chunk = chan.recv_stderr(4096).decode("utf-8", errors="replace")
                for ln in chunk.splitlines():
                    append(ln)
                had_output = True
            if chan.exit_status_ready():
                if chan.recv_ready():
                    chunk = chan.recv(4096).decode("utf-8", errors="replace")
                    for ln in chunk.splitlines():
                        append(ln)
                if chan.recv_stderr_ready():
                    chunk = chan.recv_stderr(4096).decode("utf-8", errors="replace")
                    for ln in chunk.splitlines():
                        append(ln)
                break
            now = time.time()
            if had_output:
                last_heartbeat = now
            elif now - last_heartbeat >= 15:
                append("[infinitetalk] 渲染进行中（暂无新日志，等待远端输出）…")
                last_heartbeat = now
            time.sleep(0.1)
        code = chan.recv_exit_status()
        if code == 0:
            remote_result = remote_output_stem + ".mp4"
            append("[infinitetalk] 下载成片到本地缓存 …")
            sftp.get(remote_result, str(result_local))
            if result_local.is_file():
                append(f"[infinitetalk] 成片已就绪：{result_local.name}")
            else:
                append("[infinitetalk] 远端返回成功，但本地成片未找到")
    except Exception as e:
        append(f"[infinitetalk] 异常: {e}")
    finally:
        try:
            if sftp:
                sftp.close()
        except Exception:
            pass
        try:
            if client:
                client.close()
        except Exception:
            pass
        with _jobs_lock:
            if job_id in _jobs and _jobs[job_id].get("status") != "cancelled":
                _jobs[job_id]["exit_code"] = code
                _jobs[job_id]["status"] = "done" if code == 0 else "error"
            if job_id in _jobs:
                finished_at = time.time()
                _jobs[job_id]["finished_at"] = finished_at
                _jobs[job_id]["updated_at"] = finished_at
                st = _jobs[job_id].get("started_at")
                if isinstance(st, (int, float)):
                    _jobs[job_id]["duration_sec"] = max(
                        0.0, round(finished_at - float(st), 3)
                    )


def _prepare_infinitetalk_command(
    body: InfiniteTalkRenderBody,
    upload_dir: Path,
    job_id: str,
) -> tuple[list[str], Path, Path]:
    root = _inf_root()
    if not root.is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"INFINITETALK_ROOT 不存在：{root}",
        )
    script = root / "generate_infinitetalk.py"
    _assert_inf_file_exists(script, "generate_infinitetalk.py")

    ckpt_dir = Path(
        os.environ.get(
            "INFINITETALK_CKPT_DIR",
            str(root / "weights" / "Wan2.1-I2V-14B-480P"),
        )
    ).expanduser()
    wav2vec_dir = Path(
        os.environ.get(
            "INFINITETALK_WAV2VEC_DIR",
            str(root / "weights" / "chinese-wav2vec2-base"),
        )
    ).expanduser()
    infinitetalk_dir = Path(
        os.environ.get(
            "INFINITETALK_WEIGHT_FILE",
            str(root / "weights" / "InfiniteTalk" / "single" / "infinitetalk.safetensors"),
        )
    ).expanduser()
    _assert_inf_file_exists(ckpt_dir / "models_t5_umt5-xxl-enc-bf16.pth", "T5 权重")
    if not wav2vec_dir.is_dir():
        raise HTTPException(status_code=400, detail=f"缺少 wav2vec 目录: {wav2vec_dir}")
    _assert_inf_file_exists(infinitetalk_dir, "InfiniteTalk 条件权重")

    face_files = list(upload_dir.glob("face.*"))
    audio_files = list(upload_dir.glob("audio.*"))
    if not face_files or not audio_files:
        raise HTTPException(status_code=400, detail="上传素材不完整（需音频+face 图）")
    face = face_files[0]
    audio = audio_files[0]
    normalized_audio = upload_dir / "audio_input.wav"
    ffmpeg_cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(audio),
        "-ac",
        "1",
        "-ar",
        "16000",
        str(normalized_audio),
    ]
    ff = subprocess.run(
        ffmpeg_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if ff.returncode != 0 or not normalized_audio.is_file():
        tail = (ff.stdout or "").strip().splitlines()[-12:]
        msg = "\n".join(tail) if tail else "ffmpeg 音频转换失败"
        raise HTTPException(status_code=400, detail=f"音频预处理失败：\n{msg}")

    inf_outputs = root / "outputs" / "config-studio"
    inf_outputs.mkdir(parents=True, exist_ok=True)
    output_stem = f"infinitetalk_{job_id}"
    output_abs_stem = inf_outputs / output_stem
    result_path = inf_outputs / f"{output_stem}.mp4"

    input_json_path = upload_dir / "input.json"
    payload = {
        "prompt": (body.prompt or "A person is talking naturally.").strip()
        or "A person is talking naturally.",
        "cond_video": str(face.resolve()),
        "cond_audio": {"person1": str(normalized_audio.resolve())},
    }
    input_json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    size = body.size.strip()
    if size not in {"infinitetalk-480", "infinitetalk-720"}:
        raise HTTPException(status_code=400, detail="size 仅支持 infinitetalk-480/720")
    mode = body.mode.strip()
    if mode not in {"clip", "streaming"}:
        raise HTTPException(status_code=400, detail="mode 仅支持 clip/streaming")

    cmd = [
        _inf_python(),
        str(script),
        "--ckpt_dir",
        str(ckpt_dir),
        "--wav2vec_dir",
        str(wav2vec_dir),
        "--infinitetalk_dir",
        str(infinitetalk_dir),
        "--input_json",
        str(input_json_path),
        "--size",
        size,
        "--sample_steps",
        str(body.sample_steps),
        "--mode",
        mode,
        "--motion_frame",
        str(body.motion_frame),
        "--max_frame_num",
        str(body.max_frame_num),
        "--num_persistent_param_in_dit",
        str(body.num_persistent_param_in_dit),
        "--save_file",
        str(output_abs_stem),
    ]
    if body.sample_shift is not None:
        cmd.extend(["--sample_shift", str(body.sample_shift)])
    if body.sample_text_guide_scale is not None:
        cmd.extend(["--sample_text_guide_scale", str(body.sample_text_guide_scale)])
    if body.sample_audio_guide_scale is not None:
        cmd.extend(["--sample_audio_guide_scale", str(body.sample_audio_guide_scale)])
    if body.base_seed is not None:
        cmd.extend(["--base_seed", str(body.base_seed)])
    if body.offload_model is not None:
        cmd.extend(["--offload_model", "true" if body.offload_model else "false"])
    if body.use_teacache:
        cmd.append("--use_teacache")
    if body.teacache_thresh is not None:
        cmd.extend(["--teacache_thresh", str(body.teacache_thresh)])
    if body.use_apg:
        cmd.append("--use_apg")
    if body.apg_momentum is not None:
        cmd.extend(["--apg_momentum", str(body.apg_momentum)])
    if body.apg_norm_threshold is not None:
        cmd.extend(["--apg_norm_threshold", str(body.apg_norm_threshold)])
    if body.color_correction_strength is not None:
        cmd.extend(["--color_correction_strength", str(body.color_correction_strength)])
    if body.scene_seg:
        cmd.append("--scene_seg")
    if body.quant:
        cmd.extend(["--quant", body.quant.strip()])
        if body.quant_dir:
            cmd.extend(["--quant_dir", body.quant_dir.strip()])
    if body.lora_dir:
        cmd.extend(["--lora_dir", body.lora_dir.strip()])
    if body.lora_scale is not None:
        cmd.extend(["--lora_scale", str(body.lora_scale)])
    return cmd, root, result_path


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


@app.post("/api/infinitetalk/render")
def start_infinitetalk_render(body: InfiniteTalkRenderBody) -> dict[str, str]:
    upload_dir = _resolve_inf_upload(body.upload_id)
    job_id = str(uuid.uuid4())
    with _inf_ecs_lock:
        ecs_cfg = dict(_inf_ecs_cfg) if _inf_ecs_cfg else None
    if not ecs_cfg:
        raise HTTPException(status_code=400, detail="请先点击“连接ECS”并连接成功")
    t = threading.Thread(
        target=_run_infinitetalk_remote_job,
        args=(job_id, body, upload_dir, ecs_cfg),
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
    lg = out.get("log")
    if isinstance(lg, list):
        out["log_lines"] = len(lg)
    st = out.get("started_at")
    if isinstance(st, (int, float)):
        end = out.get("finished_at")
        if not isinstance(end, (int, float)):
            end = time.time()
        out["elapsed_sec"] = max(0.0, round(float(end) - float(st), 3))
    rp = out.get("result_path")
    if isinstance(rp, str) and rp.strip():
        out["result_ready"] = Path(rp).is_file()
    else:
        out["result_ready"] = False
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
        now = time.time()
        j["updated_at"] = now
        j["finished_at"] = now
        st = j.get("started_at")
        if isinstance(st, (int, float)):
            j["duration_sec"] = max(0.0, round(now - float(st), 3))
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


@app.get("/api/infinitetalk/result/{job_id}")
def infinitetalk_result(job_id: str):
    with _jobs_lock:
        j = _jobs.get(job_id)
    if not j:
        raise HTTPException(status_code=404, detail="任务不存在")
    rp = j.get("result_path")
    if not isinstance(rp, str) or not rp.strip():
        raise HTTPException(status_code=404, detail="该任务无导出文件")
    p = Path(rp).resolve()
    if not p.is_file():
        raise HTTPException(status_code=404, detail="结果文件尚未生成")
    return FileResponse(
        p,
        media_type="video/mp4",
        filename=j.get("result_name") or p.name,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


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

    parser = argparse.ArgumentParser(description="Config Studio server")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="监听端口，默认 8765")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="开启开发调试模式（启用前端热刷新 token 轮询）",
    )
    args = parser.parse_args()

    global DEBUG_MODE
    DEBUG_MODE = bool(args.debug or _env_bool("CONFIG_STUDIO_DEBUG", False))

    uvicorn.run(
        app,
        host=str(args.host),
        port=int(args.port),
        reload=False,
    )


if __name__ == "__main__":
    main()
