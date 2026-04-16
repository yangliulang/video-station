"""
渲染增量缓存：按输入指纹复用分镜时间线音频、分镜画面、bridge 片段，减少重复 TTS 与重编码。

失效条件：指纹变化（配置、素材 mtime/size、PIPELINE_CACHE_STAMP）。
环境变量 RENDER_CACHE=0 等价于 --no-cache。
根级配置 render_debug=true 时不走缓存（与 --no-cache 同效），且指纹 stamp 带 -rd 后缀以免与正常缓存键混用。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

CACHE_SCHEMA_VERSION = 14
# 修改缓存语义、热词 drawtext 滤镜链、fingerprint 字段或 render_debug 后缀规则时 bump，旧缓存自动失效
PIPELINE_CACHE_STAMP = "pv2026-04-27g"


def cfg_render_debug(cfg: dict) -> bool:
    """根级 render_debug：JSON true / 1 / yes / on 视为开启。"""
    v = cfg.get("render_debug")
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def pipeline_cache_stamp(cfg: dict | None) -> str:
    """开启 render_debug 时附加 -rd，使分镜/bridge 指纹与正常成片缓存键分离。"""
    if cfg is not None and cfg_render_debug(cfg):
        return f"{PIPELINE_CACHE_STAMP}-rd"
    return PIPELINE_CACHE_STAMP


def fingerprint(payload: dict[str, Any], file_sigs: list[str]) -> str:
    """稳定 SHA256：payload JSON + 每行一个文件签名。"""
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    tail = "\n".join(file_sigs)
    h = hashlib.sha256()
    h.update(body.encode("utf-8"))
    h.update(b"\n")
    h.update(tail.encode("utf-8"))
    return h.hexdigest()


def file_sig(path: Path) -> str:
    try:
        st = path.resolve().stat()
        return f"{path.resolve()}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return f"{path.resolve()}:missing"


def collect_scene_media_paths_for_cache(scene: dict, root: Path) -> list[Path]:
    """主轨 + broll + 预录 audio 的路径，用于缓存指纹。"""
    paths: list[Path] = []
    assets = scene.get("assets")
    if isinstance(assets, dict):
        for k in ("video", "image", "primary", "main", "media"):
            p = assets.get(k)
            if p and str(p).strip():
                paths.append((root / str(p).strip()).resolve())
        raw_broll = assets.get("broll")
        if isinstance(raw_broll, list):
            for br in raw_broll:
                if isinstance(br, str) and br.strip():
                    paths.append((root / br.strip()).resolve())
                elif isinstance(br, dict):
                    for k in ("path", "file", "video", "image", "media", "src"):
                        p = br.get(k)
                        if p and str(p).strip():
                            paths.append((root / str(p).strip()).resolve())
                            break
    for k in ("video", "image", "media"):
        p = scene.get(k)
        if p and str(p).strip():
            paths.append((root / str(p).strip()).resolve())
    ak = scene.get("audio")
    if ak and str(ak).strip():
        paths.append((root / str(ak).strip()).resolve())
    return paths


def collect_tts_weight_sigs(tts: dict, root: Path) -> list[str]:
    sigs: list[str] = []
    for k in ("gpt_weights", "sovits_weights", "ref_audio_path"):
        v = tts.get(k)
        if v and str(v).strip():
            sigs.append(file_sig((root / str(v).strip()).resolve()))
    return sigs


def scene_public_dict(scene: dict) -> dict[str, Any]:
    """去掉运行期写入的 _ 前缀键，用于指纹。"""
    return {k: v for k, v in scene.items() if not str(k).startswith("_")}


def cache_enabled_flag(cfg: dict, argv: list[str]) -> bool:
    if "--no-cache" in argv:
        return False
    if os.environ.get("RENDER_CACHE", "").strip() in ("0", "false", "no"):
        return False
    if cfg_render_debug(cfg):
        return False
    rc = cfg.get("render")
    if not isinstance(rc, dict):
        return False
    c = rc.get("cache")
    if not isinstance(c, dict):
        return False
    return bool(c.get("enabled", False))


def cache_root_dir(cfg: dict, root: Path) -> Path:
    rc = cfg.get("render")
    rel = ".render_cache"
    if isinstance(rc, dict):
        c = rc.get("cache")
        if isinstance(c, dict) and str(c.get("dir", "")).strip():
            rel = str(c.get("dir")).strip()
    return (root / rel).resolve()


def audio_cache_paths(base: Path, key: str) -> tuple[Path, Path]:
    d = base / "audio" / key
    return d / "timeline.m4a", d / "meta.json"


def video_cache_paths(base: Path, key: str) -> tuple[Path, Path]:
    d = base / "video" / key
    return d / "part_v.mp4", d / "meta.json"


def bridge_cache_paths(base: Path, key: str) -> tuple[Path, Path, Path]:
    d = base / "bridge" / key
    return d / "bridge_v.mp4", d / "bridge_a.m4a", d / "meta.json"


def read_audio_cache_bundle(base: Path, key: str) -> tuple[dict[str, Any], Path] | None:
    """返回 (meta, 缓存的 timeline.m4a 路径)；不存在或 schema 不符则 None。"""
    m4a, meta_p = audio_cache_paths(base, key)
    if not m4a.is_file() or not meta_p.is_file():
        return None
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if int(meta.get("schema", 0)) != CACHE_SCHEMA_VERSION:
        return None
    return meta, m4a


def save_audio_cache(
    base: Path,
    key: str,
    src_timeline: Path,
    meta: dict[str, Any],
) -> None:
    m4a, meta_p = audio_cache_paths(base, key)
    m4a.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_timeline, m4a)
    payload = {**meta, "schema": CACHE_SCHEMA_VERSION, "stamp": pipeline_cache_stamp(None)}
    meta_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def try_load_video_cache(
    base: Path,
    key: str,
    out_part: Path,
) -> bool:
    mp4, meta_p = video_cache_paths(base, key)
    if not mp4.is_file() or not meta_p.is_file():
        return False
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if int(meta.get("schema", 0)) != CACHE_SCHEMA_VERSION:
        return False
    shutil.copy2(mp4, out_part)
    return True


def save_video_cache(base: Path, key: str, src_part: Path, duration: float) -> None:
    mp4, meta_p = video_cache_paths(base, key)
    mp4.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_part, mp4)
    meta_p.write_text(
        json.dumps(
            {
                "schema": CACHE_SCHEMA_VERSION,
                "stamp": pipeline_cache_stamp(None),
                "duration": duration,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def try_load_bridge_cache(
    base: Path,
    key: str,
    out_v: Path,
    out_a: Path,
) -> bool:
    bv, ba, meta_p = bridge_cache_paths(base, key)
    if not bv.is_file() or not ba.is_file() or not meta_p.is_file():
        return False
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if int(meta.get("schema", 0)) != CACHE_SCHEMA_VERSION:
        return False
    shutil.copy2(bv, out_v)
    shutil.copy2(ba, out_a)
    return True


def save_bridge_cache(
    base: Path,
    key: str,
    src_v: Path,
    src_a: Path,
    bdur: float,
) -> None:
    bv, ba, meta_p = bridge_cache_paths(base, key)
    bv.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_v, bv)
    shutil.copy2(src_a, ba)
    meta_p.write_text(
        json.dumps(
            {
                "schema": CACHE_SCHEMA_VERSION,
                "stamp": pipeline_cache_stamp(None),
                "bdur": bdur,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def visual_plan_to_jsonable(plan: list[dict]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in plan:
        d: dict[str, Any] = {}
        for k, v in p.items():
            if k == "path" and hasattr(v, "resolve"):
                d[k] = str(Path(v).resolve())
            else:
                d[k] = v
        out.append(d)
    return out


def visual_plan_from_jsonable(data: list[dict]) -> list[dict]:
    out: list[dict] = []
    for p in data:
        q = dict(p)
        if "path" in q and isinstance(q["path"], str):
            q["path"] = Path(q["path"])
        out.append(q)
    return out
