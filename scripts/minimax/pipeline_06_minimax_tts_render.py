#!/usr/bin/env python3
"""
MiniMax + 成片编排：按分镜 T2A 生成 MP3 → 写入 scenes[].audio → 调用 pipeline_07_render_video。
本脚本不调用 voice_clone；音色须在 MiniMax 侧先创建好，再通过下面任一方式提供 voice_id。

用法（在 video-work/ 下）：
  python3 scripts/minimax/pipeline_06_minimax_tts_render.py scene/pipeline_yangyong_minimax_test.json5

根配置可选块 minimax：
  voice_id      MiniMax 音色 ID（可选；见下方优先级）
  model         T2A 模型，默认 speech-2.8-hd
  speed / vol / pitch / emotion   可选，与开放平台 t2a_v2 的 ``voice_setting`` 一致（emotion 见官方枚举；省略则自动）

环境变量（account/minimax.env 会加载 MINIMAX_TTS_VOICE_ID）：
  MINIMAX_TTS_VOICE_ID   与 minimax.voice_id 二选一即可；CLI --voice-id 优先
  MINIMAX_SSL_CA_BUNDLE  企业代理根证书 PEM 路径（可写进 account/minimax.env；相对路径相对 video-work）
  SSL_CERT_FILE            同上，标准变量，二选一
  MINIMAX_SSL_INSECURE=1   关闭证书校验（仅应急；正常应装 certifi + 上述 CA）
  MINIMAX_VOICE_CACHE=0  关闭 T2A「读侧车跳过 API」（等同 --no-minimax-cache）；远程合成成功后仍会写入 ``*.minimax.meta.json`` 供下次命中

根配置可选 minimax.cache：
  enabled   默认 true；为 false 时不复用 T2A 结果
  dir       缓存根目录，默认 voice/_cache（相对 video-work）

整段 T2A 缓存键只看 ``hook_markers.minimax_voice_cache_text``（去钩口播稿），**不看**
``hooks.*.is_mixin_timeline``（该字段仅 pipeline_07 使用）。插入仅叠层用的非 mixin 钩时，只要
去钩稿与已定稿一致，即继续命中 minimax.cache；改为 mixin、或改钩内字导致去钩稿变化，则按新稿
走缓存规则。成片侧 mixin 分段 T2A 另有独立缓存目录，与整段 MP3 指纹无关。

根级 `local_tts_debug`（可选）：为 true 时**不调用** MiniMax T2A，按根级 `tts` 在本机生成分镜 `audio`（m4a）及 bridge 口播；**未写 `tts.engine` 时默认 `edge_tts`**（与未开 debug 时一致；纯离线可显式写 `say`）。与 `pipeline_07` 行为一致。**本机 TTS 增量缓存**与 `minimax.cache` 同一套开关；调好后改回 false 再走远程 T2A。

分镜级 `scenes[].render_break`（可选）：为 true 时只处理从首镜到该镜（含）的分镜，其下分镜丢弃，
不跑 T2A、不写 audio、不调用成片（与 pipeline_07 行为一致，见 load_json_config.truncate_scenes_at_render_break）。
分镜级 `scenes[].render_continue`（可选）：为 true 时**跳过本分镜**（不写该镜 `audio`）。

T2A 缓存：**读路径**在 ``minimax.cache`` 开启且侧车指纹命中时跳过 t2a_v2；**写路径**在每次远程合成成功后
始终 ``save_t2a_sidecar``（与 ``--no-minimax-cache`` 解耦，强制远程仍会写侧车供下次用）。
未命中时 stderr 会打印 ``T2A：缓存未命中 · …`` 及具体原因。

分镜标题先读（scene_title 中 speak_before_body；旧稿 overlay_text 仍兼容）：与 pipeline_07 一致，对标题与正文分别调用
pipeline_05 的 t2a_v2_to_mp3，中间插入静音后拼接为单条 scenes[].audio，并写入 _scene_speech_intro_sec 等元数据供成片对齐字幕。
远程 T2A 时 stderr 会先打印 ``POST <t2a_v2 完整 URL>``（与 ``MINIMAX_API_BASE`` 一致），并在交互式终端显示等待动画直至响应返回。
`scenes[i].bridge_after` 含上述口播时：在本分镜 T2A 完成后另生成 `voice/{stem}_bridge_{i:03d}.mp3`，并写入 `bridge_after._pipeline_bridge_tts_mp3`；pipeline_07 优先用该音轨替代素材抽轨。

依赖：json5（与 pipeline 一致）、account/minimax.env 中的 API Key；拼接需本机 ffmpeg/ffprobe。
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS / "common"))
sys.path.insert(0, str(SCRIPTS / "minimax"))
sys.path.insert(0, str(SCRIPTS / "render"))

from hook_markers import minimax_voice_cache_text, strip_hook_markers  # noqa: E402

from paths import MINIMAX_VOICE_DIR  # noqa: E402
from term_style import (  # noqa: E402
    path_for_log,
    run_with_spinner,
    style_cache,
    style_dim,
    style_emphasis,
    style_heading,
    style_path,
    tty_spinner_stream,
)

from pipeline_07_render_video import (
    concat_audios,
    make_silence_m4a,
    merge_root_scene_title_defaults_into_scenes,
    merge_tts_for_scene,
    pause_before_body_extra_sec,
    synthesize_scene_narration_to_m4a,
    transform_text_for_tts,
)

from load_json_config import (  # noqa: E402
    dump_json_config,
    load_json_config,
    scene_skips_render_continue,
    truncate_scenes_at_render_break,
)
from minimax_voice_cache import (  # noqa: E402
    local_tts_identity,
    minimax_cache_enabled,
    save_local_tts_sidecar,
    save_t2a_sidecar,
    t2a_cache_miss_reason,
    t2a_identity,
    try_skip_local_tts,
)
from pipeline_05_minimax_voice import (  # noqa: E402
    load_minimax_env_from_file,
    minimax_pronunciation_dict_from_cfg,
    minimax_voice_setting_from_cfg,
    t2a_v2_endpoint_url,
    t2a_v2_to_mp3,
    video_work_root,
)


def _scene_narration(scene: dict[str, Any]) -> str:
    raw = scene.get("tts_text")
    if isinstance(raw, str) and raw.strip():
        return minimax_voice_cache_text(raw.strip())
    return minimax_voice_cache_text(str(scene.get("text", "")).strip())


def _resolve_scene_overlay_dict(scene: dict[str, Any]) -> dict[str, Any] | None:
    st = scene.get("scene_title")
    if isinstance(st, dict):
        return st
    ot = scene.get("overlay_text")
    if isinstance(ot, dict):
        return ot
    return None


def _speak_before_pair(scene: dict[str, Any]) -> tuple[str, str] | None:
    """scene_title.speak_before_body 为真时返回 (标题文案, 正文口播文案)；标题亦去钩以稳定 T2A 缓存。"""
    ov = _resolve_scene_overlay_dict(scene)
    if not isinstance(ov, dict):
        return None
    if not (ov.get("speak_before_body") or ov.get("narrate_title_first")):
        return None
    title = minimax_voice_cache_text(str(ov.get("text", "")).strip())
    body = _scene_narration(scene)
    if not title or not body:
        return None
    return (title, body)


def _bridge_after_speech_text(br: Any) -> str:
    """与 pipeline_07 烧录 bridge 字幕一致：subtitle / text / scene_title.text；去钩以与口播/TTS 缓存一致。"""
    if not isinstance(br, dict):
        return ""
    s = str(br.get("subtitle", br.get("text", ""))).strip()
    if s:
        return minimax_voice_cache_text(s)
    st = br.get("scene_title")
    if isinstance(st, dict):
        return minimax_voice_cache_text(str(st.get("text", "")).strip())
    return ""


def _ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe_bin() -> str:
    return shutil.which("ffprobe") or "ffprobe"


def _ffprobe_duration_sec(path: Path) -> float:
    r = subprocess.run(
        [
            _ffprobe_bin(),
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
    )
    if r.returncode != 0:
        raise SystemExit(f"ffprobe 失败 ({path}): {(r.stderr or r.stdout or '').strip()}")
    try:
        return float((r.stdout or "0").strip() or 0.0)
    except ValueError:
        return 0.0


def _make_silence_mp3(out: Path, duration_sec: float, *, sample_rate: int = 32000) -> None:
    if duration_sec <= 1e-6:
        raise SystemExit("静音时长须大于 0")
    ffmpeg = _ffmpeg_bin()
    r = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={sample_rate}:cl=mono",
            "-t",
            f"{duration_sec:.4f}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"生成静音 MP3 失败: {(r.stderr or r.stdout or '').strip()}")


def _concat_mp3_files(parts: list[Path], out: Path) -> None:
    if not parts:
        raise SystemExit("无 MP3 可拼接")
    if len(parts) == 1:
        shutil.copy2(parts[0], out)
        return
    ffmpeg = _ffmpeg_bin()
    ins: list[str] = []
    for p in parts:
        ins.extend(["-i", str(p)])
    n = len(parts)
    lab = "".join(f"[{i}:a]" for i in range(n))
    # FFmpeg 8.x：concat 输出 fltp 直送 libmp3lame 可能报 inadequate AVFrame plane padding /
    # Error encoding a frame: Invalid argument；先规整为 s16p 再编码。
    filt = f"{lab}concat=n={n}:v=0:a=1[cc];[cc]aformat=sample_fmts=s16p[outa]"
    r = subprocess.run(
        [
            ffmpeg,
            "-y",
            *ins,
            "-filter_complex",
            filt,
            "-map",
            "[outa]",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        raise SystemExit(f"拼接 MP3 失败: {(r.stderr or r.stdout or '').strip()}")


def _log_stderr_blank() -> None:
    print(file=sys.stderr)


def _log_stderr_heading(title: str) -> None:
    _log_stderr_blank()
    print(style_heading(f"── {title} ──"), file=sys.stderr)


def _pvw(vw: Path, p: Path | str) -> str:
    """video-work 根下路径用于日志（相对路径）。"""
    return path_for_log(p, vw)


def _log_stderr_line(
    msg: str, indent: int = 2, *, tone: str = "normal"
) -> None:
    pad = " " * indent
    if tone == "cache":
        msg = style_cache(msg)
    elif tone == "path":
        msg = style_path(msg)
    elif tone == "dim":
        msg = style_dim(msg)
    elif tone == "ok":
        msg = style_emphasis(msg)
    print(f"{pad}{msg}", file=sys.stderr)


def _stderr_spinner_while(fn: Callable[[], None], *, label: str = "等待远端响应…") -> None:
    """阻塞执行 fn，stderr 为 TTY 时显示简单 loading（非 TTY 则直接执行）。"""
    run_with_spinner(fn, label=label, stream=sys.stderr)


def _subprocess_run_pipeline07(cmd: list[str], cwd: str) -> int:
    """子进程跑 pipeline_07 时于 stdout（若可用）显示 loading，避免与子进程 stderr 日志抢行。"""
    return int(
        run_with_spinner(
            lambda: subprocess.run(cmd, cwd=cwd).returncode,
            label="pipeline_07 成片渲染中…",
            stream=tty_spinner_stream(),
        )
    )


def _t2a_v2_remote(
    text: str,
    voice_id: str,
    dest: Path,
    *,
    model: str,
    speed: float = 1.0,
    vol: float = 1.0,
    pitch: float = 0.0,
    emotion: str | None = None,
    pronunciation_dict: dict[str, Any] | None = None,
) -> None:
    url = t2a_v2_endpoint_url()
    _log_stderr_line(f"POST {url}", indent=4, tone="dim")

    def run() -> None:
        t2a_v2_to_mp3(
            text,
            voice_id,
            dest,
            model=model,
            speed=speed,
            vol=vol,
            pitch=pitch,
            emotion=emotion,
            pronunciation_dict=pronunciation_dict,
        )

    _stderr_spinner_while(run, label="MiniMax T2A 合成中…")


def _clear_minimax_title_meta(sc: dict[str, Any]) -> None:
    for k in (
        "_scene_speech_intro_sec",
        "_scene_title_audio_duration_sec",
        "_body_narration_duration_sec",
    ):
        sc.pop(k, None)


def _synthesize_local_cached(
    out_m4a: Path,
    text: str,
    vw: Path,
    scene_tts: dict[str, Any],
    cache_on: bool,
    *,
    label: str,
) -> bool:
    """本机 TTS：与 minimax.cache 共用开关。返回 True 表示命中磁盘缓存，False 表示新合成。"""
    ident = local_tts_identity(text, scene_tts)
    if cache_on and try_skip_local_tts(out_m4a, ident):
        try:
            rel = out_m4a.resolve().relative_to(vw.resolve())
        except ValueError:
            rel = out_m4a.name
        _log_stderr_line(f"缓存命中 · {label}", tone="cache")
        _log_stderr_line(str(rel), indent=4, tone="path")
        return True
    if cache_on:
        _log_stderr_line(f"缓存未命中 · {label}，正在合成…", tone="dim")
    synthesize_scene_narration_to_m4a(text, out_m4a, vw, scene_tts)
    if cache_on:
        save_local_tts_sidecar(out_m4a, ident)
    return False


def _pause_after_title_sec(scene: dict[str, Any]) -> float:
    ov = _resolve_scene_overlay_dict(scene)
    if not isinstance(ov, dict):
        return 1.5
    p = float(ov.get("pause_after_title_sec", 1.5))
    return max(0.5, min(3.0, p))


def _run_local_tts_debug(
    cfg: dict[str, Any],
    cfg_path: Path,
    scenes: list,
    vw: Path,
    stem: str,
    skip_render: bool,
    argv: list[str],
) -> None:
    """根级 `local_tts_debug: true`：用根级 `tts` 本机合成，跳过 MiniMax T2A。"""
    cache_on = minimax_cache_enabled(cfg, argv)
    tts_root = dict(cfg.get("tts") or {})
    # 与 pipeline_07 一致：默认 edge_tts；纯离线调试可写 engine: say
    tts_root.setdefault("engine", "edge_tts")
    cfg["tts"] = tts_root
    engine = str(tts_root.get("engine", "edge_tts")).strip() or "edge_tts"
    _log_stderr_heading("本机 TTS（local_tts_debug · 跳过 MiniMax）")
    _log_stderr_line(f"引擎: {engine}")
    if cache_on:
        _log_stderr_line(
            "缓存: 开（与 minimax.cache 共用；每段会标注「缓存命中」或「缓存未命中」，文末汇总段数）"
        )
    else:
        _log_stderr_line(
            "缓存: 关（不读侧车跳过 API；本机 TTS 仍写 *.local_tts.meta.json）"
        )
    ref_dir = vw / MINIMAX_VOICE_DIR
    ref_dir.mkdir(parents=True, exist_ok=True)

    local_cache_hits = 0
    local_cache_misses = 0

    for i, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            continue
        if scene_skips_render_continue(sc):
            _log_stderr_line(f"分镜 {i + 1}: 跳过（render_continue）", tone="dim")
            continue
        scene_tts = merge_tts_for_scene(tts_root, sc)
        narration_raw = _scene_narration(sc)
        spoken = transform_text_for_tts(narration_raw, scene_tts)
        if not spoken:
            raise SystemExit(f"场景 {i + 1}: 口语化后文案为空（检查 text / tts_text）")

        rel = MINIMAX_VOICE_DIR / f"{stem}_s{i:03d}_local.m4a"
        abs_out = vw / rel
        _log_stderr_heading(f"分镜 {i + 1}")
        pair = _speak_before_pair(sc)
        if pair:
            title_text, body_text = pair
            title_spoken = transform_text_for_tts(title_text, scene_tts)
            body_spoken = transform_text_for_tts(body_text, scene_tts)
            if not title_spoken or not body_spoken:
                raise SystemExit(f"场景 {i + 1}: 标题先读模式下标题或正文口语化后为空")
            pause_sec = _pause_after_title_sec(sc)
            ov_m = _resolve_scene_overlay_dict(sc)
            gap_extra = pause_before_body_extra_sec(ov_m if isinstance(ov_m, dict) else None)
            gap_total = pause_sec + gap_extra
            title_m4a = ref_dir / f"{stem}_s{i:03d}_local_title.m4a"
            body_m4a = ref_dir / f"{stem}_s{i:03d}_local_body.m4a"
            if _synthesize_local_cached(
                title_m4a, title_spoken, vw, scene_tts, cache_on, label="标题轨"
            ):
                local_cache_hits += 1
            else:
                local_cache_misses += 1
            if _synthesize_local_cached(
                body_m4a, body_spoken, vw, scene_tts, cache_on, label="正文轨"
            ):
                local_cache_hits += 1
            else:
                local_cache_misses += 1
            sr = int(scene_tts.get("sample_rate", 24000))
            sil_m4a = ref_dir / f"_{stem}_local_gap_{i:03d}.m4a"
            make_silence_m4a(gap_total, sr, sil_m4a)
            concat_audios([title_m4a, sil_m4a, body_m4a], abs_out)
            title_dur = _ffprobe_duration_sec(title_m4a)
            body_dur = _ffprobe_duration_sec(body_m4a)
            sc["_scene_title_audio_duration_sec"] = float(title_dur)
            sc["_body_narration_duration_sec"] = float(body_dur)
            sc["_scene_speech_intro_sec"] = float(title_dur + gap_total)
            _log_stderr_line(
                f"已合成  标题 + {gap_total:.2f}s 静音 + 正文  →  {rel.as_posix()}",
                tone="ok",
            )
        else:
            _clear_minimax_title_meta(sc)
            if _synthesize_local_cached(
                abs_out, spoken, vw, scene_tts, cache_on, label="整段口播"
            ):
                local_cache_hits += 1
            else:
                local_cache_misses += 1
            _log_stderr_line(
                f"已合成  {len(spoken)} 字  →  {rel.as_posix()}", tone="ok"
            )
        sc["audio"] = rel.as_posix()

        br = sc.get("bridge_after")
        btxt = _bridge_after_speech_text(br)
        if isinstance(br, dict) and btxt:
            bridge_spoken = transform_text_for_tts(btxt, scene_tts)
            if not bridge_spoken:
                raise SystemExit(f"场景 {i + 1}: bridge_after 口播文案为空")
            rel_br = MINIMAX_VOICE_DIR / f"{stem}_bridge_{i:03d}_local.m4a"
            abs_br = vw / rel_br
            if _synthesize_local_cached(
                abs_br,
                bridge_spoken,
                vw,
                scene_tts,
                cache_on,
                label="bridge_after 口播",
            ):
                local_cache_hits += 1
            else:
                local_cache_misses += 1
            br["_pipeline_bridge_tts_mp3"] = rel_br.as_posix()
            _log_stderr_line(
                f"bridge_after  →  {rel_br.as_posix()}", tone="ok"
            )

    if cache_on:
        _log_stderr_heading("本机 TTS 缓存汇总")
        _log_stderr_line(
            f"命中 {local_cache_hits} 段 · 新合成 {local_cache_misses} 段（*.m4a.local_tts.meta.json）",
            tone="cache" if local_cache_hits else "ok",
        )
    else:
        _log_stderr_heading("本机 TTS 缓存汇总")
        _log_stderr_line(
            f"未启用缓存，共 {local_cache_hits + local_cache_misses} 段均为新合成",
            tone="dim",
        )

    work_cfg = cfg_path.parent / f".{stem}.pipeline.json"
    dump_json_config(work_cfg, cfg)
    _log_stderr_heading("写出中间配置")
    _log_stderr_line(_pvw(vw, work_cfg), tone="path")

    if skip_render:
        _log_stderr_line("已跳过成片（--skip-render）")
        return

    render_py = SCRIPTS / "render" / "pipeline_07_render_video.py"
    cfg_rel = work_cfg.relative_to(ROOT).as_posix()
    cmd = [sys.executable, str(render_py), cfg_rel]
    _log_stderr_heading("成片渲染 pipeline_07")
    _log_stderr_line(
        f"python3 scripts/render/pipeline_07_render_video.py {cfg_rel}",
        tone="dim",
    )
    rc = _subprocess_run_pipeline07(cmd, str(ROOT))
    if rc != 0:
        raise SystemExit(rc)


def run(
    cfg_path: Path,
    *,
    skip_render: bool,
    reuse_voice_id: str | None,
    argv: list[str],
) -> None:
    cfg = load_json_config(cfg_path.resolve())
    rb = truncate_scenes_at_render_break(cfg)
    if rb:
        print(rb, end="", file=sys.stderr)
    scenes = cfg.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise SystemExit("配置中 scenes 为空")
    merge_root_scene_title_defaults_into_scenes(cfg, scenes)

    vw = video_work_root()
    stem = cfg_path.stem
    if bool(cfg.get("local_tts_debug", False)):
        _run_local_tts_debug(cfg, cfg_path, scenes, vw, stem, skip_render, argv)
        return

    load_minimax_env_from_file()

    cache_on = minimax_cache_enabled(cfg, argv)

    minimax_cfg = cfg.get("minimax") if isinstance(cfg.get("minimax"), dict) else {}
    model = str(minimax_cfg.get("model") or "speech-2.8-hd").strip() or "speech-2.8-hd"
    t2a_sp, t2a_vol, t2a_pitch, t2a_emotion = minimax_voice_setting_from_cfg(minimax_cfg)
    t2a_pron = minimax_pronunciation_dict_from_cfg(minimax_cfg)

    cli_vid = (reuse_voice_id or "").strip()
    env_vid = os.environ.get("MINIMAX_TTS_VOICE_ID", "").strip()
    cfg_vid = str(minimax_cfg.get("voice_id") or "").strip()
    if cli_vid:
        voice_id = cli_vid
        voice_id_source = "--voice-id（Web Studio 全流程 / 命令行）"
    elif env_vid:
        voice_id = env_vid
        voice_id_source = "环境变量 MINIMAX_TTS_VOICE_ID"
    elif cfg_vid:
        voice_id = cfg_vid
        voice_id_source = "模版根级 minimax.voice_id"
    else:
        voice_id = ""
        voice_id_source = ""
    if not voice_id:
        raise SystemExit(
            "未配置 MiniMax voice_id：请在 account/minimax.env 中设置 MINIMAX_TTS_VOICE_ID，"
            "或在场景根级 minimax.voice_id 填写，或使用 --voice-id。"
        )
    _log_stderr_line(
        "MiniMax：使用 voice_id="
        f"{voice_id}（实际来源：{voice_id_source}；优先级：--voice-id > "
        "环境变量 MINIMAX_TTS_VOICE_ID > minimax.voice_id）",
        tone="dim",
    )
    if (t2a_sp, t2a_vol, t2a_pitch) != (1.0, 1.0, 0.0) or t2a_emotion:
        _log_stderr_line(
            "MiniMax：voice_setting  "
            f"voice_id={voice_id}  "
            f"speed={t2a_sp}  vol={t2a_vol}  pitch={t2a_pitch}"
            + (f"  emotion={t2a_emotion}" if t2a_emotion else ""),
            tone="dim",
        )
    if t2a_pron:
        _log_stderr_line(
            "MiniMax：pronunciation_dict.tone  "
            + " · ".join(str(x) for x in t2a_pron.get("tone") or []),
            tone="dim",
        )

    # 供 pipeline_07 在 is_mixin_timeline 下对正文分段做 T2A（与整段旁白同一音色），避免误用本机 say
    _mcfg = cfg.get("minimax")
    if not isinstance(_mcfg, dict):
        _mcfg = {}
        cfg["minimax"] = _mcfg
    _mcfg["_pipeline_resolved_voice_id"] = voice_id
    _mcfg["_pipeline_t2a_model"] = model

    for i, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            continue
        if scene_skips_render_continue(sc):
            _log_stderr_line(
                f"镜{i + 1}：render_continue，跳过 T2A / audio",
                tone="dim",
            )
            continue
        narration = _scene_narration(sc)
        if not narration:
            raise SystemExit(f"场景 {i + 1} 缺少 text / tts_text")
        rel = MINIMAX_VOICE_DIR / f"{stem}_s{i:03d}.mp3"
        abs_mp3 = vw / rel
        pair = _speak_before_pair(sc)
        if pair:
            title_text, body_text = pair
            pause_sec = _pause_after_title_sec(sc)
            ov_m = _resolve_scene_overlay_dict(sc)
            gap_extra = pause_before_body_extra_sec(ov_m if isinstance(ov_m, dict) else None)
            gap_total = pause_sec + gap_extra
            rel_title = MINIMAX_VOICE_DIR / f"{stem}_s{i:03d}_title.mp3"
            rel_body = MINIMAX_VOICE_DIR / f"{stem}_s{i:03d}_body.mp3"
            abs_title = vw / rel_title
            abs_body = vw / rel_body
            tid_t = t2a_identity(
                title_text,
                voice_id,
                model,
                speed=t2a_sp,
                vol=t2a_vol,
                pitch=t2a_pitch,
                emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
            )
            tid_b = t2a_identity(
                body_text,
                voice_id,
                model,
                speed=t2a_sp,
                vol=t2a_vol,
                pitch=t2a_pitch,
                emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
            )
            if cache_on:
                miss_title = t2a_cache_miss_reason(abs_title, tid_t)
                if miss_title is None:
                    _log_stderr_line(
                        f"T2A：本地缓存命中，跳过远程 · 镜{i + 1} 标题 · {rel_title.as_posix()}",
                        tone="cache",
                    )
                else:
                    _log_stderr_line(
                        f"T2A：缓存未命中 · 镜{i + 1} 标题 · {miss_title}",
                        tone="dim",
                    )
                    _log_stderr_line(
                        f"T2A：远程合成（t2a_v2）· 镜{i + 1} 标题 · {len(title_text)} 字 → {rel_title.as_posix()}",
                    )
                    _t2a_v2_remote(
                        title_text,
                        voice_id,
                        abs_title,
                        model=model,
                        speed=t2a_sp,
                        vol=t2a_vol,
                        pitch=t2a_pitch,
                        emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                    )
                    save_t2a_sidecar(abs_title, tid_t)
            else:
                _log_stderr_line(
                    f"T2A：远程合成（t2a_v2）· 镜{i + 1} 标题 · {len(title_text)} 字 → {rel_title.as_posix()}",
                )
                _t2a_v2_remote(
                    title_text,
                    voice_id,
                    abs_title,
                    model=model,
                    speed=t2a_sp,
                    vol=t2a_vol,
                    pitch=t2a_pitch,
                    emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                )
                save_t2a_sidecar(abs_title, tid_t)
            if cache_on:
                miss_body = t2a_cache_miss_reason(abs_body, tid_b)
                if miss_body is None:
                    _log_stderr_line(
                        f"T2A：本地缓存命中，跳过远程 · 镜{i + 1} 正文 · {rel_body.as_posix()}",
                        tone="cache",
                    )
                else:
                    _log_stderr_line(
                        f"T2A：缓存未命中 · 镜{i + 1} 正文 · {miss_body}",
                        tone="dim",
                    )
                    _log_stderr_line(
                        f"T2A：远程合成（t2a_v2）· 镜{i + 1} 正文 · {len(body_text)} 字 → {rel_body.as_posix()}",
                    )
                    _t2a_v2_remote(
                        body_text,
                        voice_id,
                        abs_body,
                        model=model,
                        speed=t2a_sp,
                        vol=t2a_vol,
                        pitch=t2a_pitch,
                        emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                    )
                    save_t2a_sidecar(abs_body, tid_b)
            else:
                _log_stderr_line(
                    f"T2A：远程合成（t2a_v2）· 镜{i + 1} 正文 · {len(body_text)} 字 → {rel_body.as_posix()}",
                )
                _t2a_v2_remote(
                    body_text,
                    voice_id,
                    abs_body,
                    model=model,
                    speed=t2a_sp,
                    vol=t2a_vol,
                    pitch=t2a_pitch,
                    emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                )
                save_t2a_sidecar(abs_body, tid_b)
            sil = vw / MINIMAX_VOICE_DIR / f"_{stem}_gap_{i:03d}.mp3"
            _make_silence_mp3(sil, gap_total)
            title_dur = _ffprobe_duration_sec(abs_title)
            body_dur = _ffprobe_duration_sec(abs_body)
            _concat_mp3_files([abs_title, sil, abs_body], abs_mp3)
            sc["_scene_title_audio_duration_sec"] = float(title_dur)
            sc["_body_narration_duration_sec"] = float(body_dur)
            sc["_scene_speech_intro_sec"] = float(title_dur + gap_total)
            _log_stderr_line(
                f"镜{i + 1}：标题+静音 {gap_total:.2f}s+正文 → {rel.as_posix()}",
                tone="ok",
            )
        else:
            _clear_minimax_title_meta(sc)
            tid = t2a_identity(
                narration,
                voice_id,
                model,
                speed=t2a_sp,
                vol=t2a_vol,
                pitch=t2a_pitch,
                emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
            )
            if cache_on:
                miss_one = t2a_cache_miss_reason(abs_mp3, tid)
                if miss_one is None:
                    _log_stderr_line(
                        f"T2A：本地缓存命中，跳过远程 · 镜{i + 1} · {rel.as_posix()}",
                        tone="cache",
                    )
                else:
                    _log_stderr_line(
                        f"T2A：缓存未命中 · 镜{i + 1} · {miss_one}",
                        tone="dim",
                    )
                    _log_stderr_line(
                        f"T2A：远程合成（t2a_v2）· 镜{i + 1} · {len(narration)} 字 → {rel.as_posix()}",
                    )
                    _t2a_v2_remote(
                        narration,
                        voice_id,
                        abs_mp3,
                        model=model,
                        speed=t2a_sp,
                        vol=t2a_vol,
                        pitch=t2a_pitch,
                        emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                    )
                    save_t2a_sidecar(abs_mp3, tid)
            else:
                _log_stderr_line(
                    f"T2A：远程合成（t2a_v2）· 镜{i + 1} · {len(narration)} 字 → {rel.as_posix()}",
                )
                _t2a_v2_remote(
                    narration,
                    voice_id,
                    abs_mp3,
                    model=model,
                    speed=t2a_sp,
                    vol=t2a_vol,
                    pitch=t2a_pitch,
                    emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                )
                save_t2a_sidecar(abs_mp3, tid)
        sc["audio"] = rel.as_posix()

        br = sc.get("bridge_after")
        btxt = _bridge_after_speech_text(br)
        if isinstance(br, dict) and btxt:
            rel_br = MINIMAX_VOICE_DIR / f"{stem}_bridge_{i:03d}.mp3"
            abs_br = vw / rel_br
            tid_br = t2a_identity(
                btxt,
                voice_id,
                model,
                speed=t2a_sp,
                vol=t2a_vol,
                pitch=t2a_pitch,
                emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
            )
            if cache_on:
                miss_br = t2a_cache_miss_reason(abs_br, tid_br)
                if miss_br is None:
                    _log_stderr_line(
                        f"T2A：本地缓存命中，跳过远程 · 镜{i + 1} bridge · {rel_br.as_posix()}",
                        tone="cache",
                    )
                else:
                    _log_stderr_line(
                        f"T2A：缓存未命中 · 镜{i + 1} bridge · {miss_br}",
                        tone="dim",
                    )
                    _log_stderr_line(
                        f"T2A：远程合成（t2a_v2）· 镜{i + 1} bridge · {len(btxt)} 字 → {rel_br.as_posix()}",
                    )
                    _t2a_v2_remote(
                        btxt,
                        voice_id,
                        abs_br,
                        model=model,
                        speed=t2a_sp,
                        vol=t2a_vol,
                        pitch=t2a_pitch,
                        emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                    )
                    save_t2a_sidecar(abs_br, tid_br)
            else:
                _log_stderr_line(
                    f"T2A：远程合成（t2a_v2）· 镜{i + 1} bridge · {len(btxt)} 字 → {rel_br.as_posix()}",
                )
                _t2a_v2_remote(
                    btxt,
                    voice_id,
                    abs_br,
                    model=model,
                    speed=t2a_sp,
                    vol=t2a_vol,
                    pitch=t2a_pitch,
                    emotion=t2a_emotion,
                pronunciation_dict=t2a_pron,
                )
                save_t2a_sidecar(abs_br, tid_br)
            br["_pipeline_bridge_tts_mp3"] = rel_br.as_posix()

    work_cfg = cfg_path.parent / f".{stem}.pipeline.json"
    dump_json_config(work_cfg, cfg)
    _log_stderr_heading("写出中间配置")
    _log_stderr_line(_pvw(vw, work_cfg), tone="path")

    if skip_render:
        _log_stderr_line("已跳过成片（--skip-render）")
        return

    render_py = SCRIPTS / "render" / "pipeline_07_render_video.py"
    cfg_rel = work_cfg.relative_to(ROOT).as_posix()
    cmd = [sys.executable, str(render_py), cfg_rel]
    _log_stderr_heading("成片渲染 pipeline_07")
    _log_stderr_line(
        f"python3 scripts/render/pipeline_07_render_video.py {cfg_rel}",
        tone="dim",
    )
    rc = _subprocess_run_pipeline07(cmd, str(ROOT))
    if rc != 0:
        raise SystemExit(rc)


def main() -> None:
    ap = argparse.ArgumentParser(description="MiniMax 分镜 T2A + 成片渲染（需预先配置 voice_id）")
    ap.add_argument(
        "config",
        type=str,
        help="分镜配置路径（如 scene/pipeline_yangyong_minimax_test.json5）",
    )
    ap.add_argument(
        "--skip-render",
        action="store_true",
        help="只生成 audio 与中间 JSON，不调用 pipeline_07_render_video",
    )
    ap.add_argument(
        "--voice-id",
        type=str,
        default=None,
        help="MiniMax voice_id（覆盖 MINIMAX_TTS_VOICE_ID / minimax.voice_id）",
    )
    ap.add_argument(
        "--no-minimax-cache",
        action="store_true",
        help="不读侧车跳过 API，每段强制 t2a_v2；成功后仍写入 *.minimax.meta.json（等同 MINIMAX_VOICE_CACHE=0）",
    )
    ns = ap.parse_args()
    p = Path(ns.config)
    if not p.is_file():
        raise SystemExit(f"找不到配置: {p.resolve()}")
    run(p.resolve(), skip_render=ns.skip_render, reuse_voice_id=ns.voice_id, argv=sys.argv[1:])


if __name__ == "__main__":
    main()
