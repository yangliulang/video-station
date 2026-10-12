#!/usr/bin/env python3
"""
Web Studio — 阶段 A：本地 Web 控制台，读写 scene 下 JSON5、触发渲染、预览成片。

在 video-work 根目录执行：
  pip install -r gui/web-studio/requirements.txt
  python3 gui/web-studio/server.py
浏览器打开 http://127.0.0.1:8765
"""
from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import http.client
import json
import mimetypes
import os
import random
import re
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
import shlex
import shutil
import subprocess
import stat
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Annotated, Any, Callable

import json5
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator, model_validator

from longcat_batch import (
    LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
    batch_job_append_error,
    batch_job_get,
    batch_job_new,
    batch_job_update,
    build_voice_segments_plan,
    concat_segment_clip_mp4s,
    default_batch_dir_rel,
    ffprobe_duration as _longcat_ffprobe_duration,
    plan_submit_audio_head_clip,
    prepare_batch_submit_audio_clip,
    segment_clip_id,
    stitch_longcat_batch,
)

HERE = Path(__file__).resolve().parent
VIDEO_WORK = HERE.parent.parent
PRESETS_DIR = HERE / "presets"
MAX_DIFF_LINES = 4500
DEV_RELOAD_EXTS = {".py", ".js", ".css", ".html", ".svg"}
INF_INITETALK_UPLOAD_ROOT = HERE / ".runtime" / "infinitetalk_uploads"
INF_RESULT_CACHE_ROOT = HERE / ".runtime" / "infinitetalk_results"
INF_JOB_CACHE_ROOT = HERE / ".runtime" / "infinitetalk_jobs"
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

INFINITETALK_DEFAULT_PROMPT = (
    "A person speaking to camera with subtle, natural lip movement; mouth not wide open; "
    "photorealistic skin and teeth."
)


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


_AUDIO_LIB_PREVIEW_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".aac", ".ogg", ".opus"}
_AUDIO_LIB_MEDIA_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
}


_FONT_SERVE_EXTS = {".ttf", ".otf", ".ttc", ".woff", ".woff2"}
_FONT_MEDIA_TYPES = {
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".ttc": "font/collection",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
_FONT_CATALOG_CACHE: list[dict[str, str]] | None = None
_FONT_CATALOG_BY_NAME: dict[str, str] = {}


def _system_font_roots() -> list[Path]:
    roots = [
        Path.home() / "Library/Fonts",
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/usr/share/fonts"),
        Path.home() / ".local" / "share" / "fonts",
    ]
    if os.name == "nt":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        roots.append(Path(windir) / "Fonts")
    return [r.resolve() for r in roots if r.is_dir()]


def _primary_font_family_name(raw: str) -> str:
    return raw.split(",", 1)[0].strip()


def _is_allowed_system_font_path(p: Path) -> bool:
    p = p.resolve()
    for root in _system_font_roots():
        if _within_dir(p, root):
            return True
    # macOS 13+：部分系统字体在 MobileAsset 字库包内（fc-list / fc-match 常指向此处）
    if sys.platform == "darwin":
        s = str(p)
        if (
            "/System/Library/AssetsV2/" in s
            and "com_apple_MobileAsset_Font" in s
            and "/AssetData/" in s
        ):
            return True
    return False


def safe_system_font_file(path: str) -> Path:
    """Web 字体预览：仅允许本机常见字库目录下的字体文件。"""
    raw = path.strip()
    if not raw:
        raise HTTPException(status_code=400, detail="缺少 path")
    p = Path(raw).expanduser().resolve()
    if not p.is_file():
        raise HTTPException(status_code=404, detail="字体文件不存在")
    ext = p.suffix.lower()
    if ext not in _FONT_SERVE_EXTS:
        raise HTTPException(status_code=400, detail="不支持的字体类型")
    if not _is_allowed_system_font_path(p):
        raise HTTPException(status_code=403, detail="字体路径不在允许的字库目录内")
    return p


def _resolve_font_file_by_family(name: str) -> Path | None:
    q = str(name).strip()
    if not q:
        return None
    _collect_system_font_catalog()
    cached = _FONT_CATALOG_BY_NAME.get(q)
    if cached:
        try:
            return safe_system_font_file(cached)
        except HTTPException:
            pass
    fc = shutil.which("fc-match")
    if fc:
        try:
            r = subprocess.run(
                [fc, "-f", "%{file}\n", q],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if r.returncode == 0 and r.stdout.strip():
                line = r.stdout.strip().split("\n")[0].strip()
                if line:
                    p = Path(line).expanduser().resolve()
                    if p.is_file():
                        try:
                            return safe_system_font_file(str(p))
                        except HTTPException:
                            pass
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def _collect_system_font_catalog() -> list[dict[str, str]]:
    """本机可用字体族（供 Web Studio 预览与复制 hooks.font 名）。"""
    global _FONT_CATALOG_CACHE, _FONT_CATALOG_BY_NAME
    if _FONT_CATALOG_CACHE is not None:
        return _FONT_CATALOG_CACHE

    by_name: dict[str, str] = {}
    fc = shutil.which("fc-list")
    if fc:
        try:
            r = subprocess.run(
                [fc, "-f", "%{family}\t%{file}\n"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if r.returncode == 0 and r.stdout.strip():
                for line in r.stdout.splitlines():
                    if "\t" not in line:
                        continue
                    fam_raw, file_raw = line.split("\t", 1)
                    fam = _primary_font_family_name(fam_raw)
                    fp = Path(file_raw.strip()).expanduser()
                    if not fam or fam.startswith("."):
                        continue
                    if not fp.is_file():
                        continue
                    try:
                        safe_system_font_file(str(fp.resolve()))
                    except HTTPException:
                        continue
                    if fam not in by_name:
                        by_name[fam] = str(fp.resolve())
        except (OSError, subprocess.TimeoutExpired):
            pass

    if not by_name:
        seen: set[Path] = set()
        for root in _system_font_roots():
            for pat in ("*.ttf", "*.otf", "*.ttc", "*.woff", "*.woff2"):
                for fp in sorted(root.rglob(pat)):
                    if not fp.is_file() or fp in seen:
                        continue
                    seen.add(fp)
                    try:
                        safe_system_font_file(str(fp.resolve()))
                    except HTTPException:
                        continue
                    name = fp.stem
                    if not name or name.startswith("."):
                        continue
                    if name not in by_name:
                        by_name[name] = str(fp.resolve())

    items = [{"name": k, "file": v} for k, v in sorted(by_name.items(), key=lambda x: x[0].casefold())]
    _FONT_CATALOG_BY_NAME = {it["name"]: it["file"] for it in items}
    _FONT_CATALOG_CACHE = items
    return items


def safe_audio_library_file(rel: str) -> Path:
    """manifest / Web 试听：`path` 为相对 `audio/`（如 alert/foo.wav）。"""
    rel = rel.strip().replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    audio_root = (VIDEO_WORK / "audio").resolve()
    p = (audio_root / rel).resolve()
    if not _within_dir(p, audio_root):
        raise HTTPException(status_code=400, detail="须位于 audio/ 下")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    ext = p.suffix.lower()
    if ext not in _AUDIO_LIB_PREVIEW_EXTS:
        raise HTTPException(status_code=400, detail="不支持的音频类型")
    return p


def safe_output_video_path(rel: str) -> Path:
    p = safe_output_media_path(rel)
    if p.suffix.lower() not in (".mp4", ".webm", ".mov", ".mkv"):
        raise HTTPException(status_code=400, detail="不支持的视频预览类型")
    return p


def safe_output_media_path(rel: str) -> Path:
    """成片预览区可播放 output/ 下的视频或完整口播音频。"""
    rel = rel.strip().replace("\\", "/")
    if ".." in rel or rel.startswith("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    p = (VIDEO_WORK / "output" / rel).resolve()
    out_root = (VIDEO_WORK / "output").resolve()
    if not _within_dir(p, out_root):
        raise HTTPException(status_code=400, detail="须位于 output/ 下")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    if p.suffix.lower() not in (
        ".mp4",
        ".webm",
        ".mov",
        ".mkv",
        ".wav",
        ".mp3",
        ".m4a",
        ".flac",
        ".aac",
        ".ogg",
        ".opus",
    ):
        raise HTTPException(status_code=400, detail="不支持的预览类型")
    return p


_MATERIAL_PREVIEW_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def safe_material_image_file(rel: str) -> Path:
    """Web Studio：预览 material/ 下图片（如 MiniMax 文生图落盘结果）。"""
    rel = rel.strip().replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    root = VIDEO_WORK.resolve()
    p = (root / rel).resolve()
    if not _within_dir(p, root):
        raise HTTPException(status_code=400, detail="路径须位于项目根内")
    mat_root = (VIDEO_WORK / "material").resolve()
    if not _within_dir(p, mat_root):
        raise HTTPException(status_code=400, detail="须位于 material/ 下")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    ext = p.suffix.lower()
    if ext not in _MATERIAL_PREVIEW_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="不支持的图片类型")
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


app = FastAPI(title="Video Web Studio", version="0.1.0")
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


def _safe_job_key(job_id: str) -> str:
    s = str(job_id or "").strip()
    if not s:
        return "unknown"
    return re.sub(r"[^A-Za-z0-9_.-]", "_", s)[:180] or "unknown"


def _inf_job_meta_path(job_id: str) -> Path:
    return INF_JOB_CACHE_ROOT / (_safe_job_key(job_id) + ".json")


def _inf_job_log_path(job_id: str) -> Path:
    return INF_JOB_CACHE_ROOT / (_safe_job_key(job_id) + ".log")


def _write_inf_job_meta(job_id: str, payload: dict[str, Any]) -> None:
    INF_JOB_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    p = _inf_job_meta_path(job_id)
    p.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _append_inf_job_log(job_id: str, line: str) -> None:
    INF_JOB_CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    p = _inf_job_log_path(job_id)
    with p.open("a", encoding="utf-8") as wf:
        wf.write(line.rstrip("\n") + "\n")


def _read_inf_job_meta(job_id: str) -> dict[str, Any] | None:
    p = _inf_job_meta_path(job_id)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _read_inf_job_log_lines(job_id: str, max_lines: int = 8000) -> list[str]:
    p = _inf_job_log_path(job_id)
    if not p.is_file():
        return []
    try:
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return []
    if len(lines) > max_lines:
        return lines[-max_lines:]
    return lines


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
    mode: str = Field("full", description="full | audio | pipeline07")
    extra_args: list[str] = Field(default_factory=list)
    voice_id: str | None = Field(
        default=None,
        description="MiniMax TTS voice_id；非空时在 full/audio 模式附加 --voice-id（覆盖 env / 模版）",
    )
    studio_debug_scene_index: int | None = Field(
        default=None,
        description=(
            "仅 full 模式：渲染成功且为单镜试跑时，将 output/output_name 成片复制到 "
            "同目录 _studio_debug/scene_NNN.mp4（NNN 为 1-based 分镜号），同镜反复渲染覆盖该文件"
        ),
    )


def _inf_align_multitalk_frame_num(n: int) -> int:
    """
    InfiniteTalk `wan/multitalk.py`：`msk` 在时间维上 concat 后长度为 frame_num+3，
    再 `view(1, T//4, 4, lat_h, lat_w)`，故须 (frame_num+3) % 4 == 0，即 frame_num ≡ 1 (mod 4)。
    """
    cap = 2397
    lo = 17
    x = min(cap, max(lo, int(n)))
    r = x % 4
    if r == 1:
        return x
    if r == 0:
        return min(cap, x + 1) if x + 1 <= cap else x - 3
    if r == 2:
        return max(lo, x - 1)
    return min(cap, x + 2) if x + 2 <= cap else max(lo, x - 2)


class InfiniteTalkRenderBody(BaseModel):
    upload_id: str = Field(
        ...,
        description="上传会话目录名，来自 /api/infinitetalk/upload（时间格式或历史 UUID）",
    )
    sample_steps: int = Field(8, ge=4, le=80)
    # multitalk msk 时间维 concat 后为 frame_num+3，再按 4 分组 view，须满足 frame_num ≡ 1 (mod 4)
    frame_num: int = Field(81, ge=5, le=2397)
    max_frame_num: int = Field(81, ge=5, le=2397)
    size: str = Field("infinitetalk-480", description="infinitetalk-480 | infinitetalk-720")
    mode: str = Field("clip", description="clip | streaming")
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

    @field_validator("frame_num", "max_frame_num", mode="before")
    @classmethod
    def _coerce_each_frame_field_to_multitalk(cls, v: Any) -> int:
        """解析 JSON 时即对齐为 4n+1，避免残留旧校验或手填 80/748 等非法值。"""
        if isinstance(v, bool):
            raise TypeError("frame_num / max_frame_num 不能为布尔值")
        try:
            n = int(v)
        except (TypeError, ValueError) as e:
            raise ValueError("frame_num 与 max_frame_num 须为整数") from e
        return _inf_align_multitalk_frame_num(n)

    @model_validator(mode="after")
    def _align_multitalk_frame_nums(self) -> InfiniteTalkRenderBody:
        mf = _inf_align_multitalk_frame_num(int(self.max_frame_num))
        fn = _inf_align_multitalk_frame_num(int(self.frame_num))
        if fn > mf:
            fn = mf
        object.__setattr__(self, "max_frame_num", mf)
        object.__setattr__(self, "frame_num", fn)
        return self


class WaveSpeedCalculateBody(BaseModel):
    """代理控制台 model_product/calculate；可选 model_uuid（与提交所用模型一致）。"""

    inputs: dict[str, Any] = Field(..., description="与 model_product/calculate 的 inputs 字段一致")
    model_uuid: str | None = Field(
        None,
        description="wavespeed-ai/infinitetalk（默认）或 wavespeed-ai/longcat-avatar",
    )


class LongcatBatchStartBody(BaseModel):
    """LongCat 批量：按模版扫描 voice 片段并多次提交（参考图共用一条直链）。"""

    template_path: str = Field(..., description="scene 下模版，如 scene/foo.json5")
    image_url: str = Field(..., description="参考图 WaveSpeed https 直链")
    resolution: str = Field("720p", description="480p 或 720p")
    prompt: str = ""
    seed: int = -1
    out_dir_rel: str = Field(
        "",
        description="输出目录相对项目根；默认同 material/longcat_batch/{stem}",
    )
    submit_mode: str = Field(
        "serial",
        description="serial：逐段提交并等待；async：先提交所有远端任务，再轮询下载",
    )

    @field_validator("submit_mode")
    @classmethod
    def _validate_submit_mode(cls, v: str) -> str:
        s = (v or "serial").strip().lower()
        if s in ("async", "parallel", "concurrent"):
            return "async"
        if s in ("", "serial", "sync"):
            return "serial"
        raise ValueError("submit_mode 须为 serial 或 async")


class LongcatBatchStitchBody(BaseModel):
    template_path: str = Field(..., description="与批量渲染时相同的 scene 模版路径")
    dir_rel: str = Field(
        ...,
        description="批量 mp4 所在目录（相对项目根），如 material/longcat_batch/pipeline_scene_template",
    )


class LongcatBatchResumeDownloadBody(BaseModel):
    template_path: str = Field(..., description="与批量渲染时相同的 scene 模版路径")
    dir_rel: str = Field(..., description="含 predictions.json 的输出目录（相对项目根）")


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
        if p.name.startswith("."):
            continue
        rel = p.relative_to(VIDEO_WORK).as_posix()
        out.append({"path": rel, "name": p.name})
    for p in sorted(scene.glob("*.json")):
        if p.name.startswith("."):
            continue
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


def _minimax_env_voice_entries() -> list[dict[str, str]]:
    """从 account/minimax.env（或 MINIMAX_ENV_FILE）解析 MINIMAX_TTS_VOICE_ID / MINIMAX_TTS_VOICE_ID_*。"""
    custom = os.environ.get("MINIMAX_ENV_FILE", "").strip()
    if custom:
        path = Path(custom).expanduser()
        if not path.is_absolute():
            path = (VIDEO_WORK / path).resolve()
    else:
        path = VIDEO_WORK / "account" / "minimax.env"
    rows: list[tuple[str, str]] = []
    if not path.is_file():
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        if not val:
            continue
        if key == "MINIMAX_TTS_VOICE_ID" or key.startswith("MINIMAX_TTS_VOICE_ID_"):
            rows.append((key, val))

    def sort_key(item: tuple[str, str]) -> tuple[int, str]:
        k = item[0]
        if k == "MINIMAX_TTS_VOICE_ID":
            return (0, "")
        suffix = k.removeprefix("MINIMAX_TTS_VOICE_ID_")
        if suffix.isdigit():
            return (1, f"{int(suffix):010d}")
        return (2, suffix)

    rows.sort(key=sort_key)
    return [{"key": a, "value": b} for a, b in rows]


@app.get("/api/minimax/voice-ids")
def minimax_voice_ids() -> dict[str, Any]:
    return {"voices": _minimax_env_voice_entries()}


def _minimax_env_file_path() -> Path:
    custom = os.environ.get("MINIMAX_ENV_FILE", "").strip()
    if custom:
        p = Path(custom).expanduser()
        if not p.is_absolute():
            p = (VIDEO_WORK / p).resolve()
        return p
    return (VIDEO_WORK / "account" / "minimax.env").resolve()


def _read_minimax_env_value(key: str) -> str | None:
    path = _minimax_env_file_path()
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, val = line.partition("=")
        if k.strip() != key:
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
            val = val[1:-1]
        return val if val else None
    return None


def _require_minimax_api_key() -> str:
    k = _read_minimax_env_value("MINIMAX_API_KEY")
    if not k or not str(k).strip():
        raise HTTPException(
            status_code=500,
            detail="未配置 MiniMax API：请在 account/minimax.env 中设置 MINIMAX_API_KEY",
        )
    return str(k).strip()


def _minimax_api_base() -> str:
    raw = os.environ.get("MINIMAX_API_BASE", "").strip()
    if raw:
        return raw.rstrip("/")
    return "https://api.minimaxi.com"


def _urllib_https_verify_enabled() -> bool:
    """本机出站 HTTPS（MiniMax、WaveSpeed、远程 audio/image URL 校验时长等）是否校验证书。"""
    for src in (
        os.environ.get("VIDEO_WORK_SSL_VERIFY"),
        os.environ.get("WAVESPEED_SSL_VERIFY"),
        os.environ.get("MINIMAX_SSL_VERIFY"),
        _read_minimax_env_value("MINIMAX_SSL_VERIFY"),
        _read_wavespeed_env_value("VIDEO_WORK_SSL_VERIFY"),
        _read_wavespeed_env_value("WAVESPEED_SSL_VERIFY"),
        _read_wavespeed_env_value("MINIMAX_SSL_VERIFY"),
    ):
        if src is None:
            continue
        s = str(src).strip().lower()
        if s in ("0", "false", "no", "off"):
            return False
        if s in ("1", "true", "yes", "on"):
            return True
    return True


def _urllib_https_cafile() -> str | None:
    """返回首个存在的 PEM；候选非空但都无效时抛错。"""
    raw_list: list[str] = []
    for getter in (
        lambda: os.environ.get("VIDEO_WORK_SSL_CAFILE", "").strip(),
        lambda: os.environ.get("WAVESPEED_SSL_CAFILE", "").strip(),
        lambda: os.environ.get("MINIMAX_SSL_CAFILE", "").strip(),
        lambda: os.environ.get("SSL_CERT_FILE", "").strip(),
        lambda: (_read_minimax_env_value("MINIMAX_SSL_CAFILE") or "").strip(),
        lambda: (_read_wavespeed_env_value("VIDEO_WORK_SSL_CAFILE") or "").strip(),
        lambda: (_read_wavespeed_env_value("WAVESPEED_SSL_CAFILE") or "").strip(),
    ):
        v = getter()
        if v and v not in raw_list:
            raw_list.append(v)

    tried: list[str] = []
    for raw in raw_list:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (VIDEO_WORK / p).resolve()
        else:
            p = p.resolve()
        tried.append(str(p))
        if p.is_file():
            return str(p)
    if raw_list:
        raise HTTPException(
            status_code=500,
            detail="SSL 自定义 CA 路径无效（VIDEO_WORK_SSL_CAFILE / WAVESPEED_SSL_CAFILE / MINIMAX_SSL_CAFILE / SSL_CERT_FILE），已尝试："
            + "; ".join(tried),
        )
    return None


def _urllib_https_ssl_context() -> ssl.SSLContext:
    """
    本机出站 urllib HTTPS：MiniMax、WaveSpeed API（InfiniteTalk / LongCat / 上传 / 计价）、
    远程 audio/image 直链 ffprobe 等。
    - ``WAVESPEED_SSL_VERIFY=0`` 或 ``VIDEO_WORK_SSL_VERIFY=0`` 或 ``MINIMAX_SSL_VERIFY=0``
      （及 wavespeed.env / minimax.env 同名）：关闭校验（仅可信网络）。
    - ``*_SSL_CAFILE`` / ``SSL_CERT_FILE``：信任自定义 PEM。
    已安装 certifi 时用其 CA 包；否则退回 ``ssl.create_default_context()``。
    WaveSpeed 域名下对 EOF/reset 类瞬态错误另有短重试（见 ``_wavespeed_urlopen_read_json``）。
    """
    if not _urllib_https_verify_enabled():
        return ssl._create_unverified_context()
    ca = _urllib_https_cafile()
    if ca:
        return ssl.create_default_context(cafile=ca)
    try:
        import certifi

        bundle = certifi.where()
        if bundle and Path(bundle).is_file():
            return ssl.create_default_context(cafile=bundle)
    except ImportError:
        pass
    return ssl.create_default_context()


def _ssl_failure_hint(exc_reason: object) -> str:
    msg = str(exc_reason).lower()
    if not any(
        t in msg
        for t in (
            "certificate",
            "ssl",
            "tls",
            "unexpected_eof",
            "eof occurred",
            "eof while reading",
            "verify failed",
            "hostname",
            "handshake",
        )
    ):
        return ""
    return (
        " 可设环境变量 WAVESPEED_SSL_VERIFY=0 或 VIDEO_WORK_SSL_VERIFY=0（仅可信网络），"
        " 或在 account/wavespeed.env、minimax.env 中写同名项；也可配置 WAVESPEED_SSL_CAFILE 等 PEM。"
        " 建议安装 certifi 后重启服务（对应 Python：python3 -m pip install certifi）。"
    )


def _urllib_is_transient_url_error(reason: object) -> bool:
    """TLS/链路偶发半开或对端重置，短时退避重试常可恢复（与是否关闭证书校验无关）。"""
    s = str(reason or "").lower()
    if not s:
        return False
    return any(
        n in s
        for n in (
            "unexpected_eof",
            "eof occurred in violation",
            "eof while reading",
            "connection reset",
            "connection aborted",
            "broken pipe",
            "errno 54",
            "errno 104",
        )
    )


def _http_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    body: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    data_bytes: bytes | None = None
    hdrs = dict(headers)
    if body is not None:
        data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
    ctx = _urllib_https_ssl_context()
    try:
        open_kw: dict[str, Any] = {"timeout": timeout, "context": ctx}
        with urllib.request.urlopen(req, **open_kw) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise HTTPException(
            status_code=502,
            detail=f"MiniMax HTTP {e.code}: {err_body[:1200]}",
        ) from e
    except urllib.error.URLError as e:
        hint = _ssl_failure_hint(e.reason)
        raise HTTPException(
            status_code=502,
            detail=f"MiniMax 网络错误: {e.reason}.{hint}",
        ) from e


def _minimax_raise_if_error(resp: dict[str, Any], prefix: str = "MiniMax") -> None:
    br = resp.get("base_resp")
    if isinstance(br, dict):
        code = br.get("status_code")
        if code is not None and int(code) != 0:
            msg = str(br.get("status_msg", "") or "")
            raise HTTPException(
                status_code=400,
                detail=f"{prefix}: {code} {msg}".strip(),
            )


def _download_url_bytes(
    url: str,
    timeout: float = 300.0,
    *,
    max_attempts: int = 8,
    retry_base_sec: float = 2.0,
) -> bytes:
    """GET 直链二进制；对 CDN/链路瞬断与 TLS EOF 做指数退避重试。"""
    u = url.strip()
    if not u.startswith("http"):
        u = "https://" + u.lstrip("/")
    req = urllib.request.Request(u, method="GET")
    ctx = _urllib_https_ssl_context()
    open_kw: dict[str, Any] = {"timeout": timeout, "context": ctx}
    last_detail = ""

    def _sleep_backoff(attempt: int) -> None:
        time.sleep(min(60.0, retry_base_sec * (1.8**attempt)))

    for attempt in range(max_attempts):
        try:
            with urllib.request.urlopen(req, **open_kw) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            last_detail = f"HTTP {e.code}"
            if (
                e.code in (408, 425, 429, 500, 502, 503, 504)
                and attempt < max_attempts - 1
            ):
                _sleep_backoff(attempt)
                continue
            raise HTTPException(
                status_code=502,
                detail=f"下载素材失败 HTTP {e.code}",
            ) from e
        except urllib.error.URLError as e:
            last_detail = str(e.reason)
            if _urllib_is_transient_url_error(e.reason) and attempt < max_attempts - 1:
                _sleep_backoff(attempt)
                continue
            hint = _ssl_failure_hint(e.reason)
            raise HTTPException(
                status_code=502,
                detail=f"下载素材失败: {e.reason}.{hint}",
            ) from e
        except (http.client.IncompleteRead, http.client.RemoteDisconnected) as e:
            msg = str(e)
            last_detail = msg
            if attempt < max_attempts - 1:
                _sleep_backoff(attempt)
                continue
            raise HTTPException(
                status_code=502,
                detail=f"下载素材失败: {msg[:280]}",
            ) from e
        except (TimeoutError, ssl.SSLError, OSError) as e:
            msg = str(e)
            last_detail = msg
            if _urllib_is_transient_url_error(msg) and attempt < max_attempts - 1:
                _sleep_backoff(attempt)
                continue
            hint = _ssl_failure_hint(msg)
            raise HTTPException(
                status_code=502,
                detail=f"下载素材失败: {msg[:280]}.{hint}",
            ) from e

    raise HTTPException(
        status_code=502,
        detail=f"下载素材失败：已重试 {max_attempts} 次仍失败：{last_detail[:400]}",
    )


def _safe_asset_keyword(name: str) -> str:
    s = str(name or "").strip()
    if not s:
        raise HTTPException(status_code=400, detail="关键词（文件名）不能为空")
    s = re.sub(r"[^\w\u4e00-\u9fff\-]+", "_", s, flags=re.UNICODE)
    s = s.strip("._-")
    if not s:
        s = "asset"
    return s[:100]


def _minimax_save_stem_from_prompt(prompt: str, max_chars: int = 10) -> str:
    """保存文件名：在 prompt 开头最多 max_chars 个字符范围内随机取一段连续子串，再安全化。"""
    s = (prompt or "").strip().replace("\n", " ").replace("\r", "")
    if not s:
        return "asset"
    prefix = s[:max_chars]
    if not prefix.strip():
        return "asset"
    n = len(prefix)
    ell = random.randint(1, n)
    start = random.randint(0, n - ell)
    chunk = prefix[start : start + ell].strip()
    if not chunk:
        head = prefix.strip()
        chunk = head[:1] if head else ""
    if not chunk:
        return "asset"
    return _safe_asset_keyword(chunk)


def _scene_material_dir(template_relpath: str, scene_index: int) -> Path:
    rel = template_relpath.strip().replace("\\", "/")
    if not rel or ".." in rel.split("/") or rel.startswith("/"):
        raise HTTPException(status_code=400, detail="非法模版路径")
    stem = Path(rel).stem
    if not stem:
        raise HTTPException(status_code=400, detail="无效的模版名")
    d = (VIDEO_WORK / "material" / stem / f"scene_{scene_index + 1}").resolve()
    root = VIDEO_WORK.resolve()
    if not _within_dir(d, root):
        raise HTTPException(status_code=400, detail="素材目录越界")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _unique_dest(dir_path: Path, base: str, ext: str) -> Path:
    ext = ext if ext.startswith(".") else f".{ext}"
    candidate = dir_path / f"{base}{ext}"
    if not candidate.exists():
        return candidate
    for n in range(2, 10000):
        alt = dir_path / f"{base}_{n}{ext}"
        if not alt.exists():
            return alt
    raise HTTPException(status_code=500, detail="无法生成唯一文件名")


def _minimax_poll_video_until_file(api_key: str, base: str, task_id: str) -> str:
    headers = {"Authorization": f"Bearer {api_key}"}
    deadline = time.monotonic() + float(
        os.environ.get("MINIMAX_VIDEO_POLL_MAX_SEC", "600")
    )
    interval = float(os.environ.get("MINIMAX_VIDEO_POLL_INTERVAL", "8"))
    while time.monotonic() < deadline:
        r = _http_json(
            "GET",
            f"{base}/v1/query/video_generation",
            headers=headers,
            params={"task_id": str(task_id)},
            timeout=90.0,
        )
        _minimax_raise_if_error(r, "MiniMax 查询任务")
        st = str(r.get("status", "")).strip()
        if st in ("Success", "success"):
            fid = r.get("file_id")
            if fid is None:
                raise HTTPException(status_code=502, detail="MiniMax 成功但未返回 file_id")
            return str(fid)
        if st in ("Fail", "failed", "Failed"):
            br = r.get("base_resp") if isinstance(r.get("base_resp"), dict) else {}
            msg = str(br.get("status_msg", "") or r.get("error_message", "") or "视频生成失败")
            raise HTTPException(status_code=400, detail=msg)
        time.sleep(max(3.0, interval))
    raise HTTPException(status_code=504, detail="视频生成超时，请稍后到 MiniMax 控制台查看任务状态")


class MinimaxImageGenReq(BaseModel):
    template_path: str = Field(description="相对 video-work 的模版路径，如 scene/foo.json5")
    scene_index: int = Field(ge=0)
    keyword: str | None = None
    model: str = "image-01"
    prompt: str = Field(min_length=1, max_length=1500)
    aspect_ratio: str | None = None
    width: int | None = Field(default=None, ge=512, le=2048)
    height: int | None = Field(default=None, ge=512, le=2048)
    response_format: str = "url"
    n: int = Field(default=1, ge=1, le=9)
    seed: int | None = None
    prompt_optimizer: bool = False
    aigc_watermark: bool = False
    style_type: str | None = None
    style_weight: float | None = Field(default=None, gt=0, le=1)
    subject_reference_image_file: str | None = Field(
        default=None,
        max_length=25_000_000,
        description=(
            "图生图：参考图，公网 URL 或 data:image/...;base64,...；"
            "写入 subject_reference[{type: character, image_file: ...}]"
        ),
    )

    @field_validator("subject_reference_image_file", mode="before")
    @classmethod
    def _norm_subject_ref_image(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s if s else None

    @field_validator("keyword", mode="before")
    @classmethod
    def _norm_image_keyword(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        return s[:200]


class MinimaxVideoGenReq(BaseModel):
    template_path: str
    scene_index: int = Field(ge=0)
    keyword: str | None = None
    model: str
    prompt: str = Field(min_length=1, max_length=2000)
    prompt_optimizer: bool = True
    fast_pretreatment: bool = False
    duration: int = Field(default=6, ge=1, le=60)
    resolution: str | None = None
    callback_url: str | None = None
    aigc_watermark: bool = False

    @field_validator("keyword", mode="before")
    @classmethod
    def _norm_video_keyword(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        return s[:200]

    @field_validator("template_path", mode="before")
    @classmethod
    def _strip_template_path(cls, v: object) -> str:
        return str(v or "").strip()

    @field_validator("resolution", "callback_url", mode="before")
    @classmethod
    def _empty_str_to_none(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s if s else None


def _minimax_text_model_default() -> str:
    raw = os.environ.get("MINIMAX_TEXT_MODEL", "").strip()
    if raw:
        return raw
    ev = (_read_minimax_env_value("MINIMAX_TEXT_MODEL") or "").strip()
    return ev if ev else "MiniMax-M2.7"


def _minimax_chat_message_content(resp: dict[str, Any]) -> str:
    ch = resp.get("choices")
    if isinstance(ch, list) and ch:
        first = ch[0]
        if isinstance(first, dict):
            msg = first.get("message")
            if isinstance(msg, dict):
                c = msg.get("content")
                if isinstance(c, str):
                    return c
            delta = first.get("delta")
            if isinstance(delta, dict):
                c2 = delta.get("content")
                if isinstance(c2, str):
                    return c2
    return ""


def _strip_llm_markdown_json_fence(raw: str) -> str:
    """提取 ``` / ```json 围栏内正文；无围栏或未成对时用全文再找 {。"""
    s = str(raw or "").strip()
    fm = re.search(r"```(?:json)?\s*", s, re.IGNORECASE)
    if fm:
        body = s[fm.end() :].lstrip()
        end = body.rfind("```")
        if end >= 0:
            body = body[:end]
        stripped = body.strip()
        if stripped:
            return stripped
    return s


def _json_object_slice_respecting_strings(s: str, start: int) -> str | None:
    """
    从 s[start]=='{' 起截取与之匹配的闭括号段，忽略双引号字符串内的 { }。
    朴素深度计数会把字符串里的花括号算进去，导致提前截断或「大括号不匹配」误判。
    """
    if start < 0 or start >= len(s) or s[start] != "{":
        return None
    depth = 0
    i = start
    in_string = False
    quote_escape = False
    n = len(s)
    while i < n:
        c = s[i]
        if in_string:
            if quote_escape:
                quote_escape = False
            elif c == "\\":
                quote_escape = True
            elif c == '"':
                in_string = False
        else:
            if c == '"':
                in_string = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return s[start : i + 1]
        i += 1
    return None


def _parse_json_chunk_with_json5_fallback(chunk: str) -> dict[str, Any]:
    chunk = str(chunk or "").strip()
    if not chunk:
        raise ValueError("JSON 片段为空")
    try:
        o = json.loads(chunk)
    except json.JSONDecodeError as e_json:
        try:
            o = json5.loads(chunk)
        except Exception as e_j5:
            raise ValueError(
                f"{e_json}（json5 亦失败：{e_j5}）"
            ) from e_j5
    if not isinstance(o, dict):
        raise ValueError("根节点须为 JSON 对象")
    return o


def _repair_minimax_scene_suggest_json(chunk: str) -> str:
    """
    修复文本模型常见笔误，避免合法结构却无法 json.loads。
    典型 1：数组元素之间写成 },\"{   → 应为 },{
    典型 2：漏写开大括号 → },\"wrap_phrase\": 应为 {\"wrap_phrase\": （hooks）
    典型 3：hotwords 项之间 },\"phrase\": → {\"phrase\":
    """
    s = str(chunk or "")
    if not s:
        return s
    prev = None
    while prev != s:
        prev = s
        s = re.sub(r'\}\s*,\s*"\s*\{', "},{", s)
        s = re.sub(r"\]\s*,\s*\"\s*\[", "],[", s)
        s = re.sub(r'\}\s*,\s*"wrap_phrase"\s*:', '},{"wrap_phrase":', s)
        s = re.sub(r'\}\s*,\s*"phrase"\s*:', '},{"phrase":', s)
    return s


def _extract_json_object_from_llm(text: str) -> dict[str, Any]:
    s = _strip_llm_markdown_json_fence(text)
    if not s:
        raise ValueError("模型返回内容为空")
    # 须在按花括号截取**之前**修复，否则 `\"{\"` 会被当成字符串起点导致配对失败。
    s = _repair_minimax_scene_suggest_json(s)

    start = s.find("{")
    if start < 0:
        raise ValueError("未找到 JSON 对象起始 {")
    chunk = _json_object_slice_respecting_strings(s, start)
    if chunk is None:
        raise ValueError("JSON 大括号未闭合或字符串内引号未转义导致无法配对")
    chunk2 = _repair_minimax_scene_suggest_json(chunk)
    last_exc: Exception | None = None
    for candidate in (chunk2, chunk):
        try:
            return _parse_json_chunk_with_json5_fallback(candidate)
        except Exception as ex:
            last_exc = ex
    if last_exc is not None:
        raise last_exc
    raise ValueError("JSON 解析失败")


class MinimaxSceneSuggestReq(BaseModel):
    scene_index: int = Field(ge=0, description="当前分镜下标（0-based）")
    current_scene_text: str = Field(
        default="",
        max_length=400_000,
        description="本分镜口播正文（编辑器内原文，可与钩子标记共存）",
    )
    existing_hook_ids: list[str] = Field(default_factory=list)
    existing_hotword_phrases: list[str] = Field(default_factory=list)
    model: str | None = Field(
        default=None,
        description="覆盖 MiniMax 文本模型；默认 MINIMAX_TEXT_MODEL 或 MiniMax-M2.7",
    )


@app.post("/api/minimax/scene-suggest-hooks-hotwords")
@app.post("/api/minimax/scene-suggest-hooks-hotwords/")
def minimax_scene_suggest_hooks_hotwords(
    body: MinimaxSceneSuggestReq,
) -> dict[str, Any]:
    """
    调用 MiniMax 文本 API，对本分镜建议在何处插入钩子标记与 hotwords[] 占位；
    不扫描素材库，仅以 material_hint 文本描述剪辑搭配。
    """
    key = _require_minimax_api_key()
    base = _minimax_api_base()
    model = (
        str(body.model).strip()
        if body.model is not None and str(body.model).strip()
        else _minimax_text_model_default()
    )
    cur = str(body.current_scene_text or "")
    hook_ids_s = ", ".join(
        str(x).strip()
        for x in (body.existing_hook_ids or [])
        if x is not None and str(x).strip()
    ) or "(无)"
    hw_s = ", ".join(
        str(x).strip()
        for x in (body.existing_hotword_phrases or [])
        if x is not None and str(x).strip()
    ) or "(无)"

    system = (
        "你是短视频口播编导助手，只依据「当前镜口播正文」建议在关键位置使用钩子与热词占位。"
        "\n【钩子】在口播中插入整块叠层时段：可同时叠文字、静态图或视频；"
        "图/视频可配置全屏铺满；全屏时还可叠主讲人小口播窗口（编辑器里 narration_pip 等）。"
        "正文里字面量须与成片管线一致：<hook id=\"hook_N\">沟内叠层说明</hook>；id 属性用双引号，且须成对闭合标签，禁止写成自闭合 <hook …/>（否则无法解析）。"
        "编号形态为 hook_1、hook_2…（非 hook_001 等其它写法），"
        "你可在 JSON 里填 suggested_hook_id 作参考，是否与已有列表冲突由编辑器自动顺延为下一个空闲 hook_N。"
        "inner_overlay 只写编导给叠层的**简短建议字面**（非口播正文定稿，勿把须念给观众听的口语原句整块塞进沟或与口播字面逐字雷同的长段）；"
        "可被 TTS/去钩稿念出的正文必须始终在 <hook> 标签**外**，作为 current_scene_text 连续字面存在。"
        "落点**仅允许** insert_before_text 或 insert_after_text：在锚点紧邻前/后插入 `<hook>`，**不得**从口播中删除或替换任何锚点字面；沟里只写叠层要说的短提要。"
        "**禁止** wrap_phrase：该键会把与锚字面等长的正文从口播中删掉，Web Studio 智能分析将直接丢弃含 wrap_phrase 的建议；**禁止**为用钩而把整个口播小节唯一副本只放在沟内。"
        "material_hint **专门**写素材准备、图表类型、版式、动效、字幕样式、色调等剪辑制作提示；可把原先会写在沟内的「图示/标题条/弹窗」类说明**全部用中文分号「；」并入本字段一条字符串**，不要拆开塞沟内。"
        "overlay_segments：与 inner_overlay 同义的**关键信息**分段 string[]（顺序分镜叠层用）；**不要**把 material_hint 里的制作提示拆进 overlay_segments。"
        "**硬性**：只要该钩所锚口播句群里能概括出多条独立要点（多数情况如此），`overlay_segments` **至少包含 2 条**短语，每条不同、来自或紧密概括正文，顺序与口播递进一致；仅在确实无可再拆、单字占位或极短口头禅式锚点时才可为 1 条。"
        "若 `overlay_segments` 至少 2 条、`hooks.<id>` 未写可选 `text`、且该钩为非图视频的纯 drawtext 叠层（无解析到的 video/image/path 素材）：成片会将各段视作**递进集中叠画**（顺序入画、同框保留）；`overlay_stack_preset` 可选用："
        "`stack_fade_center`（默认）、`stack_slide_lower_third`、`stack_pop_highlight`、`stack_paste_cards`、`stack_slide_banner_left`、`stack_minimal_corner`、`stack_kinetic_title`、`stack_soft_upper`；不写 `duration_sec` 时会按字数与预设略拉长叠层总长。"
        "Web Studio 回填时**仅**将 inner_overlay（或 overlay_segments 用「 · 」拼成沟内）写入正文 <hook>…</hook>沟内，**不再**把 material_hint 拼进沟口播；material_hint **只**写入 hooks.<id>.material_hint。"
        "若某条同时需要关键信息与制作提示，必填 inner_overlay（或 overlay_segments）之一，且 material_hint 写全制作侧说明。"
        "【钩子落点二选一，键名与 current_scene_text 连续字面完全一致，均配 occurrence】"
        "（1）insert_before_text — 在该字面**起始位置之前**插入 `<hook id=\"hook_N\">沟内</hook>`，**不误删**邻近口播字；"
        "钩内可与口播字面不同，去钩稿仍为原正文。例：「大家好，我是杨六郎」欲在「杨六郎」前插入沟内「自我介绍视频」，用 insert_before_text:「杨六郎」, occurrence:1。"
        "（2）insert_after_text — 在该字面**结束之后**紧贴插入钩子，同样不误删。"
        "**不要**输出 wrap_phrase；若误写将被前端忽略且该条钩子不会落盘。"
        "每条 hooks 对象**只填其一**（insert_before_text 优先于 insert_after_text）。不要嵌套钩子；钩内避免 < > & \\\\ 与字面量 </hook。"
        "\n【热词】绑定口播中出现的字面子串（字幕时间轴对齐），主要在字幕侧做强调/花式展示；"
        "也可配文图短视频叠层，但语义上以口播字幕加强为主。"
        "phrase 必须与当前镜正文完全一致地出现。"
        "\n你只输出单行根对象的合法 JSON，不要用 Markdown、不要复述规则。"
        "\n硬性要求：所有字符串值内部禁止出现未转义的英文半角双引号 \" ，"
        "需要引号时请用 「」或『』。"
        "\n数组内相邻对象必须用英文逗号连接，写成 },{ ，严禁写成 },\"{ 或多出引号；"
        "hooks 每项必须以 { 开头，禁止省略成 },\"insert_before_text\": 等；hotwords 项禁止省略成 },\"phrase\":。\n"
        "结构（hooks / hotwords 可为 []；kind 仅为小写字符串 text 或 media）："
        '\n{\n'
        '  "summary": "一句中文简述你的剪辑意图",\n'
        '  "hooks": [\n'
        "    {\n"
        '      "insert_before_text": "剩余价值再分配",\n'
        '      "occurrence": 1,\n'
        '      "inner_overlay": "概念卡提要",\n'
        '      "kind": "text",\n'
        '      "material_hint": "竖版人物小窗；标题条；本段叠层用大号字",\n'
        '      "overlay_segments": ["再分配议题", "制度性机遇"]\n'
        "    },\n"
        "    {\n"
        '      "insert_after_text": "杨六郎",\n'
        '      "occurrence": 1,\n'
        '      "inner_overlay": "自我介绍视频",\n'
        '      "kind": "media",\n'
        '      "material_hint": "竖版人物小窗；轻动效"\n'
        "    }\n"
        "  ],\n"
        '  "hotwords": [\n'
        "    {\n"
        '      "phrase": "口播中要强调的原文字串",\n'
        '      "occurrence": 1,\n'
        '      "kind": "media",\n'
        '      "material_hint": "与叠层匹配的素材取向说明",\n'
        '      "duration_sec": 1.2\n'
        "    }\n"
        "  ]\n"
        "}\n"
        "每条 hooks：insert_before_text / insert_after_text 中与正文匹配的锚字面 + occurrence（及热词 phrase）须与 current_scene_text 一致；勿使用 wrap_phrase。\n"
        "【hooks.kind 与 scenes[].hooks.<id> 字段互斥——须遵守，禁止混写】"
        "管线（pipeline_07_render_video / append_scene_hooks_to_visual_bundle）：若能解析到视频/图片路径则走媒体叠层；否则用 FFmpeg drawtext；"
        "展示字默认取自正文 <hook> 沟内，仅在需覆盖沟内字面时才在 hooks.<id> 写可选 text。"
        "kind=text：本钩为纯文案叠层；hooks.<id>**只应含** drawtext 窗口与样式、动效、音效、清场、material_hint 等（如 duration_sec font_size y font font_color border_w box hook_enter hook_exit sfx_*），"
        "**禁止** video image path media_fill_canvas media_size mute_video media_playback_speed low_volume is_mixin_timeline。"
        "不要用「空 media 占位」糊弄 text 钩。"
        "kind=media：本钩为图/视频叠层；hooks.<id>**以** video 或 image（或 path）为核心，可写 media_size、media_fill_canvas、mute_video、low_volume、is_mixin_timeline 等；素材未选时可写 null，但**不要**再写 font_size、font、y、border_w、box、font_color、boxcolor、hooks.text——"
        "制作类说明**只**写 material_hint；叙事关键信息写在 inner_overlay / overlay_segments 并进入正文 <hook>，与 material_hint 分离。"
        "每一条 hooks[] 建议**必须**二择一：kind 为 text 或 media，且 JSON 内字段与之一致。"
        "【可选】管线标准字段回填：每项 hooks / hotwords 除上述编排键外，可额外写与管线、Web Studio 钩子/热词表单一致的键名（含 overlay_segments 等）。"
        "\n钩子 kind=text：duration_sec font_size y font font_color border_w boxcolor boxborderw box "
        "is_clear_before_hotwords is_clear_before_hooks hook_enter hook_exit hook_anim_duration_sec "
        "sfx_enter sfx_exit sfx_enter_gain_db sfx_exit_gain_db sfx_enter_max_duration_sec sfx_exit_max_duration_sec；"
        "音效路径相对于仓库根的相对路径，如 audio/click/xxx.wav，禁止路径段中出现重复的 audio/*/audio/。"
        "\n钩子 kind=media：video image media_fill_canvas media_size is_clear_before_hotwords low_volume mute_video "
        "is_mixin_timeline span_next_scene hook_enter hook_exit sfx_enter sfx_exit（及上述 gain/max）等。\n"
        "\n hotwords[] 仅使用与 hotwords_defaults / 模版一致的正名：如 timing_mode ink_color sfx sfx_gain_db "
        "sfx_max_duration_sec media duration_sec offset_sec emphasis_scale ink_progress …；勿发明别名。\n"
        "\n素材说明仅用 material_hint；不要写 path 占位以外的虚构文件路径除非你确有把握。\n"
        "除约定的 JSON 键名外不要编造字段名。\n"
        "若无需某类建议则用空数组。钩子最多 8 条，热词最多 12 条。"
    )

    user = (
        f"当前分镜下标（从 0 计数）：{body.scene_index}\n"
        f"本分镜已占用的钩子 id：{hook_ids_s}\n"
        f"本分镜已有的热词条目（可避免重复短语）：{hw_s}\n\n"
        "—— 当前分镜正文（钩子锚字面 insert_before_text / insert_after_text、热词 phrase 须严格从此匹配）：——\n"
        f"{cur}\n"
        "\n【附录·钩子 kind 与 hooks.<id> 字段（管线定义摘要，回填须一致）】\n"
        "- 沟内 = 编导叠层提要（**非须念出口的口播正文**）；定稿字面在标签外；**overlay_segments** 与沟里同义提要，能拆则至少 2 条。\n"
        "- kind=text → 仅 drawtext/动效/SFX/material_hint 等；禁止 video/image/media_size/…。\n"
        "- kind=media → 以 video|image 为主；禁止 font_size/font/y/box/text 等纯 drawtext 键；沟内在正文 <hook>。\n"
    )

    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.35,
        "max_completion_tokens": 16384,
    }

    resp = _http_json(
        "POST",
        f"{base}/v1/text/chatcompletion_v2",
        headers={"Authorization": f"Bearer {key}"},
        body=payload,
        timeout=180.0,
    )
    _minimax_raise_if_error(resp, "MiniMax 文生文")
    raw_msg = _minimax_chat_message_content(resp).strip()
    if not raw_msg:
        raise HTTPException(
            status_code=502,
            detail="MiniMax 文本 API 返回空 content",
        )

    try:
        parsed = _extract_json_object_from_llm(raw_msg)
    except Exception as ex:
        raise HTTPException(
            status_code=502,
            detail="无法解析模型 JSON："
            + str(ex)
            + " raw_prefix="
            + raw_msg[:1200].replace("\n", " "),
        ) from ex

    return {
        "model": model,
        "parsed": parsed,
        "raw_content_preview": raw_msg[:800],
    }


@app.post("/api/minimax/image-generate")
@app.post("/api/minimax/image-generate/")
def minimax_image_generate(body: MinimaxImageGenReq) -> dict[str, Any]:
    key = _require_minimax_api_key()
    base = _minimax_api_base()
    h = {"Authorization": f"Bearer {key}"}
    kw_in = (body.keyword or "").strip()
    safe_kw = (
        _safe_asset_keyword(kw_in)
        if kw_in
        else _minimax_save_stem_from_prompt(body.prompt)
    )
    out_dir = _scene_material_dir(body.template_path, body.scene_index)

    payload: dict[str, Any] = {
        "model": body.model,
        "prompt": body.prompt,
        "response_format": body.response_format,
        "n": int(body.n),
        "prompt_optimizer": bool(body.prompt_optimizer),
        "aigc_watermark": bool(body.aigc_watermark),
    }
    ar = (body.aspect_ratio or "").strip()
    if ar:
        payload["aspect_ratio"] = ar
    if body.model == "image-01" and body.width and body.height:
        payload["width"] = int(body.width)
        payload["height"] = int(body.height)
    if body.seed is not None:
        payload["seed"] = int(body.seed)

    st = (body.style_type or "").strip()
    if body.model == "image-01-live" and st:
        sw = float(body.style_weight) if body.style_weight is not None else 0.8
        payload["style"] = {"style_type": st, "style_weight": sw}

    ref_img = (body.subject_reference_image_file or "").strip()
    if ref_img:
        payload["subject_reference"] = [
            {"type": "character", "image_file": ref_img}
        ]

    resp = _http_json(
        "POST",
        f"{base}/v1/image_generation",
        headers=h,
        body=payload,
        timeout=180.0,
    )
    _minimax_raise_if_error(resp)
    data = resp.get("data")
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="MiniMax 文生图响应缺少 data")
    urls = data.get("image_urls")
    b64_list = data.get("image_base64")
    saved_rels: list[str] = []
    if isinstance(urls, list) and urls:
        for idx, u in enumerate(urls):
            if not u or not str(u).strip():
                continue
            suffix = "" if idx == 0 else f"_{idx + 1}"
            fname_base = f"{safe_kw}{suffix}"
            dest = _unique_dest(out_dir, fname_base, ".png")
            binary = _download_url_bytes(str(u).strip())
            dest.write_bytes(binary)
            saved_rels.append(dest.relative_to(VIDEO_WORK.resolve()).as_posix())
    elif isinstance(b64_list, list) and b64_list:
        for idx, b64 in enumerate(b64_list):
            if not b64:
                continue
            suffix = "" if idx == 0 else f"_{idx + 1}"
            fname_base = f"{safe_kw}{suffix}"
            dest = _unique_dest(out_dir, fname_base, ".png")
            raw = base64.b64decode(
                str(b64).split(",", 1)[-1], validate=False
            )
            dest.write_bytes(raw)
            saved_rels.append(dest.relative_to(VIDEO_WORK.resolve()).as_posix())
    else:
        raise HTTPException(status_code=502, detail="MiniMax 未返回图片 URL 或 base64")

    return {
        "saved": saved_rels,
        "dir": out_dir.relative_to(VIDEO_WORK.resolve()).as_posix(),
    }


@app.post("/api/minimax/video-generate")
@app.post("/api/minimax/video-generate/")
def minimax_video_generate(body: MinimaxVideoGenReq) -> dict[str, Any]:
    key = _require_minimax_api_key()
    base = _minimax_api_base()
    h = {"Authorization": f"Bearer {key}"}
    kw_in = (body.keyword or "").strip()
    safe_kw = (
        _safe_asset_keyword(kw_in)
        if kw_in
        else _minimax_save_stem_from_prompt(body.prompt)
    )
    out_dir = _scene_material_dir(body.template_path, body.scene_index)

    payload: dict[str, Any] = {
        "model": body.model,
        "prompt": body.prompt,
        "prompt_optimizer": bool(body.prompt_optimizer),
        "fast_pretreatment": bool(body.fast_pretreatment),
        "duration": int(body.duration),
        "aigc_watermark": bool(body.aigc_watermark),
    }
    res = (body.resolution or "").strip()
    if res:
        payload["resolution"] = res
    cb = (body.callback_url or "").strip()
    if cb:
        payload["callback_url"] = cb

    create = _http_json(
        "POST",
        f"{base}/v1/video_generation",
        headers=h,
        body=payload,
        timeout=120.0,
    )
    _minimax_raise_if_error(create, "MiniMax 视频任务")
    task_id = create.get("task_id")
    if not task_id:
        raise HTTPException(status_code=502, detail="MiniMax 未返回 task_id")

    file_id = _minimax_poll_video_until_file(key, base, str(task_id))
    meta = _http_json(
        "GET",
        f"{base}/v1/files/retrieve",
        headers=h,
        params={"file_id": str(file_id)},
        timeout=60.0,
    )
    _minimax_raise_if_error(meta, "MiniMax 取文件")
    fo = meta.get("file")
    if not isinstance(fo, dict):
        raise HTTPException(status_code=502, detail="MiniMax 取文件响应异常")
    download_url = str(fo.get("download_url", "") or "").strip()
    if not download_url:
        raise HTTPException(status_code=502, detail="MiniMax 未返回 download_url")
    raw_name = str(fo.get("filename", "") or "video.mp4")
    ext = Path(raw_name).suffix.lower() or ".mp4"
    dest = _unique_dest(out_dir, safe_kw, ext)
    dest.write_bytes(_download_url_bytes(download_url))
    rel = dest.relative_to(VIDEO_WORK.resolve()).as_posix()
    return {"saved": [rel], "dir": out_dir.relative_to(VIDEO_WORK.resolve()).as_posix()}


@app.post("/api/infinitetalk/upload")
async def infinitetalk_upload(
    audio: UploadFile = File(..., description="音频文件"),
    face: UploadFile = File(..., description="参考人脸：图片或短视频"),
    align_max_frames: str | None = Form(
        None,
        description="与 max_frame_num 一致：本机按该帧数裁切 16k 单声道 WAV 后再上传 ECS（默认见 INF_UPLOAD_ALIGN_FRAMES）",
    ),
) -> dict[str, Any]:
    audio_ext = _safe_suffix(audio.filename or "")
    face_ext = _safe_suffix(face.filename or "")
    if audio_ext not in INF_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail="音频格式不支持")
    if face_ext not in INF_FACE_EXTS:
        raise HTTPException(status_code=400, detail="参考人脸素材格式不支持（需常见图片或视频）")
    INF_INITETALK_UPLOAD_ROOT.mkdir(parents=True, exist_ok=True)
    upload_id = _new_inf_upload_id()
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
    audio_align_frames: int | None = None
    if ecs_cfg:
        remote_root = str(ecs_cfg.get("remote_root") or "/root/InfiniteTalk").rstrip("/")
        remote_job_dir = _inf_remote_upload_dir(remote_root, upload_id)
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
            align_f = _inf_coerce_align_max_frames(align_max_frames)
            _inf_local_wav_trim_to_aligned_frames(normalized_audio, align_f)
            audio_align_frames = align_f
            payload = {
                "prompt": INFINITETALK_DEFAULT_PROMPT,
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
    out: dict[str, Any] = {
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
    if audio_align_frames is not None:
        out["audio_align_frames"] = audio_align_frames
    return out


@app.delete("/api/infinitetalk/upload/{upload_id}")
def infinitetalk_delete_upload(upload_id: str) -> dict[str, Any]:
    """删除一次上传会话的素材（本地与 ECS 远端）。"""
    d = _resolve_inf_upload_local_optional(upload_id)
    ecs_cfg = _resolve_ecs_cfg_for_ssh()
    if not ecs_cfg:
        raise HTTPException(
            status_code=400,
            detail=(
                "无法建立 ECS SSH：请先点击「连接 ECS」，"
                "或配置 gui/web-studio/ecs.env（含 IP、PSW 等）后再删除。"
            ),
        )
    remote_root = str(ecs_cfg.get("remote_root") or "/root/InfiniteTalk").rstrip("/")
    remote_job_dir = _inf_remote_upload_dir(remote_root, upload_id)

    client = None
    try:
        client = _open_inf_ecs_client(ecs_cfg)
        # 远端清理失败时不删除本地，确保“全清理”语义一致。
        shell_cmd = "rm -rf " + shlex.quote(remote_job_dir)
        stdin, stdout, stderr = client.exec_command(shell_cmd)
        try:
            stdin.close()
        except OSError:
            pass
        out_b = stdout.read()
        err_b = stderr.read()
        code = int(stdout.channel.recv_exit_status())
        if code != 0:
            out_t = out_b.decode("utf-8", errors="replace").strip()
            err_t = err_b.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"远端 rm 退出码 {code}"
                + (f"，stderr: {err_t}" if err_t else "")
                + (f"，stdout: {out_t}" if out_t else "")
            )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"删除 ECS 上传素材失败：{e}",
        ) from e
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass

    deleted_local_dir = ""
    if d and d.is_dir():
        try:
            shutil.rmtree(d)
            deleted_local_dir = d.relative_to(HERE).as_posix()
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"删除本地上传素材失败：{e}") from e

    return {
        "ok": True,
        "upload_id": upload_id.strip(),
        "deleted_local_dir": deleted_local_dir,
        "deleted_remote_dir": remote_job_dir,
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


@app.get("/api/infinitetalk/remote-uploads")
def infinitetalk_remote_uploads() -> dict[str, Any]:
    ecs_cfg = _resolve_ecs_cfg_for_ssh()
    if not ecs_cfg:
        raise HTTPException(status_code=400, detail="请先连接 ECS，或补全 ecs.env 后重试")
    remote_root = str(ecs_cfg.get("remote_root") or "/root/InfiniteTalk").rstrip("/")
    remote_upload_root = _inf_remote_base_dir(remote_root) + "/uploads"

    client = None
    sftp = None
    uploads: list[dict[str, Any]] = []
    try:
        client = _open_inf_ecs_client(ecs_cfg)
        sftp = client.open_sftp()
        try:
            entries = sftp.listdir_attr(remote_upload_root)
        except OSError:
            entries = []
        for ent in entries:
            name = str(getattr(ent, "filename", "") or "").strip()
            if not _valid_inf_upload_id(name):
                continue
            mode = int(getattr(ent, "st_mode", 0))
            if not stat.S_ISDIR(mode):
                continue
            mtime = int(getattr(ent, "st_mtime", 0) or 0)
            uploads.append(
                {
                    "upload_id": name,
                    "remote_dir": remote_upload_root + "/" + name,
                    "mtime": mtime,
                }
            )
        uploads.sort(key=lambda x: (x.get("mtime") or 0, x["upload_id"]), reverse=True)
        return {"uploads": uploads, "remote_upload_root": remote_upload_root}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取 ECS 上传目录失败：{e}") from e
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


@app.get("/api/infinitetalk/remote-processes")
def infinitetalk_remote_processes() -> dict[str, Any]:
    """检查 ECS 上 InfiniteTalk 相关进程与 GPU 占用，供前端渲染前预检。"""
    ecs_cfg = _resolve_ecs_cfg_for_ssh()
    if not ecs_cfg:
        raise HTTPException(status_code=400, detail="请先连接 ECS，或补全 ecs.env 后重试")

    client = None
    try:
        client = _open_inf_ecs_client(ecs_cfg)
        rc_gpu, out_gpu, _ = _inf_ssh_exec_text(
            client,
            "nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits",
            timeout_sec=20,
        )
        rc_apps, out_apps, _ = _inf_ssh_exec_text(
            client,
            "nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv,noheader,nounits",
            timeout_sec=20,
        )
        rc_ps, out_ps, err_ps = _inf_ssh_exec_text(
            client,
            "ps -eo pid,ppid,etimes,%cpu,%mem,cmd --no-headers -ww | "
            "awk '/generate_infinitetalk.py|multitalk\\/bin\\/python/ && $0 !~ /awk/ {print}'",
            timeout_sec=20,
        )

        gpu_overview: list[dict[str, Any]] = []
        if rc_gpu == 0:
            for ln in out_gpu.splitlines():
                s = ln.strip()
                if not s:
                    continue
                parts = [x.strip() for x in s.split(",")]
                if len(parts) < 4:
                    continue
                try:
                    gpu_overview.append(
                        {
                            "name": parts[0],
                            "memory_total_mib": int(parts[1]),
                            "memory_used_mib": int(parts[2]),
                            "utilization_gpu_pct": int(parts[3]),
                        }
                    )
                except ValueError:
                    continue

        gpu_processes: list[dict[str, Any]] = []
        if rc_apps == 0:
            for ln in out_apps.splitlines():
                s = ln.strip()
                if not s:
                    continue
                parts = [x.strip() for x in s.split(",")]
                if len(parts) < 3:
                    continue
                pid_raw = parts[0]
                mem_raw = parts[2].split()[0]
                try:
                    pid = int(pid_raw)
                except ValueError:
                    continue
                mem_mib: int | None = None
                try:
                    mem_mib = int(mem_raw)
                except ValueError:
                    mem_mib = None
                gpu_processes.append(
                    {
                        "pid": pid,
                        "process_name": parts[1],
                        "used_gpu_memory_mib": mem_mib,
                    }
                )

        proc_rows: list[dict[str, Any]] = []
        if rc_ps == 0:
            for ln in out_ps.splitlines():
                s = ln.rstrip()
                if not s:
                    continue
                cols = s.split(None, 5)
                if len(cols) < 6:
                    continue
                pid_s, ppid_s, et_s, cpu_s, mem_s, cmd = cols
                try:
                    proc_rows.append(
                        {
                            "pid": int(pid_s),
                            "ppid": int(ppid_s),
                            "elapsed_sec": int(et_s),
                            "cpu_pct": float(cpu_s),
                            "mem_pct": float(mem_s),
                            "cmd": cmd,
                        }
                    )
                except ValueError:
                    continue

        return {
            "ok": True,
            "gpu_overview": gpu_overview,
            "gpu_processes": gpu_processes,
            "processes": proc_rows,
            "running_count": len(proc_rows),
            "busy": len(proc_rows) > 0,
            "ps_error": "" if rc_ps == 0 else err_ps.strip(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取 ECS 远程进程失败：{e}") from e
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass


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
    return f"scene/.{stem}.pipeline.json"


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
        append(f"[web-studio] studio_debug: 无法解析模版路径 {template_rel!r}")
        return
    if not cfg_path.is_file():
        append(f"[web-studio] studio_debug: 模版不存在，跳过落盘: {template_rel}")
        return
    try:
        raw = cfg_path.read_text(encoding="utf-8")
        cfg = json5.loads(raw)
    except Exception as e:
        append(f"[web-studio] studio_debug: 读模版失败，跳过: {e}")
        return
    if not isinstance(cfg, dict):
        append("[web-studio] studio_debug: 模版根须为对象，跳过")
        return
    on = cfg.get("output_name")
    if on is None or not str(on).strip():
        append("[web-studio] studio_debug: output_name 为空，跳过调试成片落盘")
        return
    src = (video_work / "output" / str(on).strip().replace("\\", "/")).resolve()
    out_root = (video_work / "output").resolve()
    if not _within_dir(src, out_root):
        append("[web-studio] studio_debug: output_name 路径非法，跳过")
        return
    if not src.is_file():
        append(
            f"[web-studio] studio_debug: 主成片不存在（可能渲染未写出），跳过: "
            f"{src.relative_to(video_work)}"
        )
        return
    dst = _studio_debug_clip_dst(video_work, str(on).strip(), scene_index)
    if dst is None:
        append("[web-studio] studio_debug: 无法计算调试成片路径，跳过")
        return
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        append(
            f"[web-studio] studio_debug: 已保存调试分镜成片 "
            f"{dst.relative_to(video_work).as_posix()}"
        )
    except OSError as e:
        append(f"[web-studio] studio_debug: 复制失败: {e}")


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
        env.setdefault("PYTHONUNBUFFERED", "1")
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
        append(f"[web-studio] 异常: {e}")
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


def _valid_inf_upload_id(uid: str) -> bool:
    """上传目录名单段：兼容历史 UUID 与当前「日期时间」命名。"""
    if not uid or len(uid) > 160 or ".." in uid or uid.startswith("."):
        return False
    if "/" in uid or "\\" in uid:
        return False
    return bool(re.match(r"^[A-Za-z0-9_.-]+$", uid))


def _new_inf_upload_id() -> str:
    """本地与 ECS 共用目录名：YYYY-MM-DD_HH-MM-SS-mmm，同毫秒冲突时追加短随机串。"""
    root = INF_INITETALK_UPLOAD_ROOT
    root.mkdir(parents=True, exist_ok=True)
    for attempt in range(64):
        now = datetime.now()
        base = f"{now:%Y-%m-%d_%H-%M-%S}-{now.microsecond // 1000:03d}"
        uid = base if attempt == 0 else f"{base}_{uuid.uuid4().hex[:8]}"
        if not (root / uid).exists():
            return uid
    return f"{datetime.now():%Y-%m-%d_%H-%M-%S}-{uuid.uuid4().hex}"


def _resolve_inf_upload(upload_id: str) -> Path:
    uid = upload_id.strip()
    if not _valid_inf_upload_id(uid):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    d = (INF_INITETALK_UPLOAD_ROOT / uid).resolve()
    if not _within_dir(d, INF_INITETALK_UPLOAD_ROOT):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    if not d.is_dir():
        raise HTTPException(status_code=404, detail="上传会话不存在")
    return d


def _resolve_inf_upload_local_optional(upload_id: str) -> Path | None:
    uid = upload_id.strip()
    if not _valid_inf_upload_id(uid):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    d = (INF_INITETALK_UPLOAD_ROOT / uid).resolve()
    if not _within_dir(d, INF_INITETALK_UPLOAD_ROOT):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    return d if d.is_dir() else None


def _read_inf_ecs_env_kv() -> dict[str, str]:
    data: dict[str, str] = {}
    if not INF_ECS_ENV_PATH.is_file():
        return data
    for raw in INF_ECS_ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:].strip()
            if not line or "=" not in line:
                continue
        k, v = line.split("=", 1)
        key = k.strip().upper()
        val = v.strip()
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        data[key] = val
    return data


def _load_inf_ecs_env_cfg() -> dict[str, Any]:
    if not INF_ECS_ENV_PATH.is_file():
        raise HTTPException(
            status_code=400,
            detail=f"未找到 ECS 配置文件：{INF_ECS_ENV_PATH}",
        )
    data = _read_inf_ecs_env_kv()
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
    remote_conda_init = (
        data.get("REMOTE_CONDA_INIT", "$HOME/miniconda3/etc/profile.d/conda.sh").strip()
        or "$HOME/miniconda3/etc/profile.d/conda.sh"
    )
    remote_conda_env = data.get("REMOTE_CONDA_ENV", "multitalk").strip() or "multitalk"
    alibaba_access_key_id = data.get("ALIBABA_ACCESS_KEY_ID", "").strip()
    alibaba_access_key_secret = data.get("ALIBABA_ACCESS_KEY_SECRET", "").strip()
    alibaba_region_id = data.get("ALIBABA_REGION_ID", "").strip()
    alibaba_instance_id = data.get("ALIBABA_INSTANCE_ID", "").strip()
    feishu_id = data.get("FEISHU_ID", "").strip()
    openclaw_profile = data.get("OPENCLAW_PROFILE", "").strip()
    openclaw_feishu_account = data.get("OPENCLAW_FEISHU_ACCOUNT", "").strip()
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "key_path": key_path,
        "remote_root": remote_root.rstrip("/"),
        "remote_python": remote_python,
        "remote_conda_init": remote_conda_init,
        "remote_conda_env": remote_conda_env,
        "alibaba_access_key_id": alibaba_access_key_id,
        "alibaba_access_key_secret": alibaba_access_key_secret,
        "alibaba_region_id": alibaba_region_id,
        "alibaba_instance_id": alibaba_instance_id,
        "feishu_id": feishu_id,
        "openclaw_profile": openclaw_profile,
        "openclaw_feishu_account": openclaw_feishu_account,
    }


def _resolve_ecs_cfg_for_ssh() -> dict[str, Any] | None:
    """SSH 用 ECS 配置：优先已「连接 ECS」写入内存的会话，否则尝试读取 ecs.env。"""
    with _inf_ecs_lock:
        if _inf_ecs_cfg:
            return dict(_inf_ecs_cfg)
    if not INF_ECS_ENV_PATH.is_file():
        return None
    try:
        return dict(_load_inf_ecs_env_cfg())
    except HTTPException:
        return None


def _resolve_ecs_cfg_for_power() -> dict[str, Any]:
    with _inf_ecs_lock:
        if _inf_ecs_cfg:
            cfg = dict(_inf_ecs_cfg)
            ak = str(cfg.get("alibaba_access_key_id") or "").strip()
            sk = str(cfg.get("alibaba_access_key_secret") or "").strip()
            rg = str(cfg.get("alibaba_region_id") or "").strip()
            iid = str(cfg.get("alibaba_instance_id") or "").strip()
            if ak and sk and rg and iid:
                return cfg
    cfg = dict(_load_inf_ecs_env_cfg())
    ak = str(cfg.get("alibaba_access_key_id") or "").strip()
    sk = str(cfg.get("alibaba_access_key_secret") or "").strip()
    rg = str(cfg.get("alibaba_region_id") or "").strip()
    iid = str(cfg.get("alibaba_instance_id") or "").strip()
    if not (ak and sk and rg and iid):
        raise HTTPException(
            status_code=400,
            detail=(
                "ecs.env 缺少 ECS 开关机必填项：ALIBABA_ACCESS_KEY_ID、"
                "ALIBABA_ACCESS_KEY_SECRET、ALIBABA_REGION_ID、ALIBABA_INSTANCE_ID"
            ),
        )
    return cfg


def _open_aliyun_ecs_client(cfg: dict[str, Any]):
    try:
        from aliyunsdkcore.client import AcsClient  # type: ignore
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=(
                "缺少阿里云 ECS SDK，请先安装："
                "pip install aliyun-python-sdk-core aliyun-python-sdk-ecs"
            ),
        ) from e
    return AcsClient(
        str(cfg.get("alibaba_access_key_id") or "").strip(),
        str(cfg.get("alibaba_access_key_secret") or "").strip(),
        str(cfg.get("alibaba_region_id") or "").strip(),
    )


def _aliyun_describe_instance_status(cfg: dict[str, Any]) -> dict[str, Any]:
    try:
        from aliyunsdkecs.request.v20140526.DescribeInstanceStatusRequest import (  # type: ignore
            DescribeInstanceStatusRequest,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=(
                "缺少阿里云 ECS SDK，请先安装："
                "pip install aliyun-python-sdk-core aliyun-python-sdk-ecs"
            ),
        ) from e
    client = _open_aliyun_ecs_client(cfg)
    req = DescribeInstanceStatusRequest()
    req.set_accept_format("json")
    iid = str(cfg.get("alibaba_instance_id") or "").strip()
    # aliyun-python-sdk-ecs: DescribeInstanceStatus 使用 InstanceIds（JSON 数组字符串）
    req.add_query_param("InstanceIds", json.dumps([iid], ensure_ascii=False))
    raw = client.do_action_with_exception(req)
    if isinstance(raw, bytes):
        raw_text = raw.decode("utf-8", errors="replace")
    else:
        raw_text = str(raw or "")
    data = json.loads(raw_text)
    statuses = (
        data.get("InstanceStatuses", {})
        .get("InstanceStatus", [])
        if isinstance(data, dict)
        else []
    )
    status = "Unknown"
    if isinstance(statuses, list) and statuses:
        first = statuses[0] if isinstance(statuses[0], dict) else {}
        status = str(first.get("Status") or "Unknown")
    return {
        "configured": True,
        "region_id": str(cfg.get("alibaba_region_id") or "").strip(),
        "instance_id": str(cfg.get("alibaba_instance_id") or "").strip(),
        "status": status,
    }


@app.get("/api/infinitetalk/ecs-power")
def infinitetalk_ecs_power_state() -> dict[str, Any]:
    cfg = _resolve_ecs_cfg_for_power()
    try:
        return _aliyun_describe_instance_status(cfg)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取 ECS 电源状态失败：{e}") from e


@app.post("/api/infinitetalk/ecs-power/start")
def infinitetalk_ecs_power_start() -> dict[str, Any]:
    cfg = _resolve_ecs_cfg_for_power()
    try:
        from aliyunsdkecs.request.v20140526.StartInstanceRequest import (  # type: ignore
            StartInstanceRequest,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=(
                "缺少阿里云 ECS SDK，请先安装："
                "pip install aliyun-python-sdk-core aliyun-python-sdk-ecs"
            ),
        ) from e
    try:
        client = _open_aliyun_ecs_client(cfg)
        req = StartInstanceRequest()
        req.set_accept_format("json")
        req.set_InstanceId(str(cfg.get("alibaba_instance_id") or "").strip())
        client.do_action_with_exception(req)
        st = _aliyun_describe_instance_status(cfg)
        st["ok"] = True
        st["action"] = "start"
        return st
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ECS 开机失败：{e}") from e


@app.post("/api/infinitetalk/ecs-power/stop")
def infinitetalk_ecs_power_stop(
    force: bool = Query(False, description="是否强制关机"),
    stopped_mode: str = Query(
        "StopCharging",
        description="停机模式：StopCharging（节省停机）或 KeepCharging（普通停机）",
    ),
) -> dict[str, Any]:
    cfg = _resolve_ecs_cfg_for_power()
    try:
        from aliyunsdkecs.request.v20140526.StopInstanceRequest import (  # type: ignore
            StopInstanceRequest,
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=(
                "缺少阿里云 ECS SDK，请先安装："
                "pip install aliyun-python-sdk-core aliyun-python-sdk-ecs"
            ),
        ) from e
    try:
        client = _open_aliyun_ecs_client(cfg)
        req = StopInstanceRequest()
        req.set_accept_format("json")
        req.set_InstanceId(str(cfg.get("alibaba_instance_id") or "").strip())
        mode_raw = str(stopped_mode or "StopCharging").strip()
        mode_lc = mode_raw.lower()
        if mode_lc in {"stopcharging", "saving", "economy", "eco"}:
            mode = "StopCharging"
        elif mode_lc in {"keepcharging", "normal", "standard"}:
            mode = "KeepCharging"
        else:
            raise HTTPException(
                status_code=400,
                detail="stopped_mode 仅支持 StopCharging 或 KeepCharging",
            )
        if hasattr(req, "set_StoppedMode"):
            req.set_StoppedMode(mode)
        else:
            # 兼容旧版 aliyun SDK：直接写 query 参数
            req.add_query_param("StoppedMode", mode)
        if force:
            req.set_ForceStop(True)
        client.do_action_with_exception(req)
        st = _aliyun_describe_instance_status(cfg)
        st["ok"] = True
        st["action"] = "stop"
        st["force"] = bool(force)
        st["stopped_mode"] = mode
        return st
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ECS 关机失败：{e}") from e


def _inf_remote_base_dir(remote_root: str) -> str:
    """ECS 上 Web Studio 同步目录（与本地 gui/web-studio 对应；在 InfiniteTalk 根下单独一层）。"""
    return remote_root.rstrip("/") + "/web-studio"


def _inf_remote_upload_dir(remote_root: str, upload_id: str) -> str:
    return _inf_remote_base_dir(remote_root) + "/uploads/" + upload_id.strip()


def _inf_remote_output_stem(remote_root: str, job_id: str) -> str:
    return _inf_remote_base_dir(remote_root) + "/outputs/infinitetalk_" + job_id.strip()


def _inf_wrap_with_conda_env(cfg: dict[str, Any], argv: list[str]) -> str:
    """按 render.cli.sh 方式：进入目录 + source conda + activate env + 执行命令。"""
    remote_root = str(cfg.get("remote_root") or "/root/InfiniteTalk").rstrip("/")
    conda_init = str(cfg.get("remote_conda_init") or "$HOME/miniconda3/etc/profile.d/conda.sh").strip()
    conda_env = str(cfg.get("remote_conda_env") or "multitalk").strip() or "multitalk"
    cmd = " ".join(shlex.quote(x) for x in argv)
    script = (
        "set -e; "
        + "cd "
        + shlex.quote(remote_root)
        + "; "
        + "CONDA_INIT="
        + json.dumps(conda_init)
        + "; "
        + 'if [ -f "$CONDA_INIT" ]; then source "$CONDA_INIT"; '
        + 'elif [ -f "$HOME/miniconda3/etc/profile.d/conda.sh" ]; then source "$HOME/miniconda3/etc/profile.d/conda.sh"; '
        + 'elif [ -f "$HOME/anaconda3/etc/profile.d/conda.sh" ]; then source "$HOME/anaconda3/etc/profile.d/conda.sh"; '
        + 'elif command -v conda >/dev/null 2>&1; then eval "$(conda shell.bash hook)"; '
        + 'else echo "[infinitetalk] 未找到 conda.sh，请在 ecs.env 配置 REMOTE_CONDA_INIT"; exit 127; fi; '
        + "conda activate "
        + shlex.quote(conda_env)
        + "; "
        + "export PYTHONUNBUFFERED=1; "
        + cmd
    )
    return "bash -lc " + shlex.quote(script)


def _inf_default_upload_align_frames() -> int:
    raw = os.environ.get("INF_UPLOAD_ALIGN_FRAMES", "81").strip()
    try:
        n = int(raw, 10)
    except ValueError:
        n = 81
    return _inf_align_multitalk_frame_num(n)


def _inf_coerce_align_max_frames(raw: str | None) -> int:
    """上传时按「最大帧数」把本地 WAV 裁到与 16fps 网格一致的采样数（不依赖 ECS ffmpeg）。"""
    if raw is None or not str(raw).strip():
        return _inf_default_upload_align_frames()
    try:
        n = int(str(raw).strip(), 10)
    except ValueError:
        return _inf_default_upload_align_frames()
    return _inf_align_multitalk_frame_num(n)


def _inf_local_wav_trim_to_aligned_frames(wav_path: Path, align_frames: int) -> None:
    """本机：16kHz 单声道 WAV 裁到恰好 align_frames/16fps 对应采样数（align_frames 须满足 multitalk 4n+1）。"""
    align_frames = _inf_align_multitalk_frame_num(int(align_frames))
    samples = align_frames * (16000 // 16)
    if samples < 1:
        return
    tmp = wav_path.with_suffix(".align_tmp.wav")
    ff = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(wav_path),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-frames:a",
            str(samples),
            str(tmp),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if ff.returncode != 0 or not tmp.is_file():
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise RuntimeError("音频按帧网格裁切失败（本机 ffmpeg）")
    tmp.replace(wav_path)


def _inf_align_infinitetalk_body_frames(
    body: InfiniteTalkRenderBody, append: Callable[[str], None]
) -> None:
    """仅调整请求体中的帧参数（不在 ECS 上改文件）；须满足 multitalk frame_num ≡ 1 (mod 4)。"""
    orig_max, orig_fn = int(body.max_frame_num), int(body.frame_num)
    max_f = _inf_align_multitalk_frame_num(orig_max)
    fn = _inf_align_multitalk_frame_num(min(orig_fn, max_f))
    if fn > max_f:
        fn = max_f
    if max_f != orig_max or fn != orig_fn:
        append(
            "[infinitetalk] 帧数已按 multitalk 规则对齐为 4n+1："
            f"max_frame_num {orig_max}->{max_f}，frame_num {orig_fn}->{fn}"
        )
    body.max_frame_num = max_f
    body.frame_num = fn


def _require_paramiko():
    try:
        import paramiko  # type: ignore
    except Exception as e:  # pragma: no cover
        raise HTTPException(
            status_code=500,
            detail="缺少 paramiko 依赖，请在 gui/web-studio 所用 Python 环境执行: pip install paramiko",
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


def _inf_remote_job_running_for_upload(
    ecs_cfg: dict[str, Any], upload_id: str
) -> bool | None:
    """核验 ECS 上是否仍有该 upload_id 对应的 InfiniteTalk 运行进程。

    返回：
    - True: 远端仍在运行
    - False: 远端未运行
    - None: 远端核验失败（网络/SSH/命令异常）
    """
    client = None
    try:
        client = _open_inf_ecs_client(ecs_cfg)
        # upload_id 已由 _valid_inf_upload_id 校验，仅含安全字符；这里仍用 shlex.quote 做防护。
        token = shlex.quote(str(upload_id).strip())
        cmd = (
            "ps -eo pid,args --no-headers -ww | "
            "grep -F -- 'generate_infinitetalk.py' | "
            f"grep -F -- {token} | "
            "grep -v grep"
        )
        rc, out, _ = _inf_ssh_exec_text(client, cmd, timeout_sec=12)
        if rc == 0 and out.strip():
            return True
        return False
    except Exception:
        return None
    finally:
        try:
            if client:
                client.close()
        except Exception:
            pass


def _inf_ssh_exec_text(client, cmd: str, timeout_sec: int = 25) -> tuple[int, str, str]:
    """在 ECS 上执行命令并返回 (exit_code, stdout, stderr)。"""
    stdin, stdout, stderr = client.exec_command(cmd, timeout=timeout_sec)
    try:
        stdin.close()
    except OSError:
        pass
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    code = int(stdout.channel.recv_exit_status())
    return code, out, err


def _inf_text_snippet(text: str, max_chars: int = 900) -> str:
    s = (text or "").strip()
    if len(s) <= max_chars:
        return s
    return s[:max_chars] + "...(truncated)"


def _inf_collect_remote_failure_diagnostics(
    client,
    upload_id: str,
    remote_job_dir: str | None,
    append: Callable[[str], None],
) -> None:
    """失败时采集远端关键信息，帮助区分 OOM / 进程崩溃 / 通道异常。"""
    try:
        token = shlex.quote(str(upload_id).strip())
        checks: list[tuple[str, str]] = [
            (
                "nvidia-smi(gpu)",
                "nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv,noheader,nounits",
            ),
            (
                "nvidia-smi(compute-apps)",
                "nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv,noheader,nounits",
            ),
            (
                "ps(upload_id)",
                "ps -eo pid,ppid,etimes,%cpu,%mem,args --no-headers -ww | "
                "grep -F -- 'generate_infinitetalk.py' | "
                f"grep -F -- {token} | grep -v grep",
            ),
            (
                "dmesg(oom-tail)",
                "dmesg -T 2>/dev/null | grep -Ei 'out of memory|oom-killer|killed process' | tail -n 40",
            ),
        ]
        if remote_job_dir:
            rdir = shlex.quote(remote_job_dir)
            checks.append(
                (
                    "jobdir(ls-tail)",
                    f"ls -lht {rdir} 2>/dev/null | head -n 20",
                )
            )
        append("[infinitetalk] 失败诊断：开始采集远端状态快照 …")
        for name, cmd in checks:
            try:
                rc, out, err = _inf_ssh_exec_text(client, cmd, timeout_sec=12)
                body = _inf_text_snippet(out or err or "(empty)")
                append(f"[infinitetalk] 诊断 {name} rc={rc}: {body}")
            except Exception as e:
                append(f"[infinitetalk] 诊断 {name} 采集失败: {e}")
    except Exception as e:
        append(f"[infinitetalk] 失败诊断流程异常: {e}")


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
    upload_dir: Path | None,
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
    _write_inf_job_meta(
        job_id,
        {
            "job_id": job_id,
            "kind": "infinitetalk",
            "remote": True,
            "status": "running",
            "exit_code": None,
            "result_path": str(result_local),
            "result_name": result_local.name,
            "started_at": started_at,
            "updated_at": started_at,
        },
    )

    def append(line: str) -> None:
        with _jobs_lock:
            log.append(line)
            now = time.time()
            if job_id in _jobs:
                _jobs[job_id]["updated_at"] = now
            if len(log) > 8000:
                del log[:4000]
        try:
            _append_inf_job_log(job_id, line)
        except Exception:
            pass

    client = None
    sftp = None
    code = -1
    upload_id = ""
    remote_job_dir: str | None = None
    try:
        upload_id = body.upload_id.strip()
        if not _valid_inf_upload_id(upload_id):
            raise RuntimeError("upload_id 非法")
        prompt = (body.prompt or INFINITETALK_DEFAULT_PROMPT).strip() or INFINITETALK_DEFAULT_PROMPT

        append("[infinitetalk] 连接 ECS …")
        client = _open_inf_ecs_client(ecs_cfg)
        sftp = client.open_sftp()
        remote_root = str(ecs_cfg["remote_root"]).rstrip("/")
        remote_job_dir = _inf_remote_upload_dir(remote_root, upload_id)
        remote_input_json = f"{remote_job_dir}/input.json"

        if upload_dir and upload_dir.is_dir():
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
            _inf_align_infinitetalk_body_frames(body, append)
            _inf_local_wav_trim_to_aligned_frames(normalized_audio, body.max_frame_num)
            append(
                "[infinitetalk] 已在本机按 max_frame_num="
                + str(body.max_frame_num)
                + " 裁切 audio_input.wav 后再同步 ECS（不在远端 ffmpeg）"
            )
            _sftp_mkdir_p(sftp, remote_job_dir)
            append("[infinitetalk] 上传素材到 ECS …")
            remote_face = f"{remote_job_dir}/face{face.suffix.lower()}"
            remote_audio = f"{remote_job_dir}/audio_input.wav"
            payload = {
                "prompt": prompt,
                "cond_video": remote_face,
                "cond_audio": {"person1": remote_audio},
            }
            input_json = upload_dir / "input.remote.json"
            input_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            sftp.put(str(face), remote_face)
            sftp.put(str(normalized_audio), remote_audio)
            sftp.put(str(input_json), remote_input_json)
        else:
            append(f"[infinitetalk] 复用 ECS 已上传素材目录：{remote_job_dir}")
            try:
                names = list(sftp.listdir(remote_job_dir))
            except OSError as e:
                raise RuntimeError(f"ECS 上传目录不存在或不可读：{remote_job_dir} ({e})") from e
            face_name = next((n for n in sorted(names) if n.startswith("face.")), "")
            if not face_name:
                raise RuntimeError("ECS 上传目录缺少 face.* 素材")
            if "audio_input.wav" in names:
                audio_name = "audio_input.wav"
            else:
                audio_name = next((n for n in sorted(names) if n.startswith("audio.")), "")
            if not audio_name:
                raise RuntimeError("ECS 上传目录缺少 audio_input.wav 或 audio.* 素材")
            remote_face = f"{remote_job_dir}/{face_name}"
            remote_audio = f"{remote_job_dir}/{audio_name}"
            payload = {
                "prompt": prompt,
                "cond_video": remote_face,
                "cond_audio": {"person1": remote_audio},
            }
            with sftp.open(remote_input_json, "w") as wf:
                wf.write(json.dumps(payload, ensure_ascii=False, indent=2))
            append(
                "[infinitetalk] 复用远端素材：未在本机重编码音频；"
                "请确认远端 WAV 已按当前 max_frame_num（16fps 网格）对齐，否则请重新走本地上传。"
            )
            _inf_align_infinitetalk_body_frames(body, append)

        # ECS 成片名与素材目录（upload_id）对应，便于直接定位。
        remote_output_stem = _inf_remote_output_stem(remote_root, upload_id)
        append(f"[infinitetalk] 远端上传目录: {remote_job_dir}")
        append(f"[infinitetalk] 远端输出前缀: {remote_output_stem}")
        remote_outputs_dir = _inf_remote_base_dir(remote_root) + "/outputs"
        _sftp_mkdir_p(sftp, remote_outputs_dir)
        append(f"[infinitetalk] 已创建远端输出目录（若不存在）: {remote_outputs_dir}")
        cmd = [
            str(ecs_cfg["remote_python"]),
            "-u",
            "generate_infinitetalk.py",
            "--task",
            "infinitetalk-14B",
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
            "--frame_num",
            str(body.frame_num),
            "--max_frame_num",
            str(body.max_frame_num),
            "--num_persistent_param_in_dit",
            str(body.num_persistent_param_in_dit),
            "--save_file",
            remote_output_stem,
            *_build_inf_args_extra(body),
        ]
        shell_cmd = _inf_wrap_with_conda_env(ecs_cfg, cmd)
        append("[infinitetalk] ECS 开始渲染 …")
        _, stdout, stderr = client.exec_command(shell_cmd, get_pty=True)
        chan = stdout.channel
        out_buf = ""
        err_buf = ""
        last_byte_at = time.time()
        last_remote_line_at = time.time()
        last_heartbeat_at = time.time()
        last_stale_check_at = 0.0
        stale_miss_count = 0
        remote_stale_abort = False

        def _emit_complete_lines(buf: str) -> str:
            nonlocal last_remote_line_at
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                append(line.replace("\r", ""))
                last_remote_line_at = time.time()
            return buf

        def _emit_tail(buf: str) -> None:
            nonlocal last_remote_line_at
            tail = buf.strip()
            if tail:
                append(tail.replace("\r", ""))
                last_remote_line_at = time.time()

        while True:
            had_bytes = False
            if chan.recv_ready():
                chunk = chan.recv(65536).decode("utf-8", errors="replace")
                if chunk:
                    had_bytes = True
                    last_byte_at = time.time()
                    out_buf = _emit_complete_lines(out_buf + chunk)
            if chan.recv_stderr_ready():
                chunk = chan.recv_stderr(65536).decode("utf-8", errors="replace")
                if chunk:
                    had_bytes = True
                    last_byte_at = time.time()
                    err_buf = _emit_complete_lines(err_buf + chunk)
            if chan.exit_status_ready():
                if chan.recv_ready():
                    chunk = chan.recv(65536).decode("utf-8", errors="replace")
                    if chunk:
                        had_bytes = True
                        last_byte_at = time.time()
                        out_buf += chunk
                if chan.recv_stderr_ready():
                    chunk = chan.recv_stderr(65536).decode("utf-8", errors="replace")
                    if chunk:
                        had_bytes = True
                        last_byte_at = time.time()
                        err_buf += chunk
                out_buf = _emit_complete_lines(out_buf)
                err_buf = _emit_complete_lines(err_buf)
                _emit_tail(out_buf)
                _emit_tail(err_buf)
                out_buf = ""
                err_buf = ""
                break
            now = time.time()
            if had_bytes:
                last_heartbeat_at = now
            elif now - last_heartbeat_at >= 15:
                elapsed = int(now - started_at)
                quiet_b = int(now - last_byte_at)
                quiet_l = int(now - last_remote_line_at)
                hint = (
                    f"任务已运行 {elapsed}s；已 {quiet_b}s 未收到远端字节、{quiet_l}s 无新日志行。"
                    "长时间只有「无字节」多为推理卡住或 SSH 异常；"
                    "若有字节但无新行，多为进度在同一行刷新。"
                )
                append("[infinitetalk] 等待远端输出中… " + hint)
                last_heartbeat_at = now
                # 熔断：长时间无字节时，主动核验 ECS 上该 upload_id 是否仍有渲染进程。
                # 连续多次确认“已无进程”则结束本地等待，避免 SSH 通道异常导致无限卡住。
                if quiet_b >= 300 and now - last_stale_check_at >= 60:
                    last_stale_check_at = now
                    remote_alive = _inf_remote_job_running_for_upload(ecs_cfg, upload_id)
                    if remote_alive is False:
                        stale_miss_count += 1
                        append(
                            "[infinitetalk] 远端存活核验：未发现该 upload_id 运行进程 "
                            f"({stale_miss_count}/3)"
                        )
                        if stale_miss_count >= 3:
                            append(
                                "[infinitetalk] 连续 3 次核验远端已无进程，判定 SSH 通道/状态已陈旧；"
                                "将结束当前任务并标记 exit_code=-3（remote_channel_stale）"
                            )
                            remote_stale_abort = True
                            break
                    elif remote_alive is True:
                        if stale_miss_count > 0:
                            append("[infinitetalk] 远端存活核验：检测到进程仍在运行，重置熔断计数")
                        stale_miss_count = 0
                    else:
                        append("[infinitetalk] 远端存活核验失败（网络/SSH 异常），本轮不计入熔断")
            time.sleep(0.1)
        if remote_stale_abort:
            code = -3
        else:
            code = chan.recv_exit_status()
        append(f"[infinitetalk] 远端 shell 退出码: {code}")
        if code != 0:
            append(
                "[infinitetalk] 渲染失败（非零退出码）。"
                f"远端成片路径（若已生成）: {remote_output_stem}.mp4"
            )
            _inf_collect_remote_failure_diagnostics(client, upload_id, remote_job_dir, append)
        if code == 0:
            remote_result = remote_output_stem + ".mp4"
            append("[infinitetalk] 下载成片到本地缓存 …")
            sftp.get(remote_result, str(result_local))
            if result_local.is_file():
                append(f"[infinitetalk] 成片已就绪：{result_local.name}")
                _notify_inf_render_done_via_openclaw(upload_id, result_local, append)
            else:
                append("[infinitetalk] 远端返回成功，但本地成片未找到")
    except Exception as e:
        append(f"[infinitetalk] 异常: {e}")
        if client is not None:
            try:
                _inf_collect_remote_failure_diagnostics(client, upload_id, remote_job_dir, append)
            except Exception:
                pass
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
            persisted = dict(_jobs.get(job_id, {})) if job_id in _jobs else None
        if isinstance(persisted, dict):
            persisted.update(
                {
                    "job_id": job_id,
                    "kind": "infinitetalk",
                    "remote": True,
                    "log_lines": len(log),
                }
            )
            persisted.pop("cmd", None)
            persisted.pop("studio_debug", None)
            try:
                _write_inf_job_meta(job_id, persisted)
            except Exception:
                pass


def _notify_inf_render_done_via_openclaw(upload_id: str, result_local: Path, append: Callable[[str], None]) -> None:
    env_data = _read_inf_ecs_env_kv()
    target = str(env_data.get("OPENCLAW_FEISHU_TARGET") or env_data.get("FEISHU_ID") or "").strip()
    profile = str(env_data.get("OPENCLAW_PROFILE") or "").strip()
    account = str(env_data.get("OPENCLAW_FEISHU_ACCOUNT") or "").strip()
    if not target:
        append("[infinitetalk] 未配置 OPENCLAW_FEISHU_TARGET/FEISHU_ID，跳过 OpenClaw 通知")
        return
    # 与既有 push 脚本对齐：飞书私聊目标优先使用 user:open_id 形式。
    if target.startswith("ou_"):
        target = "user:" + target
    openclaw_bin = shutil.which("openclaw")
    if not openclaw_bin:
        append("[infinitetalk] 未找到 openclaw 命令，跳过通知")
        return
    try:
        rel_path = result_local.resolve().relative_to(VIDEO_WORK.resolve()).as_posix()
    except Exception:
        rel_path = str(result_local)
    msg = "渲染完成并落盘，成片位置位于" + rel_path + "。请及时查看"
    cmd = [openclaw_bin]
    if profile:
        cmd.extend(["--profile", profile])
    cmd.extend(
        [
            "message",
            "send",
            "--channel",
            "feishu",
        ]
    )
    if account:
        cmd.extend(["--account", account])
    cmd.extend(
        [
            "--target",
            target,
            "--message",
            msg,
        ]
    )
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(VIDEO_WORK),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as e:
        append(f"[infinitetalk] OpenClaw 通知失败：{e}")
        return
    if proc.returncode == 0:
        suffix = ""
        if profile:
            suffix += f", profile={profile}"
        if account:
            suffix += f", account={account}"
        append(f"[infinitetalk] OpenClaw 通知已发送至 {target}{suffix}")
        return
    detail = (proc.stdout or "").strip()
    if len(detail) > 320:
        detail = detail[:320] + "..."
    append(
        "[infinitetalk] OpenClaw 通知失败（exit="
        + str(proc.returncode)
        + "）："
        + (detail or "无输出")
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

    inf_outputs = root / "outputs" / "web-studio"
    inf_outputs.mkdir(parents=True, exist_ok=True)
    output_stem = f"infinitetalk_{job_id}"
    output_abs_stem = inf_outputs / output_stem
    result_path = inf_outputs / f"{output_stem}.mp4"

    input_json_path = upload_dir / "input.json"
    payload = {
        "prompt": (body.prompt or INFINITETALK_DEFAULT_PROMPT).strip()
        or INFINITETALK_DEFAULT_PROMPT,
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
    template_path = safe_scene_config_path(body.template)
    mode = body.mode.strip().lower()
    if mode not in ("full", "audio", "pipeline07"):
        raise HTTPException(status_code=400, detail="mode 须为 full、audio 或 pipeline07")
    if body.studio_debug_scene_index is not None:
        if mode not in ("full", "audio"):
            raise HTTPException(
                status_code=400,
                detail="studio_debug_scene_index 仅支持 mode=full/audio",
            )
        if body.studio_debug_scene_index < 0:
            raise HTTPException(
                status_code=400,
                detail="studio_debug_scene_index 须 >= 0",
            )

    py = os.environ.get("PYTHON", "python3")
    extra = list(body.extra_args)
    vid = (body.voice_id or "").strip()
    if vid:
        if mode not in ("full", "audio"):
            raise HTTPException(
                status_code=400,
                detail="voice_id 仅支持 mode=full/audio（经 render_from_template --voice-id）",
            )
        extra = ["--voice-id", vid, *extra]
    job_meta: dict[str, Any] | None = None
    if mode in ("full", "audio"):
        cmd = [
            py,
            "scripts/render_from_template.py",
            body.template,
            "-y",
            *extra,
        ]
        if mode == "audio":
            try:
                cfg = json5.loads(template_path.read_text(encoding="utf-8"))
            except Exception as e:
                raise HTTPException(status_code=400, detail=f"模版读取失败: {e}") from e
            if not isinstance(cfg, dict):
                raise HTTPException(status_code=400, detail="模版根级须为对象")
            output_name = str(cfg.get("output_name") or "").strip().replace("\\", "/")
            if not output_name or output_name.startswith("/") or ".." in Path(output_name).parts:
                raise HTTPException(status_code=400, detail="模版根级 output_name 为空或非法")
            output_rel_path = Path(output_name)
            audio_rel = (
                output_rel_path.parent / f"{output_rel_path.stem or 'video'}_spoken.mp3"
            ).as_posix()
            audio_abs = (VIDEO_WORK / "output" / audio_rel).resolve()
            output_root = (VIDEO_WORK / "output").resolve()
            if not _within_dir(audio_abs, output_root):
                raise HTTPException(status_code=400, detail="完整口播音频路径须位于 output/ 下")
            cmd.extend(["--audio-only", "--audio-output", str(audio_abs)])
            job_meta = {
                "kind": "audio_render",
                "result_path": str(audio_abs),
                "result_rel": audio_rel,
                "result_media_kind": "audio",
                "result_name": audio_abs.name,
            }
    else:
        mid = _pipeline07_intermediate_path(body.template)
        mid_path = VIDEO_WORK / mid
        if not mid_path.is_file():
            raise HTTPException(
                status_code=400,
                detail=f"缺少中间配置，请先跑全流程生成：{mid}",
            )
        cmd = [py, "scripts/render/pipeline_07_render_video.py", mid, *extra]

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
        kwargs={
            "studio_debug": studio_debug if mode == "full" else None,
            "cleanup_paths": None,
            "job_meta": job_meta,
        },
        daemon=True,
    )
    t.start()
    return {"job_id": job_id}


@app.post("/api/infinitetalk/render")
def start_infinitetalk_render(body: InfiniteTalkRenderBody) -> dict[str, str]:
    if body.frame_num > body.max_frame_num:
        raise HTTPException(status_code=400, detail="frame_num 不能大于 max_frame_num")
    upload_id = body.upload_id.strip()
    if not _valid_inf_upload_id(upload_id):
        raise HTTPException(status_code=400, detail="upload_id 非法")
    upload_dir = _resolve_inf_upload_local_optional(upload_id)
    body.upload_id = upload_id
    # InfiniteTalk 任务 ID 与 upload_id 对齐，便于日志/轮询/产物路径统一追踪。
    job_id = upload_id
    with _inf_ecs_lock:
        ecs_cfg = dict(_inf_ecs_cfg) if _inf_ecs_cfg else None
    if not ecs_cfg:
        raise HTTPException(status_code=400, detail="请先点击“连接ECS”并连接成功")
    stale_persist: dict[str, Any] | None = None
    with _jobs_lock:
        cur = _jobs.get(job_id)
        if cur and cur.get("status") == "running":
            remote_running = _inf_remote_job_running_for_upload(ecs_cfg, upload_id)
            if remote_running is True:
                raise HTTPException(
                    status_code=409, detail="该 upload_id 已有运行中的渲染任务（远端核验仍在运行）"
                )
            if remote_running is None:
                raise HTTPException(
                    status_code=409,
                    detail="该 upload_id 本地记录为运行中，且远端核验失败；请稍后重试或刷新连接",
                )
            # 远端确认未运行：将本地残留 running 任务标记为 stale error，再放行重提。
            now = time.time()
            lg = cur.get("log")
            if isinstance(lg, list):
                lg.append("[web-studio] 远端核验未发现该 upload_id 进程，本地 running 记录已标记为 stale")
            cur["status"] = "error"
            cur["exit_code"] = -2
            cur["finished_at"] = now
            cur["updated_at"] = now
            st = cur.get("started_at")
            if isinstance(st, (int, float)):
                cur["duration_sec"] = max(0.0, round(now - float(st), 3))
            stale_persist = dict(cur)
    if isinstance(stale_persist, dict):
        stale_persist.update(
            {
                "job_id": job_id,
                "kind": "infinitetalk",
                "remote": True,
                "log_lines": len(stale_persist.get("log") or []),
            }
        )
        stale_persist.pop("cmd", None)
        stale_persist.pop("studio_debug", None)
        try:
            _write_inf_job_meta(job_id, stale_persist)
        except Exception:
            pass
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
        meta = _read_inf_job_meta(job_id)
        if not meta:
            raise HTTPException(status_code=404, detail="任务不存在")
        out = dict(meta)
        out["log"] = _read_inf_job_log_lines(job_id)
        out["persisted"] = True
    else:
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
        log.append("[web-studio] 用户已终止渲染（向子进程发送 SIGTERM）")
        j["status"] = "cancelled"
        j["exit_code"] = -1
        now = time.time()
        j["updated_at"] = now
        j["finished_at"] = now
        st = j.get("started_at")
        if isinstance(st, (int, float)):
            j["duration_sec"] = max(0.0, round(now - float(st), 3))
        should_persist = j.get("kind") == "infinitetalk"
        persisted = dict(j)
    if proc:
        try:
            proc.terminate()
        except OSError:
            pass
    if should_persist:
        persisted.update(
            {
                "job_id": job_id,
                "log_lines": len(persisted.get("log") or []),
            }
        )
        persisted.pop("cmd", None)
        persisted.pop("studio_debug", None)
        try:
            _write_inf_job_meta(job_id, persisted)
        except Exception:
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
        j = _read_inf_job_meta(job_id)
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


def _output_media_if_exists(rel: str) -> Path | None:
    """相对 output/ 的媒体路径；非法或不存在时返回 None（不抛 404）。"""
    rel = (rel or "").strip().replace("\\", "/")
    if not rel or ".." in rel.split("/") or rel.startswith("/"):
        return None
    out_root = (VIDEO_WORK / "output").resolve()
    p = (VIDEO_WORK / "output" / rel).resolve()
    if not _within_dir(p, out_root) or not p.is_file():
        return None
    return p


def spoken_audio_rel_candidates_from_output_name(output_name: str) -> list[str]:
    """output_name 同目录可能的完整口播路径（优先 mp3，兼容旧 m4a）。"""
    rel = (output_name or "").strip().replace("\\", "/")
    rp = Path(rel)
    stem = rp.stem or "video"
    parent = rp.parent
    names = [f"{stem}_spoken.mp3", f"{stem}_spoken.m4a"]
    if str(parent) in (".", ""):
        return names
    base = parent.as_posix()
    return [f"{base}/{n}" for n in names]


def spoken_audio_rel_from_output_name(output_name: str) -> str:
    """默认口播相对路径（mp3）。"""
    cands = spoken_audio_rel_candidates_from_output_name(output_name)
    return cands[0] if cands else "video_spoken.mp3"


def preview_media_type_for_path(path: Path) -> str:
    """浏览器 <audio>/<video> 可用的 Content-Type。

    Python/macOS 对 ``.m4a`` 常误判为 ``audio/mp4a-latm``（LATM 裸流），
    用在 MP4/M4A 容器上会导致进度条有时长、播到几十秒却突然断掉。
    """
    ext = path.suffix.lower()
    override = {
        ".m4a": "audio/mp4",
        ".mp4": "video/mp4",
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".aac": "audio/aac",
        ".flac": "audio/flac",
        ".ogg": "audio/ogg",
        ".opus": "audio/ogg",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
        ".mkv": "video/x-matroska",
    }
    if ext in override:
        return override[ext]
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


@app.get("/api/preview/resolve")
def preview_resolve(
    output_name: str = Query(
        ...,
        description="模版根级 output_name（相对 output/），如 2026-07-22/topic/video.mp4",
    ),
):
    """加载模版时解析预览：优先成片视频，否则同目录已生成的 *_spoken.mp3/.m4a。"""
    rel = (output_name or "").strip().replace("\\", "/")
    if not rel or ".." in rel.split("/") or rel.startswith("/"):
        raise HTTPException(status_code=400, detail="非法 output_name")
    spoken_cands = spoken_audio_rel_candidates_from_output_name(rel)
    spoken_rel = spoken_cands[0]
    video_p = _output_media_if_exists(rel)
    if video_p is not None:
        return JSONResponse(
            content={
                "exists": True,
                "kind": "video",
                "path": rel,
                "spoken_path": spoken_rel,
            }
        )
    for cand in spoken_cands:
        if _output_media_if_exists(cand) is not None:
            return JSONResponse(
                content={
                    "exists": True,
                    "kind": "audio",
                    "path": cand,
                    "spoken_path": cand,
                }
            )
    return JSONResponse(
        content={
            "exists": False,
            "kind": "missing",
            "path": rel,
            "spoken_path": spoken_rel,
        }
    )


@app.get("/api/preview")
def preview_media(
    path: str = Query(
        ...,
        description="相对 output/ 的视频或音频，如 2026-04-17/石油/video.mp4 或 video_spoken.mp3",
    )
):
    p = safe_output_media_path(path)
    media_type = preview_media_type_for_path(p)
    return FileResponse(
        p,
        media_type=media_type,
        filename=p.name,
        content_disposition_type="inline",
        headers={
            # 预览成片可能被同路径反复覆盖；强制禁用缓存，避免播放器拿到旧内容。
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@app.get("/api/workspace/image")
def api_workspace_image(
    path: str = Query(
        ...,
        description="相对仓库根，须位于 material/ 下，如 material/foo/scene_1/a.png",
    ),
):
    """浏览器预览 material/ 下图片（须白名单扩展名）。"""
    p = safe_material_image_file(path)
    mt = mimetypes.guess_type(p.name)[0] or "image/png"
    return FileResponse(
        p,
        media_type=mt,
        filename=p.name,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


_WORKSPACE_VIDEO_DURATION_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi"}


def safe_workspace_video_duration_file(rel: str) -> Path:
    """相对仓库根的视频路径，供 ffprobe 读取时长（钩子素材预览等）。"""
    rel = rel.strip().replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/"):
        raise HTTPException(status_code=400, detail="非法路径")
    root = VIDEO_WORK.resolve()
    p = (root / rel).resolve()
    if not _within_dir(p, root):
        raise HTTPException(status_code=400, detail="路径须位于项目根内")
    if not p.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")
    ext = p.suffix.lower()
    if ext not in _WORKSPACE_VIDEO_DURATION_EXTS:
        raise HTTPException(status_code=400, detail="须为视频文件")
    return p


@app.get("/api/workspace/media/duration")
def api_workspace_media_duration(
    path: str = Query(..., description="相对仓库根的视频路径，如 material/…/clip.mp4"),
):
    """ffprobe 读取本机视频时长，供 Web Studio 钩子叠层时长 placeholder 提示。"""
    p = safe_workspace_video_duration_file(path)
    try:
        dur = _ffprobe_duration_seconds(p)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取视频时长失败: {e}") from e
    if not (dur > 0 and dur == dur):
        raise HTTPException(status_code=400, detail="无法读取有效视频时长")
    return JSONResponse(
        content={
            "path": path.strip().replace("\\", "/").lstrip("/"),
            "duration_sec": round(float(dur), 3),
        }
    )


@app.get("/api/audio/manifest")
def api_audio_manifest():
    """音效库索引，与仓库 `audio/manifest.json` 一致（供 Web Studio 检索）。"""
    p = VIDEO_WORK / "audio" / "manifest.json"
    if not p.is_file():
        raise HTTPException(status_code=404, detail="audio/manifest.json 不存在")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail="manifest.json 解析失败") from e
    return JSONResponse(content=data)


@app.get("/api/audio/file")
def api_audio_file(path: str = Query(..., description="相对 audio/，与 manifest 条目的 path 一致")):
    """浏览器试听：`audio/` 下允许扩展名的音频文件。"""
    p = safe_audio_library_file(path)
    mt = _AUDIO_LIB_MEDIA_TYPES.get(p.suffix.lower(), "application/octet-stream")
    return FileResponse(
        p,
        media_type=mt,
        filename=p.name,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@app.get("/api/fonts/catalog")
def api_fonts_catalog():
    """本机字库族名列表（fontconfig / 常见目录），供侧栏预览与复制 hooks.font。"""
    items = _collect_system_font_catalog()
    source = "fc-list" if shutil.which("fc-list") else "directory-scan"
    return JSONResponse(
        content={
            "items": items,
            "count": len(items),
            "source": source,
        }
    )


@app.get("/api/fonts/file")
def api_fonts_file(
    family: str | None = Query(None, description="字体族名，与 hooks.font / fc-match 一致"),
    path: str | None = Query(None, description="catalog 返回的绝对路径（须在允许字库目录内）"),
):
    """浏览器 @font-face 预览：按族名或已校验的磁盘路径提供字体文件。"""
    p: Path | None = None
    if path and path.strip():
        p = safe_system_font_file(path.strip())
    elif family and family.strip():
        p = _resolve_font_file_by_family(family.strip())
        if p is None:
            raise HTTPException(status_code=404, detail=f"未解析到字体：{family.strip()}")
    else:
        raise HTTPException(status_code=400, detail="请提供 family 或 path")
    mt = _FONT_MEDIA_TYPES.get(p.suffix.lower(), "application/octet-stream")
    return FileResponse(
        p,
        media_type=mt,
        filename=p.name,
        headers={
            "Cache-Control": "public, max-age=86400",
        },
    )


# --- WaveSpeed 口播视频 API：InfiniteTalk、LongCat Avatar ---
# https://wavespeed.ai/docs/docs-api/wavespeed-ai/infinitetalk
# https://wavespeed.ai/docs/docs-api/wavespeed-ai/longcat-avatar （见 gui/web-studio/longCat.md）

WAVESPEED_API_V3 = "https://api.wavespeed.ai/api/v3"
WAVESPEED_GPT_IMAGE_2_EDIT_PATH = "openai/gpt-image-2/edit"
_WAVESPEED_GPTIMG2_ASPECT_RATIOS = frozenset(
    {
        "1:1",
        "3:2",
        "2:3",
        "3:4",
        "4:3",
        "4:5",
        "5:4",
        "9:16",
        "16:9",
        "21:9",
    }
)
_WAVESPEED_GPTIMG2_RESOLUTIONS = frozenset({"1k", "2k", "4k"})
_WAVESPEED_GPTIMG2_QUALITY = frozenset({"low", "medium", "high"})
_WAVESPEED_GPTIMG2_OUTPUT_FMT = frozenset({"png", "jpeg", "jpg", "webp"})
_WAVESPEED_GPTIMG2_IMAGE_EXT = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tiff", ".tif"}
)
WAVESPEED_CENTER_CALCULATE_URL = (
    "https://wavespeed.ai/center/default/api/v1/model_product/calculate"
)
WAVESPEED_INF_MODEL_UUID = "wavespeed-ai/infinitetalk"
WAVESPEED_LONGCAT_MODEL_UUID = "wavespeed-ai/longcat-avatar"
_WAVESPEED_CALC_MODEL_UUIDS = frozenset(
    {WAVESPEED_INF_MODEL_UUID, WAVESPEED_LONGCAT_MODEL_UUID}
)
_WAVESPEED_INF_MAX_AUDIO_SEC = 600.0
_WAVESPEED_LONGCAT_MAX_AUDIO_SEC = 120.0
_WS_INF_AUDIO_EXT = {
    ".wav",
    ".mp3",
    ".m4a",
    ".flac",
    ".aac",
    ".ogg",
    ".opus",
    ".webm",
}
_WS_INF_IMAGE_EXT = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".gif",
    ".bmp",
    ".tif",
    ".tiff",
}


def _wavespeed_env_path() -> Path:
    raw = os.environ.get("WAVESPEED_ENV_FILE", "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.is_absolute() else (VIDEO_WORK / p).resolve()
    return (VIDEO_WORK / "account" / "wavespeed.env").resolve()


def _read_wavespeed_env_value(key: str) -> str | None:
    """读取 account/wavespeed.env（或 WAVESPEED_ENV_FILE）中的键，大小写不敏感。"""
    wan = key.strip().upper()
    path = _wavespeed_env_path()
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, val = line.partition("=")
        if k.strip().upper() != wan:
            continue
        val = val.strip().strip('"').strip("'")
        return val if val else None
    return None


def _wavespeed_api_key() -> str:
    key = os.environ.get("WAVESPEED_API_KEY", "").strip()
    if key:
        return key
    path = _wavespeed_env_path()
    if not path.is_file():
        raise HTTPException(
            status_code=503,
            detail="未配置 WaveSpeed：请在 account/wavespeed.env 设置 WAVESPEED_API_KEY，或导出环境变量",
        )
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip().upper() == "WAVESPEED_API_KEY":
            got = v.strip().strip('"').strip("'")
            if got:
                return got
    raise HTTPException(
        status_code=503,
        detail="account/wavespeed.env 中未找到 WAVESPEED_API_KEY",
    )


def _wavespeed_unpack(resp: dict[str, Any]) -> dict[str, Any]:
    """解析 WaveSpeed HTTP JSON：多数 POST 返回 ``{ \"code\": 200, \"data\": {...} }``；
    GET ``/predictions/{id}/result`` 等常为文档中的扁平 Prediction（仅含 ``id``/``status``/``outputs`` 等，
    **无** ``code`` 字段）。后者若误判为错误会导致轮询一律 502。"""
    if not isinstance(resp, dict):
        return {}
    code = resp.get("code")
    code_ok = code == 200 or str(code) == "200"
    if code_ok:
        data = resp.get("data")
        return data if isinstance(data, dict) else {}
    if code is not None and code != "" and not code_ok:
        msg = str(resp.get("message", "") or "").strip()
        raise HTTPException(
            status_code=502,
            detail=f"WaveSpeed API 错误 {code}: {msg}".strip(),
        )
    # 扁平 Prediction（或等价结构）：无顶层 code / 或非标准包裹层
    if "status" in resp:
        return resp
    return resp


def _wavespeed_urlopen_read_json(
    req: urllib.request.Request,
    *,
    timeout: float,
    label: str = "WaveSpeed",
    attempts: int = 3,
) -> Any:
    """WaveSpeed urllib 出站：与 LongCat/InfiniteTalk/上传共用 SSL 上下文，并对 EOF/reset 类错误短重试。"""
    ctx = _urllib_https_ssl_context()
    open_kw: dict[str, Any] = {"timeout": timeout, "context": ctx}
    max_attempts = max(1, int(attempts))
    last_url: urllib.error.URLError | None = None
    for attempt in range(max_attempts):
        try:
            with urllib.request.urlopen(req, **open_kw) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                if not raw.strip():
                    return {}
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    raise HTTPException(
                        status_code=502,
                        detail=f"{label} 返回非 JSON",
                    ) from None
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            raise HTTPException(
                status_code=502,
                detail=f"{label} HTTP {e.code}: {err_body[:1600]}",
            ) from e
        except urllib.error.URLError as e:
            last_url = e
            if (
                attempt < max_attempts - 1
                and _urllib_is_transient_url_error(e.reason)
            ):
                time.sleep(0.4 + 0.55 * float(attempt))
                continue
            hint = _ssl_failure_hint(e.reason)
            raise HTTPException(
                status_code=502,
                detail=f"{label} 网络错误: {e.reason}.{hint}",
            ) from e
    if last_url is not None:
        hint = _ssl_failure_hint(last_url.reason)
        raise HTTPException(
            status_code=502,
            detail=f"{label} 网络错误: {last_url.reason}.{hint}",
        ) from last_url
    return {}


def _wavespeed_request_json(
    method: str,
    url: str,
    *,
    api_key: str,
    body: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    hdrs = {"Authorization": f"Bearer {api_key}"}
    data_bytes: bytes | None = None
    if body is not None:
        data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method=method)
    out = _wavespeed_urlopen_read_json(req, timeout=timeout, label="WaveSpeed")
    return out if isinstance(out, dict) else {}


def _wavespeed_center_post_json(
    api_key: str, url: str, body: dict[str, Any], *, timeout: float = 60.0
) -> Any:
    """POST wavespeed.ai/center/… JSON；响应可能是 dict 或 list。"""
    hdrs = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=hdrs, method="POST")
    return _wavespeed_urlopen_read_json(
        req, timeout=timeout, label="WaveSpeed 计价", attempts=3
    )


def _wavespeed_safe_upload_filename(name: str, fallback: str) -> str:
    base = Path(name or "").name.strip() or fallback
    base = re.sub(r"[^\w.\-]+", "_", base, flags=re.UNICODE)
    base = base.strip("._") or fallback
    return base[:180]


def _wavespeed_upload_media_binary(api_key: str, content: bytes, filename: str) -> str:
    if not content:
        raise HTTPException(status_code=400, detail="上传文件为空")
    fn = _wavespeed_safe_upload_filename(filename, "media.bin")
    ctype = mimetypes.guess_type(fn)[0] or "application/octet-stream"
    boundary = f"----------WavespeedBoundary{uuid.uuid4().hex}"
    nl = b"\r\n"
    parts: list[bytes] = [
        f"--{boundary}".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{fn}"'.encode(),
        f"Content-Type: {ctype}".encode(),
        b"",
        content,
        f"--{boundary}--".encode(),
        b"",
    ]
    body = nl.join(parts)
    url = f"{WAVESPEED_API_V3}/media/upload/binary"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    parsed = _wavespeed_urlopen_read_json(
        req, timeout=300.0, label="WaveSpeed 上传", attempts=3
    )
    if not isinstance(parsed, dict):
        parsed = {}
    data = _wavespeed_unpack(parsed)
    url_out = data.get("download_url") or data.get("url")
    if not url_out:
        raise HTTPException(status_code=502, detail="WaveSpeed 上传未返回下载 URL")
    return str(url_out).strip()


def _ffprobe_duration_seconds_any(source: str) -> float:
    """读取音频时长：`source` 为本地路径或可访问的 http(s) URL。
    对于远程 URL，先下载到本地临时文件再读取，避免 ffprobe 直接网络超时。"""
    exe = shutil.which("ffprobe")
    if not exe:
        raise HTTPException(
            status_code=500,
            detail="本机未找到 ffprobe，无法校验音频时长（请安装 ffmpeg/ffprobe）",
        )
    src = (source or "").strip()
    if not src:
        raise HTTPException(status_code=400, detail="缺少音频源路径或 URL")

    # 判断是否为远程 URL
    is_remote = src.startswith(("http://", "https://"))

    if is_remote:
        # 远程 URL：先下载到临时文件，再读取时长（避免 ffprobe 直接网络超时）
        import urllib.request
        import tempfile

        try:
            with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as tf:
                tmp_path = tf.name
                # 下载文件（30秒超时）
                req = urllib.request.Request(src)
                req.add_header("User-Agent", "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36")
                ssl_ctx = _urllib_https_ssl_context()
                with urllib.request.urlopen(
                    req, timeout=30, context=ssl_ctx
                ) as response:
                    tf.write(response.read())
            # 用 ffprobe 读取本地临时文件
            r = subprocess.run(
                [
                    exe,
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    tmp_path,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            # 清理临时文件
            try:
                Path(tmp_path).unlink(missing_ok=True)
            except Exception:
                pass
        except urllib.error.URLError as e:
            hint = _ssl_failure_hint(getattr(e, "reason", e))
            msg = f"下载音频失败（网络超时或不可访问）: {str(e)[:220]}"
            if hint:
                msg += hint
            raise HTTPException(status_code=400, detail=msg)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"获取远程音频时长失败: {str(e)[:200]}"
            )
    else:
        # 本地路径：直接读取
        r = subprocess.run(
            [
                exe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                src,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip()
        raise HTTPException(
            status_code=400,
            detail="无法读取音频时长（ffprobe）" + (f": {err[:400]}" if err else ""),
        )
    try:
        return float(r.stdout.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail="音频时长解析失败") from e


def _ffprobe_duration_seconds(path: Path) -> float:
    return _ffprobe_duration_seconds_any(str(path))


def _safe_wavespeed_prediction_id(pid: str) -> str:
    s = (pid or "").strip()
    if not re.match(r"^[a-zA-Z0-9_-]{8,128}$", s):
        raise HTTPException(status_code=400, detail="非法 prediction id")
    return s


def _wavespeed_parse_seed(raw: str) -> int:
    s = (raw or "").strip()
    if not s or s == "-1":
        return -1
    try:
        v = int(s, 10)
    except ValueError:
        raise HTTPException(status_code=400, detail="seed 须为整数，留空或 -1 表示随机")
    if v < -1 or v > 2147483647:
        raise HTTPException(status_code=400, detail="seed 超出允许范围（-1 ~ 2147483647）")
    return v


def _parse_optional_form_float(raw: str) -> float | None:
    s = (raw or "").strip()
    if not s:
        return None
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    if v <= 0 or v >= 1e7:
        return None
    return v


def _audio_duration_for_url_submit(
    audio_remote: str,
    client_duration_sec: str,
    *,
    max_sec: float,
) -> float:
    """``audio_url`` 提交：优先用客户端上传时记录的时长，避免本机重复下载 WaveSpeed CDN。"""
    client_dur = _parse_optional_form_float(client_duration_sec)
    if client_dur is not None:
        dur = client_dur
    else:
        try:
            dur = _ffprobe_duration_seconds_any(audio_remote)
        except HTTPException as e:
            detail = str(getattr(e, "detail", e) or "").strip()
            raise HTTPException(
                status_code=400,
                detail=(
                    "无法校验远程音频时长（直链可能已过期，或本机无法访问 WaveSpeed CDN）。"
                    "请重新选择本地文件上传后再提交。"
                    + (f"（{detail}）" if detail else "")
                ),
            ) from e
    if dur > max_sec + 0.05:
        raise HTTPException(
            status_code=400,
            detail=f"音频时长约 {dur:.1f}s，超过允许的 {max_sec:.0f}s",
        )
    return dur


def _wavespeed_optional_media_url(label: str, raw: str) -> str | None:
    s = (raw or "").strip()
    if not s:
        return None
    low = s.lower()
    if not (low.startswith("https://") or low.startswith("http://")):
        raise HTTPException(
            status_code=400,
            detail=f"{label} 须为以 http:// 或 https:// 开头的 URL（与官方 JSON 中 audio/image 字段一致）",
        )
    if len(s) > 4096:
        raise HTTPException(status_code=400, detail=f"{label} URL 过长")
    return s


async def _read_upload_bytes(u: UploadFile | None) -> bytes:
    if u is None:
        return b""
    try:
        return await u.read()
    finally:
        await u.close()


# 须同时注册带尾斜杠路径：否则 POST …/upload/ 会落到根路径 StaticFiles（仅允许 GET/HEAD）→ 405。
@app.post("/api/wavespeed/media/upload")
@app.post("/api/wavespeed/media/upload/")
async def wavespeed_media_upload(
    file: UploadFile = File(...),
    slot: str = Form(..., description="audio | image | mask"),
) -> dict[str, Any]:
    """选择本地文件后立即上传 WaveSpeed media/upload/binary，返回直链供计价与提交使用。"""
    slot_norm = (slot or "").strip().lower()
    if slot_norm not in ("audio", "image", "mask"):
        raise HTTPException(status_code=400, detail="slot 须为 audio / image / mask")
    api_key = _wavespeed_api_key()
    try:
        raw = await file.read()
    finally:
        await file.close()
    if not raw:
        raise HTTPException(status_code=400, detail="文件为空")
    ext = _safe_suffix(file.filename or "")
    tmp_audio: Path | None = None
    dur_sec: float | None = None
    try:
        if slot_norm == "audio":
            if ext not in _WS_INF_AUDIO_EXT:
                raise HTTPException(
                    status_code=400,
                    detail=f"音频扩展名不支持（允许：{', '.join(sorted(_WS_INF_AUDIO_EXT))}）",
                )
            with tempfile.NamedTemporaryFile(suffix=ext or ".audio", delete=False) as tf:
                tf.write(raw)
                tmp_audio = Path(tf.name)
            dur_sec = _ffprobe_duration_seconds(tmp_audio)
            if dur_sec > _WAVESPEED_INF_MAX_AUDIO_SEC + 0.05:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"音频时长约 {dur_sec:.1f}s，超过允许的 "
                        f"{_WAVESPEED_INF_MAX_AUDIO_SEC:.0f}s（10 分钟）"
                    ),
                )
        elif ext not in _WS_INF_IMAGE_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"图片扩展名不支持（允许：{', '.join(sorted(_WS_INF_IMAGE_EXT))}）",
            )
        fn = file.filename or f"{slot_norm}{ext or '.bin'}"
        url = _wavespeed_upload_media_binary(api_key, raw, fn)
        out: dict[str, Any] = {"url": url}
        if dur_sec is not None:
            out["duration_sec"] = round(float(dur_sec), 3)
        return out
    finally:
        if tmp_audio is not None:
            try:
                tmp_audio.unlink()
            except OSError:
                pass


@app.post("/api/wavespeed/calculate")
@app.post("/api/wavespeed/calculate/")
def wavespeed_calculate(body: WaveSpeedCalculateBody) -> Any:
    """代理控制台 model_product/calculate，用于预估积分/价格。"""
    api_key = _wavespeed_api_key()
    if not isinstance(body.inputs, dict):
        raise HTTPException(status_code=400, detail="inputs 须为 JSON 对象")
    raw_mu = (body.model_uuid or "").strip()
    mu = raw_mu or WAVESPEED_INF_MODEL_UUID
    if mu not in _WAVESPEED_CALC_MODEL_UUIDS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"model_uuid 不支持：{mu!r}（允许 {WAVESPEED_INF_MODEL_UUID!r}、"
                f"{WAVESPEED_LONGCAT_MODEL_UUID!r}）"
            ),
        )
    payload = {
        "model_uuid": mu,
        "inputs": body.inputs,
    }
    return _wavespeed_center_post_json(api_key, WAVESPEED_CENTER_CALCULATE_URL, payload)


@app.post("/api/wavespeed/infinitetalk/submit")
@app.post("/api/wavespeed/infinitetalk/submit/")
async def wavespeed_infinitetalk_submit(
    audio: UploadFile | None = File(None, description="口播音频二进制；与 audio_url 二选一"),
    image: UploadFile | None = File(None, description="参考图；与 image_url 二选一"),
    mask_image: UploadFile | None = File(None, description="可选 mask；与 mask_image_url 二选一"),
    audio_url: str = Form("", description="已有音频直链，形如 static.wavespeed.ai/..."),
    image_url: str = Form("", description="已有参考图直链"),
    mask_image_url: str = Form("", description="已有 mask 直链"),
    prompt: str = Form(""),
    resolution: str = Form("720p"),
    seed: str = Form("-1"),
    audio_duration_sec: str = Form(
        "",
        description="客户端已知音频时长（秒）；audio_url 模式建议必传，避免服务端重复下载 CDN",
    ),
) -> dict[str, Any]:
    """
    InfiniteTalk 请求体里的 audio/image 必须是 URL（见官方文档）。
    - 若上传本地文件：服务端先 POST WaveSpeed「媒体上传」接口换 download_url，再提交任务。
    - 若填写 audio_url/image_url：服务端会 **HTTPS 拉取**该直链做时长等校验（再走 WaveSpeed 提交），与本机其它出站请求共用 ``_urllib_https_ssl_context``。
    """
    api_key = _wavespeed_api_key()

    audio_bytes = await _read_upload_bytes(audio)
    image_bytes = await _read_upload_bytes(image)
    mask_bytes = await _read_upload_bytes(mask_image)

    audio_remote = _wavespeed_optional_media_url("音频 audio_url", audio_url)
    image_remote = _wavespeed_optional_media_url("参考图 image_url", image_url)
    mask_remote = _wavespeed_optional_media_url("mask_image URL", mask_image_url)

    has_audio_file = bool(audio_bytes)
    has_audio_remote = audio_remote is not None
    if has_audio_file == has_audio_remote:
        raise HTTPException(
            status_code=400,
            detail="音频须指定其一：上传本地文件，或填写可从外网访问的音频 URL（二者勿同时使用）",
        )
    has_img_file = bool(image_bytes)
    has_img_remote = image_remote is not None
    if has_img_file == has_img_remote:
        raise HTTPException(
            status_code=400,
            detail="参考图须指定其一：上传本地文件，或填写图片 URL",
        )
    if mask_bytes and mask_remote:
        raise HTTPException(status_code=400, detail="mask 请勿同时上传文件并填写 URL")

    audio_ext = _safe_suffix(audio.filename or "") if has_audio_file else ""
    img_ext = _safe_suffix(image.filename or "") if has_img_file else ""
    if has_audio_file:
        if audio_ext not in _WS_INF_AUDIO_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"音频扩展名不支持（允许：{', '.join(sorted(_WS_INF_AUDIO_EXT))}）",
            )
    if has_img_file:
        if img_ext not in _WS_INF_IMAGE_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"参考图扩展名不支持（允许：{', '.join(sorted(_WS_INF_IMAGE_EXT))}）",
            )
    if mask_bytes:
        mx = _safe_suffix(mask_image.filename or "") if mask_image else ""
        if mx not in _WS_INF_IMAGE_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"mask 扩展名不支持（允许：{', '.join(sorted(_WS_INF_IMAGE_EXT))}）",
            )

    res = (resolution or "720p").strip().lower()
    if res not in ("480p", "720p"):
        raise HTTPException(status_code=400, detail="resolution 仅支持 480p / 720p")
    seed_int = _wavespeed_parse_seed(seed)

    tmp_audio: Path | None = None
    try:
        if has_audio_file:
            with tempfile.NamedTemporaryFile(suffix=audio_ext, delete=False) as tf:
                tf.write(audio_bytes)
                tmp_audio = Path(tf.name)
            dur = _ffprobe_duration_seconds(tmp_audio)
            if dur > _WAVESPEED_INF_MAX_AUDIO_SEC + 0.05:
                raise HTTPException(
                    status_code=400,
                    detail=f"音频时长约 {dur:.1f}s，超过允许的 {_WAVESPEED_INF_MAX_AUDIO_SEC:.0f}s（10 分钟）",
                )
        else:
            if audio_remote is None:
                raise HTTPException(status_code=500, detail="内部错误：缺少音频 URL")
            _audio_duration_for_url_submit(
                audio_remote,
                audio_duration_sec,
                max_sec=_WAVESPEED_INF_MAX_AUDIO_SEC,
            )
    finally:
        if tmp_audio is not None:
            try:
                tmp_audio.unlink()
            except OSError:
                pass

    if has_audio_file:
        audio_final = _wavespeed_upload_media_binary(
            api_key, audio_bytes, audio.filename or f"audio{audio_ext}"
        )
    else:
        audio_final = audio_remote  # type: ignore[assignment]

    if has_img_file:
        image_final = _wavespeed_upload_media_binary(
            api_key, image_bytes, image.filename or f"image{img_ext}"
        )
    else:
        image_final = image_remote  # type: ignore[assignment]

    mask_final: str | None = None
    if mask_bytes:
        mn = (mask_image.filename if mask_image else "") or "mask.png"
        mask_final = _wavespeed_upload_media_binary(api_key, mask_bytes, mn)
    elif mask_remote:
        mask_final = mask_remote

    payload: dict[str, Any] = {
        "audio": audio_final,
        "image": image_final,
        "resolution": res,
        "seed": seed_int,
    }
    if mask_final:
        payload["mask_image"] = mask_final
    pt = (prompt or "").strip()
    if pt:
        payload["prompt"] = pt[:8000]

    submit_url = f"{WAVESPEED_API_V3}/wavespeed-ai/infinitetalk"
    wrapped = _wavespeed_request_json(
        "POST",
        submit_url,
        api_key=api_key,
        body=payload,
        timeout=180.0,
    )
    data = _wavespeed_unpack(wrapped)
    pid = data.get("id") or data.get("prediction_id") or data.get("task_id")
    if not pid:
        raise HTTPException(status_code=502, detail="WaveSpeed 未返回任务 id")
    return {"prediction_id": str(pid), "status": data.get("status")}


@app.post("/api/wavespeed/longcat/submit")
@app.post("/api/wavespeed/longcat/submit/")
async def wavespeed_longcat_submit(
    audio: UploadFile | None = File(None, description="口播音频；与 audio_url 二选一"),
    image: UploadFile | None = File(None, description="参考人像；与 image_url 二选一"),
    audio_url: str = Form("", description="已有音频直链"),
    image_url: str = Form("", description="已有参考图直链"),
    prompt: str = Form(""),
    resolution: str = Form("720p"),
    seed: str = Form("-1"),
    audio_duration_sec: str = Form(
        "",
        description="客户端已知音频时长（秒）；audio_url 模式建议必传，避免服务端重复下载 CDN",
    ),
) -> dict[str, Any]:
    """
    LongCat Avatar：图 + 音频 → 对口型数字人视频（不含 mask）。
    文档：https://wavespeed.ai/docs/docs-api/wavespeed-ai/longcat-avatar
    单次任务音频建议 ≤120s（与产品页计费封顶一致）。
    """
    api_key = _wavespeed_api_key()

    audio_bytes = await _read_upload_bytes(audio)
    image_bytes = await _read_upload_bytes(image)

    audio_remote = _wavespeed_optional_media_url("音频 audio_url", audio_url)
    image_remote = _wavespeed_optional_media_url("参考图 image_url", image_url)

    has_audio_file = bool(audio_bytes)
    has_audio_remote = audio_remote is not None
    if has_audio_file == has_audio_remote:
        raise HTTPException(
            status_code=400,
            detail="音频须指定其一：上传本地文件，或填写可从外网访问的音频 URL（二者勿同时使用）",
        )
    has_img_file = bool(image_bytes)
    has_img_remote = image_remote is not None
    if has_img_file == has_img_remote:
        raise HTTPException(
            status_code=400,
            detail="参考图须指定其一：上传本地文件，或填写图片 URL",
        )

    audio_ext = _safe_suffix(audio.filename or "") if has_audio_file else ""
    img_ext = _safe_suffix(image.filename or "") if has_img_file else ""
    if has_audio_file:
        if audio_ext not in _WS_INF_AUDIO_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"音频扩展名不支持（允许：{', '.join(sorted(_WS_INF_AUDIO_EXT))}）",
            )
    if has_img_file:
        if img_ext not in _WS_INF_IMAGE_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"参考图扩展名不支持（允许：{', '.join(sorted(_WS_INF_IMAGE_EXT))}）",
            )

    res = (resolution or "720p").strip().lower()
    if res not in ("480p", "720p"):
        raise HTTPException(status_code=400, detail="resolution 仅支持 480p / 720p")
    seed_int = _wavespeed_parse_seed(seed)

    tmp_audio: Path | None = None
    try:
        if has_audio_file:
            with tempfile.NamedTemporaryFile(suffix=audio_ext, delete=False) as tf:
                tf.write(audio_bytes)
                tmp_audio = Path(tf.name)
            dur = _ffprobe_duration_seconds(tmp_audio)
            if dur > _WAVESPEED_LONGCAT_MAX_AUDIO_SEC + 0.05:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"音频时长约 {dur:.1f}s，超过 LongCat 允许的 "
                        f"{_WAVESPEED_LONGCAT_MAX_AUDIO_SEC:.0f}s（与产品页单次/计费上限一致）"
                    ),
                )
        else:
            if audio_remote is None:
                raise HTTPException(status_code=500, detail="内部错误：缺少音频 URL")
            _audio_duration_for_url_submit(
                audio_remote,
                audio_duration_sec,
                max_sec=_WAVESPEED_LONGCAT_MAX_AUDIO_SEC,
            )
    finally:
        if tmp_audio is not None:
            try:
                tmp_audio.unlink()
            except OSError:
                pass

    if has_audio_file:
        audio_final = _wavespeed_upload_media_binary(
            api_key, audio_bytes, audio.filename or f"audio{audio_ext}"
        )
    else:
        audio_final = audio_remote  # type: ignore[assignment]

    if has_img_file:
        image_final = _wavespeed_upload_media_binary(
            api_key, image_bytes, image.filename or f"image{img_ext}"
        )
    else:
        image_final = image_remote  # type: ignore[assignment]

    payload: dict[str, Any] = {
        "audio": audio_final,
        "image": image_final,
        "resolution": res,
        "seed": seed_int,
    }
    pt = (prompt or "").strip()
    if pt:
        payload["prompt"] = pt[:8000]

    submit_url = f"{WAVESPEED_API_V3}/{WAVESPEED_LONGCAT_MODEL_UUID}"
    wrapped = _wavespeed_request_json(
        "POST",
        submit_url,
        api_key=api_key,
        body=payload,
        timeout=180.0,
    )
    data = _wavespeed_unpack(wrapped)
    pid = data.get("id") or data.get("prediction_id") or data.get("task_id")
    if not pid:
        raise HTTPException(status_code=502, detail="WaveSpeed 未返回任务 id")
    return {"prediction_id": str(pid), "status": data.get("status")}


def _wavespeed_parse_bool_form(raw: str | None, *, default: bool = True) -> bool:
    s = (raw or "").strip().lower()
    if not s:
        return default
    return s in ("1", "true", "yes", "on")


def _wavespeed_collect_output_urls(data: dict[str, Any]) -> list[str]:
    """从 WaveSpeed Prediction 或同步响应中提取可下载的图片 URL。"""
    out: list[str] = []
    if not isinstance(data, dict):
        return out
    outs = data.get("outputs")
    if isinstance(outs, str) and outs.strip():
        out.append(outs.strip())
    elif isinstance(outs, list):
        for o in outs:
            if isinstance(o, str) and o.strip():
                out.append(o.strip())
            elif isinstance(o, dict):
                for k in ("url", "output", "image", "uri"):
                    u = o.get(k)
                    if isinstance(u, str) and u.strip():
                        out.append(u.strip())
                        break
    o1 = data.get("output")
    if isinstance(o1, str) and o1.strip():
        u = o1.strip()
        if u not in out:
            out.append(u)
    return out


def _wavespeed_gptimg2_file_ext(output_format: str) -> str:
    f = (output_format or "png").strip().lower()
    if f in ("jpeg", "jpg"):
        return ".jpg"
    if f == "webp":
        return ".webp"
    return ".png"


def _wavespeed_poll_prediction_for_outputs(
    api_key: str,
    pid: str,
    *,
    deadline_monotonic: float,
    interval: float,
) -> dict[str, Any]:
    """轮询 predictions 直至成功且 outputs 非空，或失败/超时。"""
    last_exc: HTTPException | None = None
    while time.monotonic() < deadline_monotonic:
        try:
            data = _wavespeed_get_prediction_status(api_key, pid)
        except HTTPException as e:
            last_exc = e
            time.sleep(max(0.5, interval))
            continue
        st = str(data.get("status", "")).strip().lower()
        urls = _wavespeed_collect_output_urls(data)
        if urls:
            return data
        if st in ("failed", "error", "canceled", "cancelled"):
            err = data.get("error")
            if isinstance(err, dict):
                err = json.dumps(err, ensure_ascii=False)
            elif err is not None:
                err = str(err)
            raise HTTPException(
                status_code=502,
                detail=str(err or "WaveSpeed 任务失败").strip(),
            ) from last_exc
        time.sleep(max(0.5, interval))
    if last_exc:
        raise last_exc
    raise HTTPException(
        status_code=504,
        detail="等待 WaveSpeed 图片结果超时，请稍后在控制台查看任务",
    )


@app.post("/api/wavespeed/gpt-image-2/edit")
@app.post("/api/wavespeed/gpt-image-2/edit/")
async def wavespeed_gpt_image_2_edit(
    images: Annotated[list[UploadFile], File(description="参考图，至少一张；可多选")],
    prompt: str = Form(..., description="编辑指令 natural language"),
    template_path: str = Form(...),
    scene_index: int = Form(..., ge=0),
    keyword: str = Form("", description="保存文件名关键词，空则自 prompt 随机截取"),
    aspect_ratio: str = Form("", description="可选，如 16:9"),
    resolution: str = Form("1k"),
    quality: str = Form("medium"),
    output_format: str = Form("png"),
    enable_sync_mode: str = Form("true"),
) -> dict[str, Any]:
    """
    OpenAI GPT Image 2 Edit（WaveSpeed 托管），与口播共用 ``WAVESPEED_API_KEY``。
    参见 https://wavespeed.ai/zh-CN/models/openai/gpt-image-2/edit
    参考图先经 ``media/upload/binary`` 换直链再提交。
    """
    if not images:
        raise HTTPException(status_code=400, detail="请至少上传一张参考图")
    p = (prompt or "").strip()
    if not p:
        raise HTTPException(status_code=400, detail="prompt 不能为空")
    api_key = _wavespeed_api_key()
    image_urls: list[str] = []
    for uf in images:
        raw = await uf.read()
        if not raw:
            raise HTTPException(status_code=400, detail="参考图文件为空")
        ext = _safe_suffix(uf.filename or "") or ".png"
        if ext.lower() not in _WAVESPEED_GPTIMG2_IMAGE_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"参考图格式不支持（{ext}），允许："
                + ", ".join(sorted(_WAVESPEED_GPTIMG2_IMAGE_EXT)),
            )
        fn = uf.filename or f"image{ext}"
        image_urls.append(_wavespeed_upload_media_binary(api_key, raw, fn))

    ar = (aspect_ratio or "").strip()
    if ar and ar not in _WAVESPEED_GPTIMG2_ASPECT_RATIOS:
        raise HTTPException(
            status_code=400,
            detail=f"aspect_ratio 不支持 {ar!r}（参见模型文档）",
        )
    res = (resolution or "1k").strip().lower()
    if res not in _WAVESPEED_GPTIMG2_RESOLUTIONS:
        raise HTTPException(status_code=400, detail="resolution 须为 1k / 2k / 4k")
    qual = (quality or "medium").strip().lower()
    if qual not in _WAVESPEED_GPTIMG2_QUALITY:
        raise HTTPException(
            status_code=400, detail="quality 须为 low / medium / high",
        )
    ofmt = (output_format or "png").strip().lower()
    if ofmt == "jpg":
        ofmt = "jpeg"
    if ofmt not in _WAVESPEED_GPTIMG2_OUTPUT_FMT:
        raise HTTPException(
            status_code=400,
            detail="output_format 须为 png / jpeg / webp",
        )

    out_dir = _scene_material_dir(template_path, int(scene_index))
    kw_in = (keyword or "").strip()
    safe_kw = (
        _safe_asset_keyword(kw_in) if kw_in else _minimax_save_stem_from_prompt(p)
    )
    file_ext = _wavespeed_gptimg2_file_ext(ofmt)

    payload: dict[str, Any] = {
        "images": image_urls,
        "prompt": p,
        "resolution": res,
        "quality": qual,
        "output_format": ofmt,
        "enable_sync_mode": _wavespeed_parse_bool_form(enable_sync_mode, default=True),
    }
    if ar:
        payload["aspect_ratio"] = ar

    submit_url = f"{WAVESPEED_API_V3}/{WAVESPEED_GPT_IMAGE_2_EDIT_PATH}"
    wrapped = _wavespeed_request_json(
        "POST",
        submit_url,
        api_key=api_key,
        body=payload,
        timeout=float(os.environ.get("WAVESPEED_GPTIMG2_HTTP_TIMEOUT", "320")),
    )
    data = _wavespeed_unpack(wrapped)
    out_urls = _wavespeed_collect_output_urls(data)
    if not out_urls:
        pid = data.get("id") or data.get("prediction_id") or data.get("task_id")
        if pid:
            max_sec = float(os.environ.get("WAVESPEED_GPTIMG2_POLL_MAX_SEC", "900"))
            interval = float(os.environ.get("WAVESPEED_GPTIMG2_POLL_INTERVAL", "2.8"))
            data = _wavespeed_poll_prediction_for_outputs(
                api_key,
                str(pid),
                deadline_monotonic=time.monotonic() + max_sec,
                interval=interval,
            )
            out_urls = _wavespeed_collect_output_urls(data)
    if not out_urls:
        raise HTTPException(
            status_code=502,
            detail="WaveSpeed 未返回图片下载 URL（可关闭 enable_sync_mode 重试或查看控制台）",
        )

    saved_rels: list[str] = []
    for idx, u in enumerate(out_urls):
        suffix = "" if idx == 0 else f"_{idx + 1}"
        fname_base = f"{safe_kw}{suffix}"
        dest = _unique_dest(out_dir, fname_base, file_ext)
        dest.write_bytes(_download_url_bytes(u))
        saved_rels.append(dest.relative_to(VIDEO_WORK.resolve()).as_posix())

    return {
        "saved": saved_rels,
        "dir": out_dir.relative_to(VIDEO_WORK.resolve()).as_posix(),
        "prediction_id": str(
            data.get("id") or data.get("prediction_id") or ""
        ).strip()
        or None,
        "status": data.get("status"),
    }


def _wavespeed_get_prediction_status(api_key: str, pid: str) -> dict[str, Any]:
    """优先文档推荐的 …/result；若 404 再尝试 …/predictions/{id}。"""
    qid = urllib.parse.quote(pid, safe="")
    urls = (
        f"{WAVESPEED_API_V3}/predictions/{qid}/result",
        f"{WAVESPEED_API_V3}/predictions/{qid}",
    )
    last_exc: HTTPException | None = None
    for url in urls:
        try:
            wrapped = _wavespeed_request_json("GET", url, api_key=api_key, timeout=90.0)
            return _wavespeed_unpack(wrapped)
        except HTTPException as e:
            last_exc = e
            det = str(e.detail or "")
            if url.endswith("/result") and "404" in det:
                continue
            raise
    if last_exc:
        raise last_exc
    return {}


@app.get("/api/wavespeed/infinitetalk/result/{prediction_id}")
def wavespeed_infinitetalk_result(prediction_id: str) -> dict[str, Any]:
    """代理查询 WaveSpeed 任务状态与 outputs（不向浏览器暴露 API Key）。"""
    pid = _safe_wavespeed_prediction_id(prediction_id)
    api_key = _wavespeed_api_key()
    data = _wavespeed_get_prediction_status(api_key, pid)
    outs = data.get("outputs")
    if isinstance(outs, str):
        outs = [outs]
    elif not isinstance(outs, list):
        outs = []
    err = data.get("error")
    if isinstance(err, dict):
        err = json.dumps(err, ensure_ascii=False)
    elif err is not None:
        err = str(err)
    return {
        "id": str(data.get("id") or pid),
        "status": data.get("status"),
        "outputs": outs,
        "error": err or None,
        "model": data.get("model"),
    }


@app.get("/api/wavespeed/longcat/result/{prediction_id}")
def wavespeed_longcat_result(prediction_id: str) -> dict[str, Any]:
    """LongCat 与 InfiniteTalk 共用 WaveSpeed predictions 查询。"""
    return wavespeed_infinitetalk_result(prediction_id)


def _wavespeed_longcat_submit_prediction(
    *,
    api_key: str,
    audio_url: str,
    image_url: str,
    prompt: str,
    resolution: str,
    seed_int: int,
) -> str:
    """提交 LongCat 远端任务并返回 prediction id，不等待成片。"""
    res = (resolution or "720p").strip().lower()
    if res not in ("480p", "720p"):
        raise HTTPException(status_code=400, detail="resolution 仅支持 480p / 720p")
    payload: dict[str, Any] = {
        "audio": audio_url,
        "image": image_url,
        "resolution": res,
        "seed": seed_int,
    }
    pt = (prompt or "").strip()
    if pt:
        payload["prompt"] = pt[:8000]
    submit_url = f"{WAVESPEED_API_V3}/{WAVESPEED_LONGCAT_MODEL_UUID}"
    wrapped = _wavespeed_request_json(
        "POST",
        submit_url,
        api_key=api_key,
        body=payload,
        timeout=180.0,
    )
    data = _wavespeed_unpack(wrapped)
    pid = data.get("id") or data.get("prediction_id") or data.get("task_id")
    if not pid:
        raise HTTPException(status_code=502, detail="WaveSpeed 未返回任务 id")
    return str(pid)


def _wavespeed_longcat_submit_and_wait_video_url(
    *,
    api_key: str,
    audio_url: str,
    image_url: str,
    prompt: str,
    resolution: str,
    seed_int: int,
    fast_poll_interval: float = 2.8,
    fast_phase_sec: float = 600.0,
    slow_poll_interval: float = 300.0,
    status_notify_interval: float = 30.0,
    on_status: "Callable[[str, float], None] | None" = None,  # noqa: UP007
    on_submitted: "Callable[[str], None] | None" = None,  # noqa: UP007
    existing_prediction_id: str | None = None,
) -> str:
    """提交 LongCat 任务并等待成片 URL。

    轮询策略：前 fast_phase_sec 秒每隔 fast_poll_interval 秒快速探测远端状态；之后切换
    为每 slow_poll_interval 秒（默认 5 分钟）慢速探测。无硬性超时上限，直到远端任务成功、
    失败或被取消为止。

    on_status(pid, elapsed_sec) 每隔 status_notify_interval 秒（默认 30 秒）被调用一次，
    供调用方更新 UI 进度；慢速阶段每次探测前也会触发（保证 5 分钟一次可见更新）。

    existing_prediction_id 非空时直接复用该远端任务（跳过提交，不重复扣费）；提交（或复用）
    后通过 on_submitted(pid) 回调通知调用方落盘任务 id，便于断点续跑。
    """
    if existing_prediction_id:
        pid_s = str(existing_prediction_id)
    else:
        pid_s = _wavespeed_longcat_submit_prediction(
            api_key=api_key,
            audio_url=audio_url,
            image_url=image_url,
            prompt=prompt,
            resolution=resolution,
            seed_int=seed_int,
        )
    if on_submitted is not None:
        try:
            on_submitted(pid_s)
        except Exception:
            pass
    t_start = time.monotonic()
    in_slow_phase = False
    last_status_notify = -1.0  # 首次立即触发
    last_exc: HTTPException | None = None

    while True:
        elapsed = time.monotonic() - t_start

        # 切换到慢速阶段
        if not in_slow_phase and elapsed >= fast_phase_sec:
            in_slow_phase = True

        current_interval = slow_poll_interval if in_slow_phase else fast_poll_interval

        # 定期状态回调：快速阶段每 30 秒 / 慢速阶段每次探测前
        should_notify = (
            in_slow_phase
            or (elapsed - last_status_notify) >= status_notify_interval
        )
        if should_notify and on_status is not None:
            last_status_notify = elapsed
            try:
                on_status(pid_s, elapsed)
            except Exception:
                pass

        try:
            pdata = _wavespeed_get_prediction_status(api_key, pid_s)
        except HTTPException as e:
            last_exc = e
            time.sleep(max(0.5, current_interval))
            continue

        urls = _wavespeed_collect_output_urls(pdata)
        if urls:
            u = str(urls[0]).strip()
            if u:
                return u

        st = str(pdata.get("status", "")).strip().lower()
        if st in ("failed", "error", "canceled", "cancelled"):
            err = pdata.get("error")
            if isinstance(err, dict):
                err_s = json.dumps(err, ensure_ascii=False)
            elif err is not None:
                err_s = str(err)
            else:
                err_s = ""
            raise HTTPException(
                status_code=502,
                detail=(err_s or "WaveSpeed LongCat 任务失败").strip(),
            ) from last_exc

        time.sleep(max(0.5, current_interval))


def _longcat_batch_segment_mp4_ready(path: Path) -> bool:
    """输出目录已有可读成片则跳过整段 WaveSpeed（不上传音频、不提交 LongCat、不拉取下载）。

    用于同一 `out_dir` 下失败后再次「开始批量渲染」时断点续跑。若改口播需重渲，请删除对应 `{sid}.mp4`。
    """
    try:
        if not path.is_file() or path.stat().st_size < 4096:
            return False
    except OSError:
        return False
    exe = shutil.which("ffprobe")
    if not exe:
        return False
    r = subprocess.run(
        [
            exe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if r.returncode != 0:
        return False
    try:
        return float((r.stdout or "").strip()) > 0.05
    except ValueError:
        return False


def _longcat_batch_manifest_silent(seg: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(seg.get("id", "")),
        "kind": "silent",
        "silent_duration_sec": seg.get("silent_duration_sec"),
        "pad_after_sec": seg.get("pad_after_sec"),
    }


def _longcat_batch_manifest_video(
    seg: dict[str, Any],
    out_mp4: Path,
    root: Path,
) -> dict[str, Any]:
    src_dur = seg.get("source_audio_duration_sec")
    if src_dur is None:
        src_dur = seg.get("audio_duration_sec")
    return {
        "id": str(seg.get("id", "")),
        "kind": str(seg.get("kind", "")),
        "video_rel": out_mp4.relative_to(root).as_posix(),
        "source_audio_duration_sec": src_dur,
        "audio_duration_sec": seg.get("audio_duration_sec"),
        "pad_after_sec": 0.0,
    }


def _longcat_batch_write_manifest(
    out_dir: Path,
    *,
    plan: dict[str, Any],
    stem: str,
    body: LongcatBatchStartBody,
    image_url: str,
    items: list[dict[str, Any]],
    root: Path,
) -> None:
    manifest = {
        "template_rel": plan.get("template_rel"),
        "stem": stem,
        "resolution": body.resolution,
        "prompt": body.prompt,
        "seed": body.seed,
        "image_url": image_url,
        "submit_mode": body.submit_mode,
        "items": items,
        "warnings": plan.get("warnings", []),
    }
    try:
        (out_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


_LONGCAT_PRED_LOCK = threading.Lock()


def _longcat_pred_store_path(out_dir: Path) -> Path:
    """记录每个分镜已提交到 WaveSpeed 的远端任务 id，用于断点续跑、避免重复扣费。"""
    return out_dir / "predictions.json"


def _longcat_seg_signature(
    *,
    audio_path: Path,
    image_url: str,
    resolution: str,
    seed_int: int,
    prompt: str,
    submit_offset_sec: float | None = None,
    submit_trunc_sec: float | None = None,
) -> str:
    """提交参数指纹：源音频、句末截取起止与图/分辨率/种子/提示词任一变化即视为新任务。"""
    try:
        st = audio_path.stat()
        audio_sig = f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        audio_sig = "na"
    if submit_offset_sec is not None and submit_trunc_sec is not None:
        trunc_key = (
            f"trunc:off:{float(submit_offset_sec):.3f}:"
            f"dur:{float(submit_trunc_sec):.3f}"
        )
    elif submit_trunc_sec is not None:
        trunc_key = f"trunc:dur:{float(submit_trunc_sec):.3f}"
    else:
        trunc_key = f"trunc:target:{LONGCAT_BATCH_SUBMIT_AUDIO_SEC:.2f}"
    raw = "|".join(
        [
            audio_sig,
            trunc_key,
            "trunc_mode:head_clip",
            str(image_url),
            str(resolution),
            str(seed_int),
            str(prompt or ""),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _longcat_pred_load(out_dir: Path) -> dict[str, Any]:
    try:
        data = json.loads(_longcat_pred_store_path(out_dir).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _longcat_pred_record(
    out_dir: Path,
    sid: str,
    *,
    prediction_id: str,
    signature: str,
    status: str = "submitted",
) -> None:
    with _LONGCAT_PRED_LOCK:
        data = _longcat_pred_load(out_dir)
        rec = data.get(sid) if isinstance(data.get(sid), dict) else {}
        rec.update(
            {
                "prediction_id": str(prediction_id),
                "signature": str(signature),
                "status": str(status),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        data[sid] = rec
        try:
            _longcat_pred_store_path(out_dir).write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


def _longcat_pred_set_status(
    out_dir: Path,
    sid: str,
    status: str,
    error: str | None = None,
) -> None:
    with _LONGCAT_PRED_LOCK:
        data = _longcat_pred_load(out_dir)
        rec = data.get(sid)
        if not isinstance(rec, dict):
            return
        rec["status"] = str(status)
        if error is not None:
            rec["error"] = str(error)
        elif str(status) != "failed":
            rec.pop("error", None)
        rec["updated_at"] = datetime.now().isoformat(timespec="seconds")
        try:
            _longcat_pred_store_path(out_dir).write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass


def _longcat_pred_reusable_id(out_dir: Path, sid: str, signature: str) -> str | None:
    """若该分镜已成功提交过且提交参数未变（且远端未标记失败），返回可复用的远端任务 id。"""
    rec = _longcat_pred_load(out_dir).get(sid)
    if not isinstance(rec, dict):
        return None
    if str(rec.get("signature")) != str(signature):
        return None
    if str(rec.get("status")) == "failed":
        return None
    pid = str(rec.get("prediction_id") or "").strip()
    return pid or None


def _longcat_segment_spoken_text(seg: dict[str, Any]) -> str | None:
    raw = str(seg.get("submit_spoken_text") or "").strip()
    return raw or None


def _longcat_segment_submit_clips(seg: dict[str, Any]) -> list[dict[str, Any]]:
    clips = seg.get("submit_clips")
    if isinstance(clips, list) and clips:
        return [dict(c) for c in clips if isinstance(c, dict)]
    spoken = _longcat_segment_spoken_text(seg)
    src = float(seg.get("source_audio_duration_sec") or seg.get("audio_duration_sec") or 0.0)
    if src > 1e-6:
        return plan_submit_audio_head_clip(src, max_sec=LONGCAT_BATCH_SUBMIT_AUDIO_SEC)
    return []


def _longcat_batch_count_render_tasks(plan: dict[str, Any]) -> int:
    total = 0
    for seg in plan.get("segments") or []:
        if str(seg.get("kind", "")) not in ("scene", "bridge"):
            continue
        clips = _longcat_segment_submit_clips(seg)
        total += max(1, len(clips))
    return total


def _longcat_batch_count_done_tasks(plan: dict[str, Any], out_dir: Path) -> int:
    done = 0
    for seg in plan.get("segments") or []:
        if str(seg.get("kind", "")) not in ("scene", "bridge"):
            continue
        sid = str(seg.get("id", ""))
        if _longcat_batch_segment_mp4_ready(out_dir / f"{sid}.mp4"):
            clips = _longcat_segment_submit_clips(seg)
            done += max(1, len(clips))
            continue
        for clip in _longcat_segment_submit_clips(seg):
            clip_id = segment_clip_id(sid, int(clip.get("clip_index") or 0))
            if _longcat_batch_segment_mp4_ready(out_dir / f"{clip_id}.mp4"):
                done += 1
    return done


def _longcat_batch_audio_for_submit_clip(
    source_path: Path,
    out_dir: Path,
    sid: str,
    clip: dict[str, Any],
) -> tuple[Path, float, float, float]:
    """按句末切片截取源口播供 WaveSpeed 提交；返回 (提交路径, 源时长, 偏移, 提交时长)。"""
    cache = out_dir / ".submit_audio"
    clip_index = int(clip.get("clip_index") or 0)
    offset = float(clip.get("offset_sec") or 0.0)
    duration = float(clip.get("duration_sec") or 0.0)
    submit_path, submit_dur = prepare_batch_submit_audio_clip(
        source_path,
        cache,
        sid,
        clip_index,
        offset_sec=offset,
        duration_sec=duration,
    )
    source_dur = _longcat_ffprobe_duration(source_path)
    return submit_path, source_dur, offset, submit_dur


def _longcat_batch_merge_segment_if_ready(
    out_dir: Path,
    sid: str,
    clips: list[dict[str, Any]],
) -> bool:
    """各切片 mp4 齐备时拼接为 ``sid.mp4``。"""
    if not clips:
        return False
    out_mp4 = out_dir / f"{sid}.mp4"
    if _longcat_batch_segment_mp4_ready(out_mp4):
        return True
    for clip in clips:
        clip_id = segment_clip_id(sid, int(clip.get("clip_index") or 0))
        if not _longcat_batch_segment_mp4_ready(out_dir / f"{clip_id}.mp4"):
            return False
    concat_segment_clip_mp4s(out_dir, sid, len(clips))
    return _longcat_batch_segment_mp4_ready(out_mp4)


def _longcat_batch_thread_async_submit(
    *,
    jid: str,
    body: LongcatBatchStartBody,
    root: Path,
    plan: dict[str, Any],
    stem: str,
    out_dir: Path,
    image_url: str,
    api_key: str,
    seed_int: int,
    to_render: list[dict[str, Any]],
    resume_done: int,
) -> None:
    """批量异步提交：先创建所有 WaveSpeed 远端任务，再轮询下载已完成片段。

    已提交的远端任务 id 会即时落盘到 ``predictions.json``，下次「异步批量提交」时优先复用
    （不重新上传音频、不重复提交），避免远端余额不足或中途失败后再次全部提交造成重复扣费。
    """
    total = _longcat_batch_count_render_tasks(plan)
    done = resume_done
    records: list[dict[str, Any] | None] = [None] * len(plan["segments"])
    pending: list[dict[str, Any]] = []
    submitted = 0
    failed = 0

    for idx, seg in enumerate(plan["segments"]):
        kind = str(seg.get("kind", ""))
        sid = str(seg.get("id", ""))
        if kind == "silent":
            records[idx] = _longcat_batch_manifest_silent(seg)
            continue

        out_mp4 = out_dir / f"{sid}.mp4"
        if _longcat_batch_segment_mp4_ready(out_mp4):
            records[idx] = _longcat_batch_manifest_video(seg, out_mp4, root)
            batch_job_update(
                jid,
                segments_done=done,
                current=f"跳过已存在 · {sid}",
            )
            continue

        apath = (root / str(seg.get("audio_rel", ""))).resolve()
        if not apath.is_file():
            batch_job_update(jid, status="failed", error=f"缺少音频：{seg.get('audio_rel')}")
            return

        clips = _longcat_segment_submit_clips(seg)
        if not clips:
            batch_job_update(jid, status="failed", error=f"无法规划提交切片：{sid}")
            return

        for clip in clips:
            clip_index = int(clip.get("clip_index") or 0)
            clip_id = segment_clip_id(sid, clip_index)
            clip_mp4 = out_dir / f"{clip_id}.mp4"
            if _longcat_batch_segment_mp4_ready(clip_mp4):
                continue
            try:
                submit_path, _source_dur, offset, submit_dur = (
                    _longcat_batch_audio_for_submit_clip(apath, out_dir, sid, clip)
                )
            except Exception as e:
                batch_job_update(jid, status="failed", error=str(e))
                return

            signature = _longcat_seg_signature(
                audio_path=apath,
                image_url=image_url,
                resolution=body.resolution,
                seed_int=seed_int,
                prompt=body.prompt or "",
                submit_offset_sec=offset,
                submit_trunc_sec=submit_dur,
            )
            reuse_pid = _longcat_pred_reusable_id(out_dir, clip_id, signature)
            if reuse_pid:
                pending.append(
                    {
                        "idx": idx,
                        "seg": seg,
                        "sid": sid,
                        "clip_id": clip_id,
                        "out_mp4": clip_mp4,
                        "prediction_id": reuse_pid,
                        "signature": signature,
                    }
                )
                batch_job_update(
                    jid,
                    current=f"复用已提交远端任务 · {clip_id} · {reuse_pid[:12]}",
                )
                continue

            try:
                batch_job_update(
                    jid,
                    current=(
                        f"异步提交 {submitted + 1}/"
                        f"{max(1, total - resume_done)} · {clip_id}"
                    ),
                )
                audio_url = _wavespeed_upload_media_binary(
                    api_key, submit_path.read_bytes(), submit_path.name
                )
                pid = _wavespeed_longcat_submit_prediction(
                    api_key=api_key,
                    audio_url=audio_url,
                    image_url=image_url,
                    prompt=body.prompt or "",
                    resolution=body.resolution,
                    seed_int=seed_int,
                )
            except HTTPException as e:
                batch_job_update(jid, status="failed", error=str(e.detail))
                return
            except Exception as e:
                batch_job_update(jid, status="failed", error=str(e))
                return

            _longcat_pred_record(out_dir, clip_id, prediction_id=pid, signature=signature)
            submitted += 1
            pending.append(
                {
                    "idx": idx,
                    "seg": seg,
                    "sid": sid,
                    "clip_id": clip_id,
                    "out_mp4": clip_mp4,
                    "prediction_id": pid,
                    "signature": signature,
                }
            )
            batch_job_update(
                jid,
                current=(
                    f"已提交远端任务 {submitted}/{max(1, total - resume_done)} · "
                    f"{clip_id} · {pid[:12]}"
                ),
            )

    poll_interval = max(
        2.0,
        float(os.environ.get("WAVESPEED_LONGCAT_BATCH_ASYNC_POLL_INTERVAL", "8.0")),
    )
    while pending:
        next_pending: list[dict[str, Any]] = []
        for item in pending:
            clip_id = str(item["clip_id"])
            pid = str(item["prediction_id"])
            try:
                pdata = _wavespeed_get_prediction_status(api_key, pid)
            except HTTPException:
                next_pending.append(item)
                continue

            urls = _wavespeed_collect_output_urls(pdata)
            if urls:
                try:
                    out_mp4 = item["out_mp4"]
                    out_mp4.write_bytes(_download_url_bytes(str(urls[0]).strip()))
                except HTTPException as e:
                    msg = f"{clip_id} 下载成片失败：{e.detail}"
                    _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                    batch_job_append_error(jid, msg)
                    failed += 1
                    batch_job_update(
                        jid,
                        segments_done=done,
                        current=f"跳过失败 {done + failed}/{total} · {clip_id}",
                    )
                    continue
                except Exception as e:
                    msg = f"{clip_id} 下载成片失败：{e}"
                    _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                    batch_job_append_error(jid, msg)
                    failed += 1
                    batch_job_update(
                        jid,
                        segments_done=done,
                        current=f"跳过失败 {done + failed}/{total} · {clip_id}",
                    )
                    continue
                _longcat_pred_set_status(out_dir, clip_id, "done")
                done += 1
                batch_job_update(
                    jid,
                    segments_done=done,
                    current=f"异步完成 {done}/{total} · {clip_id}",
                )
                continue

            st = str(pdata.get("status", "")).strip().lower()
            if st in ("failed", "error", "canceled", "cancelled"):
                err = pdata.get("error")
                if isinstance(err, dict):
                    err_s = json.dumps(err, ensure_ascii=False)
                elif err is not None:
                    err_s = str(err)
                else:
                    err_s = ""
                msg = (err_s or f"WaveSpeed LongCat 任务失败：{clip_id}").strip()
                _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                batch_job_append_error(jid, f"{clip_id}: {msg}")
                failed += 1
                batch_job_update(
                    jid,
                    segments_done=done,
                    current=f"跳过失败 {done + failed}/{total} · {clip_id}",
                )
                continue
            next_pending.append(item)

        pending = next_pending
        if pending:
            batch_job_update(
                jid,
                current=(
                    f"异步等待 WaveSpeed 成片 · 成功 {done}/{total}"
                    + (f" · 失败 {failed}" if failed else "")
                    + f" · 剩余 {len(pending)}"
                ),
            )
            time.sleep(poll_interval)

    for idx, seg in enumerate(plan["segments"]):
        kind = str(seg.get("kind", ""))
        if kind == "silent":
            continue
        if records[idx] is not None:
            continue
        sid = str(seg.get("id", ""))
        clips = _longcat_segment_submit_clips(seg)
        try:
            if _longcat_batch_merge_segment_if_ready(out_dir, sid, clips):
                records[idx] = _longcat_batch_manifest_video(
                    seg, out_dir / f"{sid}.mp4", root
                )
        except Exception as e:
            batch_job_update(jid, status="failed", error=str(e))
            return

    manifest_items = [item for item in records if item is not None]
    _longcat_batch_write_manifest(
        out_dir,
        plan=plan,
        stem=stem,
        body=body,
        image_url=image_url,
        items=manifest_items,
        root=root,
    )
    batch_job_update(
        jid,
        status="partial" if failed else "done",
        current="",
        out_dir_rel=out_dir.relative_to(root).as_posix(),
        segments_done=done,
    )


def _longcat_batch_thread_resume_download(
    jid: str,
    body: LongcatBatchResumeDownloadBody,
    cfg_path: Path,
) -> None:
    """只恢复监控/下载 predictions.json 中已提交的 WaveSpeed 任务；不上传、不提交。"""
    root = VIDEO_WORK.resolve()
    try:
        api_key = _wavespeed_api_key()
        cfg = json5.loads(cfg_path.read_text(encoding="utf-8"))
        plan = build_voice_segments_plan(
            cfg,
            cfg_path,
            root,
            longcat_max_sec=_WAVESPEED_LONGCAT_MAX_AUDIO_SEC,
        )
        out_dir = safe_workspace_relpath(body.dir_rel)
    except HTTPException as e:
        batch_job_update(jid, status="failed", error=str(e.detail))
        return
    except Exception as e:
        batch_job_update(jid, status="failed", error=str(e))
        return

    if not out_dir.is_dir():
        batch_job_update(jid, status="failed", error="输出目录不存在")
        return
    preds = _longcat_pred_load(out_dir)
    if not preds:
        batch_job_update(jid, status="failed", error="未找到 predictions.json 或其中没有远端任务")
        return

    pending: list[dict[str, Any]] = []
    done = 0
    for clip_id, rec in sorted(preds.items()):
        if not isinstance(rec, dict):
            continue
        pid = str(rec.get("prediction_id") or "").strip()
        if not pid:
            continue
        out_mp4 = out_dir / f"{clip_id}.mp4"
        if _longcat_batch_segment_mp4_ready(out_mp4):
            done += 1
            continue
        pending.append(
            {
                "clip_id": str(clip_id),
                "prediction_id": pid,
                "out_mp4": out_mp4,
            }
        )

    total = done + len(pending)
    if total <= 0:
        batch_job_update(jid, status="failed", error="predictions.json 中没有可恢复下载的任务")
        return
    batch_job_update(
        jid,
        status="running",
        segments_total=total,
        segments_done=done,
        current=f"恢复远程下载 · 待下载 {len(pending)}",
    )

    failed = 0
    poll_interval = max(
        2.0,
        float(os.environ.get("WAVESPEED_LONGCAT_BATCH_ASYNC_POLL_INTERVAL", "8.0")),
    )
    while pending:
        next_pending: list[dict[str, Any]] = []
        for item in pending:
            clip_id = str(item["clip_id"])
            pid = str(item["prediction_id"])
            try:
                pdata = _wavespeed_get_prediction_status(api_key, pid)
            except HTTPException:
                next_pending.append(item)
                continue

            urls = _wavespeed_collect_output_urls(pdata)
            if urls:
                try:
                    Path(item["out_mp4"]).write_bytes(
                        _download_url_bytes(str(urls[0]).strip())
                    )
                except HTTPException as e:
                    msg = f"{clip_id} 下载成片失败：{e.detail}"
                    _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                    batch_job_append_error(jid, msg)
                    failed += 1
                    continue
                except Exception as e:
                    msg = f"{clip_id} 下载成片失败：{e}"
                    _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                    batch_job_append_error(jid, msg)
                    failed += 1
                    continue
                _longcat_pred_set_status(out_dir, clip_id, "done")
                done += 1
                batch_job_update(
                    jid,
                    segments_done=done,
                    current=f"恢复下载完成 {done}/{total} · {clip_id}",
                )
                continue

            st = str(pdata.get("status", "")).strip().lower()
            if st in ("failed", "error", "canceled", "cancelled"):
                err = pdata.get("error")
                if isinstance(err, dict):
                    err_s = json.dumps(err, ensure_ascii=False)
                elif err is not None:
                    err_s = str(err)
                else:
                    err_s = ""
                msg = (err_s or f"WaveSpeed LongCat 任务失败：{clip_id}").strip()
                _longcat_pred_set_status(out_dir, clip_id, "failed", msg)
                batch_job_append_error(jid, f"{clip_id}: {msg}")
                failed += 1
                continue
            next_pending.append(item)

        pending = next_pending
        if pending:
            batch_job_update(
                jid,
                current=(
                    f"恢复远程下载中 · 成功 {done}/{total}"
                    + (f" · 失败 {failed}" if failed else "")
                    + f" · 剩余 {len(pending)}"
                ),
            )
            time.sleep(poll_interval)

    try:
        records: list[dict[str, Any] | None] = []
        for seg in plan.get("segments") or []:
            kind = str(seg.get("kind", ""))
            if kind == "silent":
                records.append(_longcat_batch_manifest_silent(seg))
                continue
            if kind not in ("scene", "bridge"):
                continue
            sid = str(seg.get("id", ""))
            clips = _longcat_segment_submit_clips(seg)
            if _longcat_batch_merge_segment_if_ready(out_dir, sid, clips):
                records.append(_longcat_batch_manifest_video(seg, out_dir / f"{sid}.mp4", root))
        manifest_items = [item for item in records if item is not None]
        if manifest_items:
            _longcat_batch_write_manifest(
                out_dir,
                plan=plan,
                stem=str(plan.get("stem") or cfg_path.stem),
                body=LongcatBatchStartBody(
                    template_path=body.template_path,
                    image_url="",
                    out_dir_rel=body.dir_rel,
                    submit_mode="async",
                ),
                image_url="",
                items=manifest_items,
                root=root,
            )
    except Exception as e:
        batch_job_append_error(jid, f"写 manifest 失败：{e}")
        failed += 1

    batch_job_update(
        jid,
        status="partial" if failed else "done",
        current="",
        out_dir_rel=out_dir.relative_to(root).as_posix(),
        segments_done=done,
    )


def _longcat_batch_thread_main(jid: str, body: LongcatBatchStartBody, cfg_path: Path) -> None:
    root = VIDEO_WORK.resolve()
    try:
        api_key = _wavespeed_api_key()
    except HTTPException as e:
        batch_job_update(jid, status="failed", error=str(e.detail))
        return
    try:
        cfg = json5.loads(cfg_path.read_text(encoding="utf-8"))
        plan = build_voice_segments_plan(
            cfg,
            cfg_path,
            root,
            longcat_max_sec=_WAVESPEED_LONGCAT_MAX_AUDIO_SEC,
        )
    except Exception as e:
        batch_job_update(jid, status="failed", error=str(e))
        return
    if plan.get("errors"):
        batch_job_update(
            jid,
            status="failed",
            error="；".join(plan["errors"]),
            warnings=plan.get("warnings"),
        )
        return
    stem = str(plan["stem"])
    out_rel = (body.out_dir_rel or "").strip() or default_batch_dir_rel(stem)
    try:
        out_dir = safe_workspace_relpath(out_rel)
    except HTTPException as e:
        batch_job_update(jid, status="failed", error=str(e.detail))
        return
    out_dir.mkdir(parents=True, exist_ok=True)

    img = (body.image_url or "").strip()
    if not (img.startswith("https://") or img.startswith("http://")):
        batch_job_update(
            jid,
            status="failed",
            error="参考图须为 http(s) 直链（请先在上方槽位上传参考图）",
        )
        return

    to_render = [s for s in plan["segments"] if s.get("kind") in ("scene", "bridge")]
    resume_done = _longcat_batch_count_done_tasks(plan, out_dir)
    batch_job_update(
        jid,
        status="running",
        segments_total=_longcat_batch_count_render_tasks(plan),
        segments_done=resume_done,
        warnings=plan.get("warnings"),
    )
    seed_int = _wavespeed_parse_seed(str(body.seed))
    if body.submit_mode == "async":
        try:
            _longcat_batch_thread_async_submit(
                jid=jid,
                body=body,
                root=root,
                plan=plan,
                stem=stem,
                out_dir=out_dir,
                image_url=img,
                api_key=api_key,
                seed_int=seed_int,
                to_render=to_render,
                resume_done=resume_done,
            )
        except Exception as e:
            batch_job_update(jid, status="failed", error=str(e))
        return

    done = resume_done
    manifest_items: list[dict[str, Any]] = []
    try:
        for seg in plan["segments"]:
            kind = str(seg.get("kind", ""))
            sid = str(seg.get("id", ""))
            if kind == "silent":
                manifest_items.append(
                    {
                        "id": sid,
                        "kind": "silent",
                        "silent_duration_sec": seg.get("silent_duration_sec"),
                        "pad_after_sec": seg.get("pad_after_sec"),
                    }
                )
                continue
            batch_job_update(jid, current=sid)
            out_mp4 = out_dir / f"{sid}.mp4"
            clips = _longcat_segment_submit_clips(seg)
            if _longcat_batch_segment_mp4_ready(out_mp4):
                batch_job_update(
                    jid,
                    segments_done=done,
                    current=f"跳过已存在 · {sid}",
                )
                manifest_items.append(_longcat_batch_manifest_video(seg, out_mp4, root))
                continue
            apath = (root / str(seg.get("audio_rel", ""))).resolve()
            if not apath.is_file():
                batch_job_update(
                    jid,
                    status="failed",
                    error=f"缺少音频：{seg.get('audio_rel')}",
                )
                return
            if not clips:
                batch_job_update(jid, status="failed", error=f"无法规划提交切片：{sid}")
                return

            seg_work = dict(seg)
            try:
                source_dur = _longcat_ffprobe_duration(apath)
            except Exception as e:
                batch_job_update(jid, status="failed", error=str(e))
                return
            seg_work["source_audio_duration_sec"] = round(source_dur, 4)
            seg_work["submit_audio_duration_sec"] = round(
                sum(float(c.get("duration_sec") or 0.0) for c in clips), 4
            )

            def _fmt_elapsed(sec: float) -> str:
                sec = max(0.0, sec)
                m = int(sec // 60)
                s = int(sec % 60)
                return f"{m} 分 {s:02d} 秒" if m else f"{s} 秒"

            for clip in clips:
                clip_index = int(clip.get("clip_index") or 0)
                clip_id = segment_clip_id(sid, clip_index)
                clip_mp4 = out_dir / f"{clip_id}.mp4"
                if _longcat_batch_segment_mp4_ready(clip_mp4):
                    continue
                try:
                    submit_path, _, offset, submit_dur = (
                        _longcat_batch_audio_for_submit_clip(apath, out_dir, sid, clip)
                    )
                except Exception as e:
                    batch_job_update(jid, status="failed", error=str(e))
                    return

                def _on_render_status(pid_str: str, elapsed: float) -> None:
                    batch_job_update(
                        jid,
                        current=(
                            f"{clip_id} · 等待 WaveSpeed 成片，"
                            f"当前切片已渲染 {_fmt_elapsed(elapsed)}"
                            f"（任务 {pid_str[:12]}）"
                        ),
                    )

                signature = _longcat_seg_signature(
                    audio_path=apath,
                    image_url=img,
                    resolution=body.resolution,
                    seed_int=seed_int,
                    prompt=body.prompt or "",
                    submit_offset_sec=offset,
                    submit_trunc_sec=submit_dur,
                )
                reuse_pid = _longcat_pred_reusable_id(out_dir, clip_id, signature)

                def _on_submitted(pid_str: str) -> None:
                    _longcat_pred_record(
                        out_dir, clip_id, prediction_id=pid_str, signature=signature
                    )

                try:
                    if reuse_pid:
                        batch_job_update(
                            jid,
                            current=f"复用已提交远端任务 · {clip_id} · {reuse_pid[:12]}",
                        )
                        audio_url = ""
                    else:
                        audio_url = _wavespeed_upload_media_binary(
                            api_key, submit_path.read_bytes(), submit_path.name
                        )
                    vid_url = _wavespeed_longcat_submit_and_wait_video_url(
                        api_key=api_key,
                        audio_url=audio_url,
                        image_url=img,
                        prompt=body.prompt or "",
                        resolution=body.resolution,
                        seed_int=seed_int,
                        on_status=_on_render_status,
                        on_submitted=_on_submitted,
                        existing_prediction_id=reuse_pid,
                    )
                except HTTPException as e:
                    _longcat_pred_set_status(out_dir, clip_id, "failed")
                    batch_job_update(jid, status="failed", error=str(e.detail))
                    return
                try:
                    clip_mp4.write_bytes(_download_url_bytes(vid_url))
                except HTTPException as e:
                    batch_job_update(jid, status="failed", error=f"下载成片失败：{e.detail}")
                    return
                except Exception as e:
                    batch_job_update(jid, status="failed", error=f"下载成片失败：{e}")
                    return
                _longcat_pred_set_status(out_dir, clip_id, "done")
                done += 1
                batch_job_update(jid, segments_done=done, current=f"完成 {clip_id}")

            try:
                _longcat_batch_merge_segment_if_ready(out_dir, sid, clips)
            except Exception as e:
                batch_job_update(jid, status="failed", error=str(e))
                return
            manifest_items.append(
                _longcat_batch_manifest_video(seg_work, out_dir / f"{sid}.mp4", root)
            )
    except Exception as e:
        batch_job_update(jid, status="failed", error=str(e))
        return

    _longcat_batch_write_manifest(
        out_dir,
        plan=plan,
        stem=stem,
        body=body,
        image_url=img,
        items=manifest_items,
        root=root,
    )
    batch_job_update(
        jid,
        status="done",
        current="",
        out_dir_rel=out_dir.relative_to(root).as_posix(),
        segments_done=done,
    )


@app.get("/api/wavespeed/longcat/batch/plan")
def api_longcat_batch_plan(
    template_path: str = Query(..., description="scene 下模版相对路径"),
) -> dict[str, Any]:
    p = safe_scene_config_path(template_path)
    cfg = json5.loads(p.read_text(encoding="utf-8"))
    return build_voice_segments_plan(
        cfg,
        p,
        VIDEO_WORK.resolve(),
        longcat_max_sec=_WAVESPEED_LONGCAT_MAX_AUDIO_SEC,
    )


@app.post("/api/wavespeed/longcat/batch/start")
@app.post("/api/wavespeed/longcat/batch/start/")
def api_longcat_batch_start(body: LongcatBatchStartBody) -> dict[str, Any]:
    cfg_path = safe_scene_config_path(body.template_path)
    jid = batch_job_new()
    threading.Thread(
        target=_longcat_batch_thread_main,
        args=(jid, body, cfg_path),
        daemon=True,
    ).start()
    return {"job_id": jid}


@app.post("/api/wavespeed/longcat/batch/resume-download")
@app.post("/api/wavespeed/longcat/batch/resume-download/")
def api_longcat_batch_resume_download(body: LongcatBatchResumeDownloadBody) -> dict[str, Any]:
    cfg_path = safe_scene_config_path(body.template_path)
    jid = batch_job_new()
    threading.Thread(
        target=_longcat_batch_thread_resume_download,
        args=(jid, body, cfg_path),
        daemon=True,
    ).start()
    return {"job_id": jid}


@app.get("/api/wavespeed/longcat/batch/status")
def api_longcat_batch_status(job_id: str = Query(...)) -> dict[str, Any]:
    j = batch_job_get(job_id.strip())
    if not j:
        raise HTTPException(status_code=404, detail="未知 job_id")
    return j


@app.post("/api/wavespeed/longcat/batch/stitch")
@app.post("/api/wavespeed/longcat/batch/stitch/")
def api_longcat_batch_stitch(body: LongcatBatchStitchBody) -> dict[str, Any]:
    cfg_path = safe_scene_config_path(body.template_path)
    work_dir = safe_workspace_relpath(body.dir_rel)
    if not work_dir.is_dir():
        raise HTTPException(status_code=400, detail="输出目录不存在")
    root = VIDEO_WORK.resolve()
    cfg_loaded = json5.loads(cfg_path.read_text(encoding="utf-8"))
    ccan = cfg_loaded.get("canvas") if isinstance(cfg_loaded.get("canvas"), dict) else {}
    w = int(ccan.get("width", 1280))
    h = int(ccan.get("height", 720))
    fps = int(ccan.get("fps", 30))
    plan_segments: list[dict[str, Any]] | None = None
    try:
        plan = build_voice_segments_plan(cfg_loaded, cfg_path, root)
        raw = plan.get("segments")
        if isinstance(raw, list) and raw:
            plan_segments = list(raw)
    except Exception:
        plan_segments = None
    try:
        return stitch_longcat_batch(
            root=root,
            work_dir=work_dir,
            canvas_w=w,
            canvas_h=h,
            canvas_fps=fps,
            plan_segments=plan_segments,
            template_rel=cfg_path.relative_to(root).as_posix(),
            template_stem=cfg_path.stem,
        )
    except FileNotFoundError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


static_dir = HERE / "static"


class NoCacheStaticFiles(StaticFiles):
    """Web Studio 静态资源禁用缓存，避免开发态拿到旧 JS/CSS/HTML。"""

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

    parser = argparse.ArgumentParser(description="Web Studio server")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=8765, help="监听端口，默认 8765")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="开启开发调试模式（启用前端热刷新 token 轮询）",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="开发用：监听本目录 server.py 等变更并热重载（改 API 路由后无需手杀进程）",
    )
    args = parser.parse_args()

    global DEBUG_MODE
    DEBUG_MODE = bool(args.debug or _env_bool("CONFIG_STUDIO_DEBUG", False))

    host = str(args.host)
    port = int(args.port)
    if args.reload:
        # 须用 import 字符串， workers 才能重载后重新 import 出带新路由的 app
        uvicorn.run(
            "server:app",
            host=host,
            port=port,
            reload=True,
            reload_dirs=[str(HERE)],
        )
    else:
        uvicorn.run(app, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
