#!/usr/bin/env python3
"""
MiniMax 开放平台：音色快速复刻相关 HTTP API 封装。

- 文件上传：POST /v1/files/upload（purpose=voice_clone）
- 快速复刻：POST /v1/voice_clone；请求体默认内置于脚本（file_id / clone_prompt 等），**voice_id 按日自动生成**（`yangyong-YYYY-MMM-DD-####`），仅需在命令行传入试听文案 `text`；可选 `--from-json` 覆盖整段 JSON。成功且含 `demo_audio` 时默认下载到 `minimax/voice/minimax_clone_<voice_id>.mp3`（可用 `-o` / `--no-save`）

鉴权（优先级从高到低）：
  1) 环境变量 MINIMAX_API_KEY / MINIMAX_API_TOKEN（已设置则不再读文件）
  2) 文件 account/minimax.env（相对 video-work 根目录），或 MINIMAX_ENV_FILE 指向的绝对/相对路径（含 API Key 与口播风格 A/B 的 MINIMAX_CLONE_*）

HTTPS 证书（避免 CERTIFICATE_VERIFY_FAILED / self-signed in chain）：
  - 默认：`ssl.create_default_context()`，并叠加 `certifi` 的 Mozilla CA 包（需 pip install -r requirements.txt）
  - 企业代理：将代理/公司根证书导出为 PEM，在 minimax.env 中设置
    MINIMAX_SSL_CA_BUNDLE=account/your-corp-ca.pem（相对路径相对 video-work）
    或与标准变量 SSL_CERT_FILE 二选一（绝对路径或相对 video-work）
  - 仅调试：MINIMAX_SSL_INSECURE=1 关闭校验（不推荐）

勿将 minimax.env 提交到 Git（见仓库 .gitignore）。
文档：https://platform.minimaxi.com/docs/api-reference/voice-cloning-intro
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import math
import mimetypes
import os
import re
import secrets
import ssl
import sys
import time
import uuid
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIR / "common") not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR / "common"))
from paths import MINIMAX_VOICE_DIR  # noqa: E402

DEFAULT_API_BASE = "https://api.minimaxi.com"

# ---------- 默认复刻请求（与开放平台 POST body 一致；仅 text 由命令行传入）----------
# file_id / clone_prompt：口播风格 A 用 MINIMAX_CLONE_*，风格 B 用 MINIMAX_CLONE_B_*（MINIMAX_CLONE_STYLE=B）；
# 亦可单独用环境变量覆盖。voice_id 默认每次自动生成：yangyong-YYYY-MMM-DD-####；
# 固定手动指定 voice_id 可设 MINIMAX_CLONE_VOICE_ID（A/B 共用）；不设则每次自动生成。

_MONTH_EN = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def generated_clone_voice_id() -> str:
    """yangyong-YYYY-MMM-DD-####：首字符为字母，含日期与随机四位数，降低 voice_id 冲突。"""
    now = datetime.now()
    mmm = _MONTH_EN[now.month - 1]
    tail = secrets.randbelow(10000)
    return f"yangyong-{now.year}-{mmm}-{now.day:02d}-{tail:04d}"


def _clone_style() -> str:
    """MINIMAX_CLONE_STYLE=A|B，未设或非法时按 A。"""
    load_minimax_env_from_file()
    s = os.environ.get("MINIMAX_CLONE_STYLE", "A").strip().upper()
    return s if s in ("A", "B") else "A"


def _clone_static_fields_from_env() -> tuple[int, dict[str, int | str]]:
    """file_id + clone_prompt，与 voice_clone 请求一致（供 body 与缓存指纹共用）。"""
    load_minimax_env_from_file()
    style = _clone_style()
    if style == "B":
        fid = os.environ.get("MINIMAX_CLONE_B_FILE_ID", "").strip()
        pa = os.environ.get("MINIMAX_CLONE_B_PROMPT_AUDIO", "").strip()
        pt = os.environ.get("MINIMAX_CLONE_B_PROMPT_TEXT", "").strip()
        label = "口播风格 B"
        hint = (
            "MINIMAX_CLONE_B_FILE_ID、MINIMAX_CLONE_B_PROMPT_AUDIO、MINIMAX_CLONE_B_PROMPT_TEXT"
        )
    else:
        fid = os.environ.get("MINIMAX_CLONE_FILE_ID", "").strip()
        pa = os.environ.get("MINIMAX_CLONE_PROMPT_AUDIO", "").strip()
        pt = os.environ.get("MINIMAX_CLONE_PROMPT_TEXT", "").strip()
        label = "口播风格 A"
        hint = "MINIMAX_CLONE_FILE_ID、MINIMAX_CLONE_PROMPT_AUDIO、MINIMAX_CLONE_PROMPT_TEXT"
    if not fid or not pa or not pt:
        raise SystemExit(
            f"缺少 voice_clone 复刻参数（{label}，MINIMAX_CLONE_STYLE={style}）："
            "请在 video-work/account/minimax.env 中配置\n"
            f"  {hint}\n"
            "或在环境中设置上述变量后再运行。"
        )
    clone_prompt: dict[str, int | str] = {
        "prompt_audio": int(pa),
        "prompt_text": pt,
    }
    return int(fid), clone_prompt


def voice_clone_identity_for_cache(first_text: str) -> dict[str, Any]:
    """不含 voice_id，与 `voice_clone_body_for_demo` 中除 voice_id 外字段一致，供编排脚本做复刻缓存指纹。"""
    t = str(first_text).strip()
    if not t:
        raise SystemExit("试听文案 text 不能为空")
    file_id, clone_prompt = _clone_static_fields_from_env()
    return {
        "file_id": file_id,
        "clone_prompt": clone_prompt,
        "text": t,
        "model": "speech-2.8-hd",
        "need_noise_reduction": False,
        "need_volume_normalization": False,
        "aigc_watermark": False,
    }


def voice_clone_body_for_demo(
    text: str,
    *,
    voice_id: str | None = None,
) -> dict[str, Any]:
    """组装 voice_clone 请求体：`text` 为试听口播文案；`voice_id` 可显式传入（与编排脚本共用同一 ID）。"""
    t = str(text).strip()
    if not t:
        raise SystemExit("试听文案 text 不能为空")
    vid_arg = (voice_id or "").strip()
    vid_env = os.environ.get("MINIMAX_CLONE_VOICE_ID", "").strip()
    file_id, clone_prompt = _clone_static_fields_from_env()
    voice_id_res = vid_arg or vid_env or generated_clone_voice_id()
    return {
        "file_id": file_id,
        "voice_id": voice_id_res,
        "clone_prompt": clone_prompt,
        "text": t,
        "model": "speech-2.8-hd",
        "need_noise_reduction": False,
        "need_volume_normalization": False,
        "aigc_watermark": False,
    }


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def _resolve_ssl_ca_path() -> Path | None:
    """MINIMAX_SSL_CA_BUNDLE 或 SSL_CERT_FILE，相对路径相对 video-work。"""
    load_minimax_env_from_file()
    for key in ("MINIMAX_SSL_CA_BUNDLE", "SSL_CERT_FILE"):
        raw = os.environ.get(key, "").strip()
        if not raw:
            continue
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = (video_work_root() / p).resolve()
        else:
            p = p.resolve()
        return p
    return None


def minimax_ssl_context() -> ssl.SSLContext:
    """MiniMax HTTPS 用 SSL 上下文：默认可信链 + certifi + 可选企业 CA；MINIMAX_SSL_INSECURE=1 时关闭校验。"""
    if _env_flag("MINIMAX_SSL_INSECURE"):
        return ssl._create_unverified_context()
    ctx = ssl.create_default_context()
    try:
        import certifi

        ctx.load_verify_locations(cafile=certifi.where())
    except ImportError:
        pass
    ca_path = _resolve_ssl_ca_path()
    if ca_path is not None:
        if ca_path.is_file():
            try:
                ctx.load_verify_locations(cafile=str(ca_path))
            except OSError as e:
                print(f"警告: 无法加载 CA 文件 {ca_path}: {e}", file=sys.stderr)
        else:
            print(
                f"警告: MINIMAX_SSL_CA_BUNDLE / SSL_CERT_FILE 不是有效文件: {ca_path}",
                file=sys.stderr,
            )
    return ctx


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
        "。若反复出现，请先检查代理/VPN/公司网关；证书链问题可在 account/minimax.env "
        "配置 MINIMAX_SSL_CA_BUNDLE=account/your-corp-ca.pem，"
        "或安装/更新 certifi（python3 -m pip install -U certifi）。"
        "仅可信网络临时调试可设 MINIMAX_SSL_INSECURE=1"
    )


def _url_error_is_transient(reason: object) -> bool:
    """TLS/链路偶发半开或对端重置，短退避重试通常可恢复。"""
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
            "timed out",
            "timeout",
        )
    )


def video_work_root() -> Path:
    """video-work 根目录（本文件位于 scripts/minimax/）。"""
    return Path(__file__).resolve().parents[2]


def load_minimax_env_from_file() -> None:
    """从 account/minimax.env 或 MINIMAX_ENV_FILE 解析 KEY=value，仅填充尚未设置的环境变量。"""
    custom = os.environ.get("MINIMAX_ENV_FILE", "").strip()
    if custom:
        path = Path(custom).expanduser()
        if not path.is_absolute():
            path = (video_work_root() / path).resolve()
    else:
        path = video_work_root() / "account" / "minimax.env"
    if not path.is_file():
        return
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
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
        voice_env_ok = key == "MINIMAX_TTS_VOICE_ID" or key.startswith(
            "MINIMAX_TTS_VOICE_ID_"
        )
        if (
            key
            in (
                "MINIMAX_API_KEY",
                "MINIMAX_API_TOKEN",
                "MINIMAX_API_BASE",
                "MINIMAX_SSL_CA_BUNDLE",
                "SSL_CERT_FILE",
                "MINIMAX_CLONE_STYLE",
                "MINIMAX_CLONE_FILE_ID",
                "MINIMAX_CLONE_PROMPT_AUDIO",
                "MINIMAX_CLONE_PROMPT_TEXT",
                "MINIMAX_CLONE_VOICE_ID",
                "MINIMAX_CLONE_B_FILE_ID",
                "MINIMAX_CLONE_B_PROMPT_AUDIO",
                "MINIMAX_CLONE_B_PROMPT_TEXT",
            )
            or voice_env_ok
        ) and val:
            os.environ.setdefault(key, val)


def api_base() -> str:
    load_minimax_env_from_file()
    return os.environ.get("MINIMAX_API_BASE", DEFAULT_API_BASE).strip().rstrip("/")


def t2a_v2_endpoint_url() -> str:
    """与 ``t2a_v2_to_mp3`` 相同的 POST 目标（含 ``MINIMAX_API_BASE``）。"""
    return f"{api_base()}/v1/t2a_v2"


def api_key() -> str:
    load_minimax_env_from_file()
    k = os.environ.get("MINIMAX_API_KEY") or os.environ.get("MINIMAX_API_TOKEN") or ""
    k = str(k).strip()
    if not k:
        raise SystemExit(
            "未找到 API Key：请设置环境变量 MINIMAX_API_KEY，"
            "或在 video-work/account/minimax.env 中配置（一行：MINIMAX_API_KEY=...）。"
        )
    return k


def _request_json(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    timeout_sec: float = 120.0,
    attempts: int = 3,
) -> dict[str, Any]:
    url = f"{api_base()}{path}"
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    headers = {
        "Authorization": f"Bearer {api_key()}",
        "Content-Type": "application/json",
    }
    req = Request(url, data=data, headers=headers, method=method.upper())
    ctx = minimax_ssl_context()
    max_attempts = max(1, int(attempts))
    last_error: BaseException | None = None
    raw = ""
    for attempt in range(max_attempts):
        try:
            with urlopen(req, timeout=timeout_sec, context=ctx) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            break
        except HTTPError as e:
            try:
                raw = e.read().decode("utf-8", errors="replace")
            except OSError:
                raw = str(e)
            raise SystemExit(f"HTTP {e.code} {path}: {raw}") from e
        except URLError as e:
            last_error = e
            if attempt < max_attempts - 1 and _url_error_is_transient(e.reason):
                wait_sec = 0.5 + 0.75 * float(attempt)
                print(
                    f"MiniMax 请求暂时失败，{wait_sec:.1f}s 后重试 "
                    f"({attempt + 1}/{max_attempts}) {path}: {e.reason}",
                    file=sys.stderr,
                )
                time.sleep(wait_sec)
                continue
            hint = _ssl_failure_hint(e.reason)
            raise SystemExit(f"请求失败 {path}: {e}{hint}") from e
        except (HTTPException, ConnectionError, TimeoutError) as e:
            # 响应体在读取过程中被对端截断（如 IncompleteRead / RemoteDisconnected）：
            # T2A v2 把音频以 hex 内联在 JSON 里，包体很大，弱网下半开/重置较常见，短退避重试通常可恢复。
            last_error = e
            if attempt < max_attempts - 1:
                wait_sec = 0.5 + 0.75 * float(attempt)
                print(
                    f"MiniMax 响应在读取中被中断（{type(e).__name__}），{wait_sec:.1f}s 后重试 "
                    f"({attempt + 1}/{max_attempts}) {path}: {e}",
                    file=sys.stderr,
                )
                time.sleep(wait_sec)
                continue
            raise SystemExit(
                f"请求失败 {path}: {type(e).__name__}: {e}"
                "（响应在读取中被中断；已重试仍失败，请稍后重试或检查网络/代理）"
            ) from e
    else:
        if last_error is not None:
            reason = getattr(last_error, "reason", last_error)
            hint = _ssl_failure_hint(reason)
            raise SystemExit(f"请求失败 {path}: {last_error}{hint}") from last_error
        raise SystemExit(f"请求失败 {path}: 未知网络错误")
    try:
        out: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError:
        raise SystemExit(f"非 JSON 响应 {path}: {raw[:800]}")
    return out


def upload_voice_clone_file(
    file_path: str | Path,
    *,
    purpose: str = "voice_clone",
    timeout_sec: float = 300.0,
) -> int:
    """上传文件到 /v1/files/upload，返回 file_id（整数）。默认 purpose=voice_clone（待复刻主音频）。"""
    path = Path(file_path).expanduser().resolve()
    if not path.is_file():
        raise SystemExit(f"文件不存在: {path}")
    mime, _ = mimetypes.guess_type(path.name)
    if not mime:
        mime = "application/octet-stream"

    boundary = f"----minimaxBoundary{uuid.uuid4().hex}"
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="purpose"\r\n'
        f"\r\n"
        f"{purpose}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{path.name}"\r\n'
        f"Content-Type: {mime}\r\n"
        f"\r\n"
    ).encode("utf-8")
    tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
    body = head + path.read_bytes() + tail

    url = f"{api_base()}/v1/files/upload"
    req = Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key()}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    ctx = minimax_ssl_context()
    try:
        with urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        try:
            raw = e.read().decode("utf-8", errors="replace")
        except OSError:
            raw = str(e)
        raise SystemExit(f"HTTP {e.code} upload: {raw}") from e
    except URLError as e:
        raise SystemExit(f"上传失败: {e}") from e

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        raise SystemExit(f"上传响应非 JSON: {raw[:800]}")

    base = payload.get("base_resp") or {}
    if int(base.get("status_code", -1)) != 0:
        raise SystemExit(f"上传失败: {json.dumps(payload, ensure_ascii=False)}")

    fobj = payload.get("file") or {}
    fid = fobj.get("file_id")
    if fid is None:
        raise SystemExit(f"响应无 file.file_id: {json.dumps(payload, ensure_ascii=False)}")
    return int(fid)


def voice_clone(body: dict[str, Any]) -> dict[str, Any]:
    """POST /v1/voice_clone，body 与开放平台文档一致。"""
    return _request_json("POST", "/v1/voice_clone", body, timeout_sec=300.0)


def _float_setting(v: Any, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    return x


# 开放平台 T2A voice_setting.emotion（与文档枚举一致；未设置则由模型按文案自动选）
T2A_VOICE_EMOTIONS = frozenset(
    {
        "happy",
        "sad",
        "angry",
        "fearful",
        "disgusted",
        "surprised",
        "calm",
        "fluent",
        "whisper",
    }
)


def _emotion_from_cfg(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    if s not in T2A_VOICE_EMOTIONS:
        raise SystemExit(
            "T2A minimax.emotion 无效: {!r}；须为开放平台 voice_setting.emotion 枚举之一: {}；"
            "省略该字段则按文案自动选情绪。".format(s, ", ".join(sorted(T2A_VOICE_EMOTIONS)))
        )
    return s


def minimax_voice_setting_from_cfg(
    minimax: dict | None,
) -> tuple[float, float, float, str | None]:
    """解析根级 ``minimax`` 中与开放平台 ``voice_setting`` 一致的字段。

    返回 ``(speed, vol, pitch, emotion)``；数值按文档区间钳制；``emotion`` 为 ``None`` 时不写入请求体。
    """
    if not isinstance(minimax, dict):
        return (1.0, 1.0, 0.0, None)
    spd = _float_setting(minimax.get("speed", 1.0), 1.0)
    vol = _float_setting(minimax.get("vol", 1.0), 1.0)
    pit = _float_setting(minimax.get("pitch", 0.0), 0.0)
    # 与 platform.minimax.io speech-t2a-http 文档一致
    spd = max(0.5, min(2.0, spd))
    vol = max(0.01, min(10.0, vol))
    pit = max(-12.0, min(12.0, pit))
    emo = _emotion_from_cfg(minimax.get("emotion"))
    return (spd, vol, pit, emo)


def minimax_pronunciation_dict_from_cfg(
    minimax: dict | None,
) -> dict[str, Any] | None:
    """解析根级 ``minimax.pronunciation_dict``（开放平台 T2A 注音词典）。

    期望形如 ``{"tone": ["这一段/(zhe4)(yi2)(duan4)", ...]}``；无效或空则返回 ``None``。
    """
    if not isinstance(minimax, dict):
        return None
    raw = minimax.get("pronunciation_dict")
    if not isinstance(raw, dict):
        return None
    tone = raw.get("tone")
    if not isinstance(tone, list):
        return None
    rules: list[str] = []
    for item in tone:
        s = str(item).strip()
        if s:
            rules.append(s)
    if not rules:
        return None
    return {"tone": rules}


def t2a_v2_to_mp3(
    text: str,
    voice_id: str,
    dest: str | Path,
    *,
    model: str = "speech-2.8-hd",
    speed: float = 1.0,
    vol: float = 1.0,
    pitch: float = 0.0,
    emotion: str | None = None,
    pronunciation_dict: dict[str, Any] | None = None,
    timeout_sec: float = 600.0,
) -> Path:
    """同步语音合成 POST /v1/t2a_v2，将返回的音频写入 MP3（hex 或 base64）。

    ``speed`` / ``vol`` / ``pitch`` / ``emotion`` 与开放平台 ``voice_setting`` 一致；也可通过
    ``minimax_voice_setting_from_cfg`` 从根配置解析后传入。
    ``pronunciation_dict`` 与开放平台同名字段一致（如中文 ``原文/(pin1)(yin1)``）。
    请求体只附带本段正文命中的 tone 规则（与 T2A 指纹过滤一致）。
    """
    try:
        from minimax_voice_cache import applicable_pronunciation_dict
    except ImportError:  # scripts/ 作包根时（pipeline_07 等）
        from minimax.minimax_voice_cache import applicable_pronunciation_dict

    t = str(text).strip()
    if not t:
        raise SystemExit("T2A 文本为空")
    vid = str(voice_id).strip()
    if not vid:
        raise SystemExit("T2A voice_id 为空")
    spd, vo, pit, emo = minimax_voice_setting_from_cfg(
        {"speed": speed, "vol": vol, "pitch": pitch, "emotion": emotion}
    )
    out = Path(dest).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    voice_setting: dict[str, Any] = {
        "voice_id": vid,
        "speed": spd,
        "vol": vo,
        "pitch": int(round(pit)),
    }
    if emo:
        voice_setting["emotion"] = emo
    body: dict[str, Any] = {
        "model": model,
        "text": t,
        "stream": False,
        "voice_setting": voice_setting,
        "audio_setting": {
            "sample_rate": 32000,
            "bitrate": 128000,
            "format": "mp3",
            "channel": 1,
        },
        "subtitle_enable": False,
    }
    applicable = applicable_pronunciation_dict(t, pronunciation_dict)
    if applicable is not None:
        body["pronunciation_dict"] = applicable
    raw = _request_json("POST", "/v1/t2a_v2", body, timeout_sec=timeout_sec)
    base = raw.get("base_resp") or {}
    if int(base.get("status_code", -1)) != 0:
        raise SystemExit(f"T2A 失败: {json.dumps(raw, ensure_ascii=False)[:2500]}")
    data = raw.get("data") or {}
    audio_field = data.get("audio")
    if audio_field is None:
        raise SystemExit(f"T2A 响应无 data.audio: {json.dumps(raw, ensure_ascii=False)[:1500]}")
    if not isinstance(audio_field, str):
        raise SystemExit("T2A data.audio 须为字符串")
    s = re.sub(r"\s+", "", audio_field.strip())
    try:
        buf = bytes.fromhex(s)
    except ValueError:
        try:
            buf = base64.b64decode(audio_field.strip())
        except (binascii.Error, ValueError) as e:
            raise SystemExit(f"T2A 音频无法解码（hex/base64）: {e}") from e
    out.write_bytes(buf)
    return out


def download_http_to_file(url: str, dest: Path, *, timeout_sec: float = 120.0) -> None:
    """GET 下载二进制（如 demo_audio 签名 URL）；目录不存在则创建。"""
    dest = dest.expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = Request(url, method="GET", headers={"User-Agent": "pipeline_05_minimax_voice.py"})
    ctx = minimax_ssl_context()
    try:
        with urlopen(req, timeout=timeout_sec, context=ctx) as resp:
            data = resp.read()
    except (HTTPError, URLError) as e:
        raise SystemExit(f"下载失败 {url[:120]}… : {e}") from e
    dest.write_bytes(data)


def _safe_filename_segment(s: str) -> str:
    s = re.sub(r"[^\w\-.]+", "_", s.strip(), flags=re.ASCII)
    return s[:120] if s else "clip"


def default_clone_demo_path(body: dict[str, Any]) -> Path:
    vid = str(body.get("voice_id") or "voice").strip()
    name = f"minimax_clone_{_safe_filename_segment(vid)}.mp3"
    return video_work_root() / MINIMAX_VOICE_DIR / name


def save_clone_demo_audio(
    response: dict[str, Any],
    body: dict[str, Any],
    *,
    dest: Path | None,
    no_save: bool,
) -> Path | None:
    """成功且含 demo_audio 时写入本地；返回保存路径或 None。"""
    if no_save:
        return None
    base = response.get("base_resp") or {}
    if int(base.get("status_code", -1)) != 0:
        return None
    url = str(response.get("demo_audio") or "").strip()
    if not url:
        return None
    out = dest if dest is not None else default_clone_demo_path(body)
    download_http_to_file(url, out)
    return out


def _cmd_upload(ns: argparse.Namespace) -> None:
    fid = upload_voice_clone_file(ns.file, purpose=ns.purpose)
    print(fid)


def _cmd_clone(ns: argparse.Namespace) -> None:
    jf = getattr(ns, "from_json", None)
    tx = getattr(ns, "text", None)
    if jf and tx is not None and str(tx).strip():
        raise SystemExit("请只使用其一：试听文案 TEXT，或 --from-json PATH")
    if jf:
        path = Path(jf).expanduser().resolve()
        if not path.is_file():
            raise SystemExit(f"找不到 JSON: {path}")
        body = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(body, dict):
            raise SystemExit("JSON 根须为对象")
    else:
        t = getattr(ns, "text", None)
        if t is None or not str(t).strip():
            raise SystemExit(
                "请传入试听文案，例如：python3 scripts/minimax/pipeline_05_minimax_voice.py clone '你好，我是杨六郎'\n"
                "或使用完整请求：python3 scripts/minimax/pipeline_05_minimax_voice.py clone --from-json path/to/body.json"
            )
        body = voice_clone_body_for_demo(str(t))
    _vid = str(body.get("voice_id", "")).strip()
    if _vid:
        print(f"voice_id: {_vid}", file=sys.stderr)
    out = voice_clone(body)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    base = out.get("base_resp") or {}
    if int(base.get("status_code", -1)) != 0:
        sys.exit(1)
    dest_arg = getattr(ns, "output", None)
    dest_path = Path(dest_arg).expanduser().resolve() if dest_arg else None
    no_save = bool(getattr(ns, "no_save", False))
    saved = save_clone_demo_audio(out, body, dest=dest_path, no_save=no_save)
    if saved is not None:
        rel = saved
        try:
            rel = saved.relative_to(video_work_root())
        except ValueError:
            pass
        print(f"已保存试听音频: {rel}", file=sys.stderr)


def main() -> None:
    p = argparse.ArgumentParser(description="MiniMax 音色复刻 API 封装")
    sub = p.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("upload", help="上传文件，打印 file_id")
    u.add_argument("file", type=str, help="本地音频路径（mp3/m4a/wav）")
    u.add_argument(
        "--purpose",
        type=str,
        default="voice_clone",
        help="multipart purpose，默认 voice_clone（见开放平台文件上传说明）",
    )
    u.set_defaults(func=_cmd_upload)

    c = sub.add_parser(
        "clone",
        help="快速复刻：使用 minimax.env 中口播风格（MINIMAX_CLONE_STYLE=A|B）的 file_id/clone_prompt，只需传试听文案",
    )
    c.add_argument(
        "text",
        nargs="?",
        default=None,
        metavar="TEXT",
        help="试听口播文案（与 --from-json 二选一）",
    )
    c.add_argument(
        "--from-json",
        dest="from_json",
        default=None,
        metavar="PATH",
        help="改用完整 JSON 请求体文件（高级用法，与 TEXT 二选一）",
    )
    c.add_argument(
        "-o",
        "--output",
        type=str,
        default=None,
        help="将返回的 demo_audio 保存到此路径（默认 minimax/voice/minimax_clone_<voice_id>.mp3）",
    )
    c.add_argument(
        "--no-save",
        action="store_true",
        help="不下载保存 demo_audio",
    )
    c.set_defaults(func=_cmd_clone)

    ns = p.parse_args()
    ns.func(ns)


if __name__ == "__main__":
    main()
