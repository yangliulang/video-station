"""
MiniMax T2A 增量缓存（及可选的复刻缓存工具函数，供 pipeline_05 等使用）：指纹未变时跳过 t2a_v2。

``pipeline_06``：``--no-minimax-cache`` / ``MINIMAX_VOICE_CACHE=0`` 仅关闭**读侧车跳过 API**；
远程合成成功后仍会 ``save_t2a_sidecar``，供下次开启缓存时命中。

`local_tts_debug` 本机 TTS（edge_tts / say 等）使用同一套开关与 stamp：口播文案 + 合并后的分镜
`tts` 参数指纹未变且输出 m4a 存在时跳过重新合成；sidecar 为 `*.m4a.local_tts.meta.json`。

与成片 `render.cache` 不同项；本模块与 `render.cache` 相互独立。

指纹变更或 bump `MINIMAX_VOICE_CACHE_STAMP` 时旧缓存自动失效。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

_SCRIPTS = Path(__file__).resolve().parents[1]
if str(_SCRIPTS / "common") not in sys.path:
    sys.path.insert(0, str(_SCRIPTS / "common"))
from paths import DEFAULT_MINIMAX_CACHE_DIR_REL  # noqa: E402

MINIMAX_VOICE_CACHE_SCHEMA = 1
# 2026-08-06：pronunciation_dict 按正文命中原文入指纹（改单条注音不再整期失效）
MINIMAX_VOICE_CACHE_STAMP = "mvc2026-08-06a"


def _sha256_json(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _tone_rule_original(rule: str) -> str | None:
    """解析 ``原文/替换``（只按第一个 ``/`` 切开）；无效则返回 None。"""
    s = str(rule).strip()
    if not s or "/" not in s:
        return None
    original, _sep, _rest = s.partition("/")
    original = original.strip()
    return original or None


def applicable_pronunciation_dict(
    text: str,
    pronunciation_dict: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """只保留本段正文能命中的 tone 规则（左侧原文为 text 子串）。

    未命中规则对 MiniMax 为 no-op，不应进入该段 T2A 指纹 / 请求体，
    否则改一条注音会让整期分镜缓存失效。
    """
    if not isinstance(pronunciation_dict, dict):
        return None
    tone = pronunciation_dict.get("tone")
    if not isinstance(tone, list) or not tone:
        return None
    body = str(text)
    hit: list[str] = []
    for item in tone:
        rule = str(item).strip()
        if not rule:
            continue
        original = _tone_rule_original(rule)
        if original is None:
            continue
        if original in body:
            hit.append(rule)
    if not hit:
        return None
    return {"tone": hit}


def minimax_cache_enabled(cfg: dict, argv: list[str]) -> bool:
    if "--no-minimax-cache" in argv:
        return False
    if os.environ.get("MINIMAX_VOICE_CACHE", "").strip().lower() in ("0", "false", "no"):
        return False
    mx = cfg.get("minimax")
    if not isinstance(mx, dict):
        return True
    c = mx.get("cache")
    if not isinstance(c, dict):
        return True
    return bool(c.get("enabled", True))


def minimax_cache_root(cfg: dict, video_work: Path) -> Path:
    mx = cfg.get("minimax") if isinstance(cfg.get("minimax"), dict) else {}
    c = mx.get("cache") if isinstance(mx.get("cache"), dict) else {}
    rel = str(c.get("dir") or "").strip() or DEFAULT_MINIMAX_CACHE_DIR_REL.as_posix()
    p = Path(rel)
    if not p.is_absolute():
        p = video_work / p
    return p.resolve()


def clone_cache_key(identity: dict[str, Any]) -> str:
    payload = {**identity, "kind": "voice_clone", "stamp": MINIMAX_VOICE_CACHE_STAMP}
    return _sha256_json(payload)


def clone_meta_path(cache_root: Path, key: str) -> Path:
    return cache_root / "clone" / key / "meta.json"


def try_load_clone_voice_id(cache_root: Path, identity: dict[str, Any]) -> str | None:
    key = clone_cache_key(identity)
    meta_p = clone_meta_path(cache_root, key)
    if not meta_p.is_file():
        return None
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if int(meta.get("schema", 0)) != MINIMAX_VOICE_CACHE_SCHEMA:
        return None
    if str(meta.get("stamp", "")) != MINIMAX_VOICE_CACHE_STAMP:
        return None
    vid = str(meta.get("voice_id") or "").strip()
    return vid or None


def save_clone_cache(cache_root: Path, identity: dict[str, Any], voice_id: str) -> None:
    key = clone_cache_key(identity)
    meta_p = clone_meta_path(cache_root, key)
    meta_p.parent.mkdir(parents=True, exist_ok=True)
    meta_p.write_text(
        json.dumps(
            {
                "schema": MINIMAX_VOICE_CACHE_SCHEMA,
                "stamp": MINIMAX_VOICE_CACHE_STAMP,
                "voice_id": str(voice_id).strip(),
                "clone_key": key,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def t2a_identity(
    text: str,
    voice_id: str,
    model: str,
    *,
    speed: float = 1.0,
    vol: float = 1.0,
    pitch: float = 0.0,
    emotion: str | None = None,
    pronunciation_dict: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """text 须为去钩口播（见 hook_markers.minimax_voice_cache_text）；与 is_mixin_timeline 无关。

    ``speed`` / ``vol`` / ``pitch`` / ``emotion`` 与 t2a_v2 ``voice_setting`` 一致；与默认值相同时不入指纹。
    ``pronunciation_dict`` 仅把**本段正文命中**的 tone 规则入指纹（见
    :func:`applicable_pronunciation_dict`）；改无关原文的注音不会让该段失效。
    """
    text_s = str(text).strip()
    out: dict[str, Any] = {
        "kind": "t2a_v2",
        "stamp": MINIMAX_VOICE_CACHE_STAMP,
        "text": text_s,
        "voice_id": str(voice_id).strip(),
        "model": str(model).strip() or "speech-2.8-hd",
    }
    if abs(float(speed) - 1.0) > 1e-9:
        out["speed"] = round(float(speed), 4)
    if abs(float(vol) - 1.0) > 1e-9:
        out["vol"] = round(float(vol), 4)
    if abs(float(pitch) - 0.0) > 1e-9:
        out["pitch"] = round(float(pitch), 4)
    if emotion:
        out["emotion"] = str(emotion).strip()
    applicable = applicable_pronunciation_dict(text_s, pronunciation_dict)
    if applicable is not None:
        out["pronunciation_dict"] = applicable
    return out


def t2a_cache_key(identity: dict[str, Any]) -> str:
    return _sha256_json(identity)


def t2a_sidecar_path(mp3: Path) -> Path:
    return mp3.with_name(mp3.name + ".minimax.meta.json")


def t2a_cache_miss_reason(mp3: Path, identity: dict[str, Any]) -> str | None:
    """若可命中磁盘 T2A 缓存返回 ``None``；否则返回简短原因（供 pipeline_06 stderr 排查）。

    命中条件与 :func:`try_skip_t2a` 一致：mp3 存在且足够大、侧车存在且 schema/stamp/fingerprint 与当前 identity 一致。
    """
    key = t2a_cache_key(identity)
    side = t2a_sidecar_path(mp3)
    if not mp3.is_file():
        return f"旁路 mp3 不存在（预期 {mp3.name}）"
    if mp3.stat().st_size < 32:
        return f"旁路 mp3 过小(<32B)，疑似损坏：{mp3.name}"
    if not side.is_file():
        return (
            f"缺少侧车 {side.name}（旧版本流水线未写侧车、手动删除、或 mp3 从别处拷贝未带 meta）"
        )
    try:
        meta = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return f"侧车 JSON 无效 {side.name}: {exc}"
    if int(meta.get("schema", 0)) != MINIMAX_VOICE_CACHE_SCHEMA:
        return f"侧车 schema 过期（当前要求 {MINIMAX_VOICE_CACHE_SCHEMA}）"
    if str(meta.get("stamp", "")) != MINIMAX_VOICE_CACHE_STAMP:
        return f"侧车 stamp 过期（当前 {MINIMAX_VOICE_CACHE_STAMP!r}；代码升级后需重跑 T2A 以刷新侧车）"
    old_fp = str(meta.get("fingerprint", ""))
    if old_fp != key:
        return (
            "指纹不一致：voice_id / model / speed·vol·pitch·emotion / 适用注音规则 "
            "或去钩正文与生成该 mp3 时不一致"
        )
    return None


def try_skip_t2a(mp3: Path, identity: dict[str, Any]) -> bool:
    return t2a_cache_miss_reason(mp3, identity) is None


def save_t2a_sidecar(mp3: Path, identity: dict[str, Any]) -> None:
    key = t2a_cache_key(identity)
    side = t2a_sidecar_path(mp3)
    side.write_text(
        json.dumps(
            {
                "schema": MINIMAX_VOICE_CACHE_SCHEMA,
                "stamp": MINIMAX_VOICE_CACHE_STAMP,
                "fingerprint": key,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def local_tts_sidecar_path(m4a: Path) -> Path:
    """与输出 m4a 同目录，后缀 `.local_tts.meta.json`。"""
    return m4a.with_name(m4a.name + ".local_tts.meta.json")


def local_tts_identity(text: str, scene_tts: dict[str, Any]) -> dict[str, Any]:
    """本机 edge_tts / say 等：文案 + 合并后的分镜 TTS 参数未变则可复用。"""
    tts_sorted = {k: scene_tts.get(k) for k in sorted(scene_tts.keys())}
    return {
        "kind": "local_tts",
        "stamp": MINIMAX_VOICE_CACHE_STAMP,
        "text": str(text).strip(),
        "tts": tts_sorted,
    }


def local_tts_cache_key(identity: dict[str, Any]) -> str:
    return _sha256_json(identity)


def try_skip_local_tts(m4a: Path, identity: dict[str, Any]) -> bool:
    key = local_tts_cache_key(identity)
    side = local_tts_sidecar_path(m4a)
    if not m4a.is_file() or m4a.stat().st_size < 32:
        return False
    if not side.is_file():
        return False
    try:
        meta = json.loads(side.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if int(meta.get("schema", 0)) != MINIMAX_VOICE_CACHE_SCHEMA:
        return False
    if str(meta.get("stamp", "")) != MINIMAX_VOICE_CACHE_STAMP:
        return False
    return str(meta.get("fingerprint", "")) == key


def save_local_tts_sidecar(m4a: Path, identity: dict[str, Any]) -> None:
    key = local_tts_cache_key(identity)
    side = local_tts_sidecar_path(m4a)
    side.write_text(
        json.dumps(
            {
                "schema": MINIMAX_VOICE_CACHE_SCHEMA,
                "stamp": MINIMAX_VOICE_CACHE_STAMP,
                "fingerprint": key,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
