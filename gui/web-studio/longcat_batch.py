"""
LongCat 批量口播：按模版扫描 voice 下已生成片段；提交时默认只截取每镜源口播开头
15 秒（短音频则取全长）上传给 WaveSpeed，远端渲染后落盘为 ``sNNN.mp4``。
「拼接成片」优先读 manifest；无 manifest 时按模版 plan 补源口播时长以生成镜后留白，并回退扫描 sNNN/brNNN.mp4。
"""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import json5

_VIDEO_WORK = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _VIDEO_WORK / "scripts"
_SCRIPTS_COMMON = _SCRIPTS / "common"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_SCRIPTS_COMMON) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_COMMON))

from common.hook_markers import strip_hook_markers  # noqa: E402
from longcat_stitch_timeline import (  # noqa: E402
    resolve_longcat_stitch_segments as _resolve_longcat_stitch_segments,
    segment_stitch_pad_after_sec as _segment_stitch_pad_after_sec_core,
)
from load_json_config import scene_skips_render_continue, truncate_scenes_at_render_break  # noqa: E402

_FFPROBE = shutil.which("ffprobe") or "ffprobe"
_FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

# 批量提交远端时仅取源音频开头 N 秒；短音频则取全长。
LONGCAT_BATCH_SUBMIT_AUDIO_SEC = 15.0
LONGCAT_BATCH_SUBMIT_AUDIO_HARD_MAX_SEC = 15.0

# 句末标点（与 pipeline 字幕分句一致的主句界）
_SUBMIT_SENTENCE_END_RE = re.compile(r"[^。！？!?]+[。！？!?]?")


def scene_narration_text(scene: dict[str, Any]) -> str:
    """与 TTS 一致：优先 tts_text，去钩后用于估算句末截取。"""
    if not isinstance(scene, dict):
        return ""
    raw = str(scene.get("tts_text") or scene.get("text") or "").strip()
    return strip_hook_markers(raw).strip()


def split_spoken_sentences(text: str) -> list[str]:
    """按主句标点切分口播稿（保留句末标点）。"""
    normalized = re.sub(r"\s+", " ", (text or "").strip())
    if not normalized:
        return []
    parts = [
        m.group(0).strip()
        for m in _SUBMIT_SENTENCE_END_RE.finditer(normalized)
        if m.group(0).strip()
    ]
    return parts if parts else [normalized]


def _spoken_char_weight(sentence: str) -> int:
    return max(1, len(re.sub(r"\s+", "", sentence)))


def sentence_end_times_sec(
    source_duration_sec: float,
    spoken_text: str | None,
) -> list[float]:
    """按去钩口播字数比例估算各句在源音频上的结束时刻（秒）。"""
    src = max(0.0, float(source_duration_sec))
    if src <= 1e-6:
        return []
    text = (spoken_text or "").strip()
    if not text:
        return []
    sentences = split_spoken_sentences(text)
    if not sentences:
        return []
    total_weight = sum(_spoken_char_weight(s) for s in sentences)
    if total_weight <= 0:
        return []
    cumulative = 0.0
    ends: list[float] = []
    for sent in sentences:
        cumulative += (_spoken_char_weight(sent) / total_weight) * src
        ends.append(min(src, cumulative))
    return ends


def clip_end_sec_from_offset(
    offset_sec: float,
    source_duration_sec: float,
    spoken_text: str | None,
    *,
    target_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
    hard_max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_HARD_MAX_SEC,
) -> float:
    """从 ``offset_sec`` 起截取一段远程提交音频的结束时刻。

    优先在完整句末截断，但**任何一段都不得超过硬上限**（``hard_max_sec``，默认 20s）：
    - 整段剩余不超过硬上限：一次性提交到结尾；
    - 否则取「落在硬上限内、且尽量靠近硬上限」的最后一个句末作为切点；
    - 若硬上限内没有任何句末（单句长于硬上限）：在硬上限处硬切（可能切在句中）。
    """
    src = max(0.0, float(source_duration_sec))
    start = max(0.0, float(offset_sec))
    if start >= src - 1e-6:
        return src
    remaining = src - start
    target = max(0.5, float(target_sec))
    # 硬上限既不小于目标、也始终是「单段时长」的绝对上界
    hard_max = max(target, float(hard_max_sec))
    # 本段的最远结束时刻：不得超过 start + 硬上限，也不得超过源时长
    max_end = min(src, start + hard_max)
    if remaining <= hard_max + 1e-6:
        return src

    text = (spoken_text or "").strip()
    if not text:
        return max_end

    ends_after = [t for t in sentence_end_times_sec(src, text) if t > start + 1e-6]
    # 仅考虑落在硬上限内的句末，确保切片时长 ≤ 硬上限
    within_cap = [t for t in ends_after if t <= max_end + 1e-4]
    if within_cap:
        return min(max(within_cap), max_end)

    # 硬上限内没有任何句末（单句超过硬上限）：在硬上限处硬切
    return max_end


def plan_submit_audio_clips(
    source_duration_sec: float,
    spoken_text: str | None,
    *,
    target_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
    hard_max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_HARD_MAX_SEC,
) -> list[dict[str, Any]]:
    """将整段源口播按完整句末切为多段远程提交计划；各段时长之和等于源时长。"""
    src = max(0.0, float(source_duration_sec))
    if src <= 1e-6:
        return []
    target = max(0.5, float(target_sec))
    hard_max = max(target, float(hard_max_sec))
    offset = 0.0
    clips: list[dict[str, Any]] = []
    guard = 0
    while offset < src - 1e-6 and guard < 512:
        guard += 1
        end = clip_end_sec_from_offset(
            offset,
            src,
            spoken_text,
            target_sec=target,
            hard_max_sec=hard_max,
        )
        if end <= offset + 0.05:
            end = min(offset + max(0.12, target), src)
        # 兜底：任何一段时长都不超过硬上限
        end = min(end, offset + hard_max, src)
        dur = max(0.0, end - offset)
        if dur <= 1e-6:
            break
        clips.append(
            {
                "clip_index": len(clips),
                "offset_sec": round(offset, 4),
                "duration_sec": round(dur, 4),
            }
        )
        if end >= src - 1e-6:
            break
        offset = end
    if clips:
        drift = src - (
            clips[-1]["offset_sec"] + clips[-1]["duration_sec"]
        )
        # 仅在补正后末段仍不超过硬上限时才并入末段；否则补一段新切片，
        # 确保切片时长始终 ≤ 硬上限。
        if abs(drift) > 0.02:
            last = clips[-1]
            if last["duration_sec"] + drift <= hard_max + 1e-4:
                last["duration_sec"] = round(last["duration_sec"] + drift, 4)
            elif drift > 0:
                tail_offset = round(last["offset_sec"] + last["duration_sec"], 4)
                tail_dur = round(src - tail_offset, 4)
                if tail_dur > 1e-6:
                    clips.append(
                        {
                            "clip_index": len(clips),
                            "offset_sec": tail_offset,
                            "duration_sec": tail_dur,
                        }
                    )
    return clips


def plan_submit_audio_head_clip(
    source_duration_sec: float,
    *,
    max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
) -> list[dict[str, Any]]:
    """仅提交源口播开头一段；用于批量 LongCat 远端提交。"""
    src = max(0.0, float(source_duration_sec))
    if src <= 1e-6:
        return []
    dur = min(src, max(0.12, float(max_sec)))
    return [{"clip_index": 0, "offset_sec": 0.0, "duration_sec": round(dur, 4)}]


def estimate_submit_duration_sec(
    source_duration_sec: float,
    spoken_text: str | None,
    *,
    target_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
    hard_max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_HARD_MAX_SEC,
) -> float:
    """首段远程提交时长（兼容旧调用方）。"""
    src = max(0.0, float(source_duration_sec))
    target = max(0.5, float(target_sec))
    hard_max = max(target, float(hard_max_sec))
    if src <= 1e-6:
        return target
    clips = plan_submit_audio_clips(
        src,
        spoken_text,
        target_sec=target,
        hard_max_sec=hard_max,
    )
    if clips:
        return float(clips[0]["duration_sec"])
    return min(src, target)


def segment_clip_id(sid: str, clip_index: int) -> str:
    return f"{sid}_c{int(clip_index):02d}"


def prepare_batch_submit_audio_clip(
    source_path: Path,
    cache_dir: Path,
    sid: str,
    clip_index: int,
    *,
    offset_sec: float,
    duration_sec: float,
) -> tuple[Path, float]:
    """截取源口播的一段供 LongCat 提交；返回 (提交用路径, 实际提交时长)。"""
    if not source_path.is_file():
        raise FileNotFoundError(f"缺少音频：{source_path}")
    source_dur = ffprobe_duration(source_path)
    offset = max(0.0, float(offset_sec))
    submit_dur = max(0.12, float(duration_sec))
    if offset + submit_dur > source_dur + 0.08:
        submit_dur = max(0.12, source_dur - offset)
    cache_dir.mkdir(parents=True, exist_ok=True)
    clip_key = segment_clip_id(sid, clip_index)
    out = cache_dir / f"{clip_key}.mp3"
    need_rewrite = True
    if out.is_file():
        try:
            src_mtime = source_path.stat().st_mtime
            out_mtime = out.stat().st_mtime
            out_dur = ffprobe_duration(out)
            if (
                out_mtime >= src_mtime - 0.01
                and abs(out_dur - submit_dur) <= 0.08
            ):
                need_rewrite = False
        except OSError:
            pass
    if need_rewrite:
        if offset <= 0.05 and source_dur <= submit_dur + 0.05:
            shutil.copy2(source_path, out)
        else:
            off_s = f"{offset:.3f}"
            dur_s = f"{submit_dur:.3f}"
            run_ffmpeg(
                [
                    _FFMPEG,
                    "-y",
                    "-i",
                    str(source_path),
                    "-ss",
                    off_s,
                    "-t",
                    dur_s,
                    "-c:a",
                    "libmp3lame",
                    "-q:a",
                    "2",
                    str(out),
                ]
            )
            submit_dur = min(
                source_dur - offset,
                ffprobe_duration(out) or submit_dur,
            )
    return out, submit_dur


def prepare_batch_submit_audio(
    source_path: Path,
    cache_dir: Path,
    sid: str,
    *,
    max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
    hard_max_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_HARD_MAX_SEC,
    spoken_text: str | None = None,
) -> tuple[Path, float, float]:
    """截取源口播首段供 LongCat 提交；返回 (提交用路径, 源时长, 提交时长)。"""
    if not source_path.is_file():
        raise FileNotFoundError(f"缺少音频：{source_path}")
    source_dur = ffprobe_duration(source_path)
    clips = plan_submit_audio_clips(
        source_dur,
        spoken_text,
        target_sec=max_sec,
        hard_max_sec=hard_max_sec,
    )
    if not clips:
        raise RuntimeError(f"无法规划提交片段：{source_path}")
    clip = clips[0]
    out, submit_dur = prepare_batch_submit_audio_clip(
        source_path,
        cache_dir,
        sid,
        int(clip["clip_index"]),
        offset_sec=float(clip["offset_sec"]),
        duration_sec=float(clip["duration_sec"]),
    )
    return out, source_dur, submit_dur


def concat_segment_clip_mp4s(work_dir: Path, sid: str, clip_count: int) -> Path:
    """将 ``sid_cNN.mp4`` 无损拼接为 ``sid.mp4``。"""
    if clip_count <= 0:
        raise ValueError(f"无效 clip_count：{clip_count}")
    out = work_dir / f"{sid}.mp4"
    pieces: list[Path] = []
    for i in range(clip_count):
        p = work_dir / f"{segment_clip_id(sid, i)}.mp4"
        if not p.is_file():
            raise FileNotFoundError(f"缺少片段视频：{p.name}")
        pieces.append(p)
    if len(pieces) == 1:
        shutil.copy2(pieces[0], out)
        return out
    concat_list = work_dir / f".concat_{sid}.txt"
    lines = []
    for p in pieces:
        ap = p.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{ap}'")
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        run_ffmpeg(
            [
                _FFMPEG,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(out),
            ]
        )
    finally:
        try:
            concat_list.unlink(missing_ok=True)
        except OSError:
            pass
    return out


def segment_stitch_pad_after_sec(seg: dict[str, Any], video_mp4: Path) -> float:
    """口播/桥接镜：留白 = 源音频总时长 − 远端成片时长；其余类型沿用 manifest 字段。"""
    return _segment_stitch_pad_after_sec_core(
        seg, video_mp4, ffprobe_duration=ffprobe_duration
    )


def ffprobe_duration(path: Path, *, timeout_sec: float = 15.0) -> float:
    r = subprocess.run(
        [
            _FFPROBE,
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
        timeout=max(1.0, float(timeout_sec)),
    )
    if r.returncode != 0:
        raise RuntimeError(
            f"ffprobe 失败 ({path}): {(r.stderr or r.stdout or '').strip()}"
        )
    try:
        return max(0.0, float((r.stdout or "0").strip() or 0.0))
    except ValueError:
        return 0.0


def _parse_avg_frame_rate(frac: str) -> float:
    s = (frac or "").strip()
    if "/" in s:
        a, _, b = s.partition("/")
        try:
            x, y = float(a), float(b)
            return x / y if y else 0.0
        except ValueError:
            return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _ffprobe_first_video_stream_size_fps(path: Path) -> tuple[int, int, int] | None:
    """返回首个视频流的 (width, height, fps 整数)，失败则 None。"""
    r = subprocess.run(
        [
            _FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return None
    try:
        data = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        return None
    streams = data.get("streams")
    if not isinstance(streams, list) or not streams:
        return None
    s0 = streams[0]
    try:
        w = int(s0.get("width") or 0)
        h = int(s0.get("height") or 0)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    fps_f = _parse_avg_frame_rate(str(s0.get("avg_frame_rate") or ""))
    if fps_f <= 1e-3:
        fps_f = 30.0
    fps_i = max(1, min(120, int(round(fps_f))))
    return (w, h, fps_i)


def _stitch_canvas_from_segment_mp4s(
    segments: list[dict[str, Any]],
    work_dir: Path,
    fallback_w: int,
    fallback_h: int,
    fallback_fps: int,
) -> tuple[int, int, int]:
    """以真实片段视频的宽高、帧率为准（与模版 canvas 无关），各 scene/bridge 片段须一致。"""
    ref: tuple[int, int, int] | None = None
    ref_sid = ""
    for seg in segments:
        kind = str(seg.get("kind", ""))
        if kind not in ("scene", "bridge"):
            continue
        sid = str(seg.get("id", ""))
        mp4 = work_dir / f"{sid}.mp4"
        if not mp4.is_file():
            continue
        probed = _ffprobe_first_video_stream_size_fps(mp4)
        if not probed:
            raise RuntimeError(f"无法读取视频参数：{mp4.name}")
        if ref is None:
            ref = probed
            ref_sid = sid
        elif probed[0] != ref[0] or probed[1] != ref[1] or probed[2] != ref[2]:
            raise ValueError(
                "片段分辨率或帧率不一致，无法无损规则拼接："
                f"{ref_sid}.mp4 为 {ref[0]}×{ref[1]} @ {ref[2]} fps，"
                f"{sid}.mp4 为 {probed[0]}×{probed[1]} @ {probed[2]} fps。"
                "请统一各镜 LongCat 输出后再点拼接。"
            )
    if ref is not None:
        return ref
    return (fallback_w, fallback_h, fallback_fps)


def _ffprobe_has_audio_stream(path: Path) -> bool:
    r = subprocess.run(
        [
            _FFPROBE,
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        return False
    return bool((r.stdout or "").strip())


# 拼接用统一音频参数（concat demuxer + -c copy 要求各段一致）
_STITCH_AUDIO_RATE = 48000
_STITCH_AUDIO_CHANNELS = 2
# 归一化重编码：与管线成片同宽高时仍以高质量避免「拼接后糊一层」；（veryfast + 无 CRF 会明显损画质）
_STITCH_X264_CRF = "17"
_STITCH_X264_PRESET = "medium"
# 各段 libx264 输出统一色彩元数据，减轻 concat 后解码端「中段参数突变」
_STITCH_X264_COLOR_OPTS: list[str] = [
    "-color_range",
    "tv",
    "-colorspace",
    "bt709",
    "-color_primaries",
    "bt709",
    "-color_trc",
    "bt709",
]


_STITCH_OUT_DEFAULT = "longcat_stitched.mp4"


def _norm_rel(v: Any) -> str:
    return str(v or "").strip().replace("\\", "/")


def bridge_after_video_rel(bridge: dict[str, Any]) -> str:
    if not isinstance(bridge, dict):
        return ""
    if "video" in bridge:
        return _norm_rel(bridge.get("video"))
    if "path" in bridge:
        return _norm_rel(bridge.get("path"))
    return ""


def bridge_after_resolves(bridge: Any, root: Path) -> bool:
    if not isinstance(bridge, dict):
        return False
    rel = bridge_after_video_rel(bridge)
    if not rel:
        return False
    return (root / rel).resolve().is_file()


def bridge_pause_after_sec(bridge: dict) -> float:
    raw = bridge.get("pause_after_sec")
    if raw is None:
        return 0.0
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 0.0


def bridge_speech_text_for_tts(br: dict) -> str:
    if not isinstance(br, dict):
        return ""
    s = str(br.get("subtitle", br.get("text", ""))).strip()
    if s:
        return strip_hook_markers(s).strip()
    st = br.get("scene_title")
    if isinstance(st, dict):
        return strip_hook_markers(str(st.get("text", "")).strip()).strip()
    return ""


def compute_bridge_core_duration_sec(
    bridge: dict, src: Path, root: Path, probed: float
) -> float:
    raw_dur = probed
    cap = bridge.get("max_duration_sec")
    try:
        cap_f = float(cap) if cap is not None else None
    except (TypeError, ValueError):
        cap_f = None
    v_eff = min(raw_dur, cap_f) if cap_f is not None else raw_dur

    tts_rel = str(bridge.get("_pipeline_bridge_tts_mp3", "")).strip()
    t_dur = 0.0
    if tts_rel:
        p = (root / tts_rel).resolve()
        if p.is_file():
            t_dur = max(0.0, ffprobe_duration(p))

    if t_dur > 1e-6:
        bdur = max(v_eff, t_dur)
        if cap_f is not None:
            bdur = min(bdur, cap_f)
    else:
        bdur = v_eff
    return max(0.12, float(bdur))


def compute_bridge_encoded_duration_sec(
    bridge: dict, src: Path, root: Path, probed: float
) -> float:
    return compute_bridge_core_duration_sec(bridge, src, root, probed) + bridge_pause_after_sec(
        bridge
    )


def scene_gap_seconds_from_cfg(cfg: dict[str, Any]) -> float:
    """分镜间默认硬切，无全局镜间静音；单镜 gap 见 ``gap_after_sec`` / ``bridge_after.pause_before_sec``。"""
    return 0.0


def compute_scene_gap_after(
    *,
    scene_index: int,
    n_scenes: int,
    scene: dict,
    scene_gap_seconds: float,
    root: Path,
) -> float:
    sc = scene
    br_for_gap = sc.get("bridge_after")
    _trail = bridge_after_resolves(br_for_gap, root)
    scene_gap_override = sc.get("gap_after_sec")
    if scene_index < n_scenes - 1 or _trail:
        if isinstance(br_for_gap, dict) and br_for_gap.get("pause_before_sec") is not None:
            try:
                return max(0.0, float(br_for_gap["pause_before_sec"]))
            except (TypeError, ValueError):
                return (
                    scene_gap_seconds
                    if scene_gap_override is None
                    else max(0.0, float(scene_gap_override))
                )
        if scene_gap_override is None:
            return scene_gap_seconds
        try:
            return max(0.0, float(scene_gap_override))
        except (TypeError, ValueError):
            return scene_gap_seconds
    return 0.0


def build_voice_segments_plan(
    cfg: dict[str, Any],
    cfg_path: Path,
    root: Path,
    *,
    longcat_max_sec: float = 120.0,
    submit_audio_sec: float = LONGCAT_BATCH_SUBMIT_AUDIO_SEC,
) -> dict[str, Any]:
    cfg_work = copy.deepcopy(cfg)
    truncate_scenes_at_render_break(cfg_work)
    stem = cfg_path.stem
    scenes = cfg_work.get("scenes")
    if not isinstance(scenes, list):
        raise ValueError("模版缺少 scenes 数组")
    n_scenes = len(scenes)
    scene_gap_seconds = scene_gap_seconds_from_cfg(cfg)
    segments: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []

    for i, sc in enumerate(scenes):
        if not isinstance(sc, dict):
            continue
        if scene_skips_render_continue(sc):
            warnings.append(f"镜 {i + 1}：render_continue，已跳过（与 pipeline_07 一致）")
            continue

        gap_after = compute_scene_gap_after(
            scene_index=i,
            n_scenes=n_scenes,
            scene=sc,
            scene_gap_seconds=scene_gap_seconds,
            root=root,
        )

        audio_rel = f"voice/{stem}_s{i:03d}.mp3"
        audio_path = (root / audio_rel).resolve()
        audio_exists = audio_path.is_file()
        audio_dur = ffprobe_duration(audio_path) if audio_exists else 0.0
        spoken = scene_narration_text(sc)
        submit_clips = (
            plan_submit_audio_head_clip(audio_dur, max_sec=submit_audio_sec)
            if audio_exists and audio_dur > 0
            else []
        )
        submit_dur = (
            sum(float(c.get("duration_sec") or 0.0) for c in submit_clips)
            if submit_clips
            else 0.0
        )
        if not audio_exists:
            errors.append(f"镜 {i + 1}：缺少音频 {audio_rel}（请先跑 TTS 生成 voice）")

        segments.append(
            {
                "id": f"s{i:03d}",
                "kind": "scene",
                "scene_index": i,
                "audio_rel": audio_rel,
                "audio_exists": audio_exists,
                "submit_spoken_text": spoken,
                "source_audio_duration_sec": round(audio_dur, 4),
                "audio_duration_sec": round(audio_dur, 4),
                "submit_audio_duration_sec": round(submit_dur, 4),
                "submit_clips": submit_clips,
                "submit_clip_count": len(submit_clips),
                "pad_after_sec": 0.0,
                "template_gap_after_sec": round(float(gap_after), 4),
            }
        )

        br = sc.get("bridge_after")
        if isinstance(br, dict) and bridge_after_resolves(br, root):
            src_b = (root / bridge_after_video_rel(br)).resolve()
            bd_probe = ffprobe_duration(src_b)
            bd_core = compute_bridge_core_duration_sec(br, src_b, root, bd_probe)
            bd_total = compute_bridge_encoded_duration_sec(br, src_b, root, bd_probe)
            btxt = bridge_speech_text_for_tts(br)
            tts_rel_written = str(br.get("_pipeline_bridge_tts_mp3", "")).strip()
            tts_path = (root / tts_rel_written).resolve() if tts_rel_written else None
            fallback_rel = f"voice/{stem}_bridge_{i:03d}.mp3"
            fallback_path = (root / fallback_rel).resolve()
            if tts_path is None or not tts_path.is_file():
                if fallback_path.is_file():
                    tts_rel = fallback_rel
                    tts_path = fallback_path
                else:
                    tts_rel = ""
                    tts_path = None
            else:
                tts_rel = tts_rel_written

            has_tts = bool(btxt) and tts_path is not None and tts_path.is_file()
            if has_tts and tts_path is not None:
                tts_dur = ffprobe_duration(tts_path)
                tts_clips = (
                    plan_submit_audio_head_clip(tts_dur, max_sec=submit_audio_sec)
                    if tts_dur > 0
                    else []
                )
                tts_submit = (
                    sum(float(c.get("duration_sec") or 0.0) for c in tts_clips)
                    if tts_clips
                    else 0.0
                )
                segments.append(
                    {
                        "id": f"br{i:03d}",
                        "kind": "bridge",
                        "scene_index": i,
                        "audio_rel": tts_rel.replace("\\", "/"),
                        "audio_exists": True,
                        "submit_spoken_text": btxt,
                        "source_audio_duration_sec": round(tts_dur, 4),
                        "audio_duration_sec": round(tts_dur, 4),
                        "submit_audio_duration_sec": round(tts_submit, 4),
                        "submit_clips": tts_clips,
                        "submit_clip_count": len(tts_clips),
                        "bridge_timeline_sec": round(bd_total, 4),
                        "pad_after_sec": 0.0,
                    }
                )
            else:
                segments.append(
                    {
                        "id": f"br{i:03d}_hold",
                        "kind": "silent",
                        "scene_index": i,
                        "silent_duration_sec": round(bd_total, 4),
                        "audio_rel": "",
                        "pad_after_sec": 0.0,
                    }
                )

    return {
        "stem": stem,
        "template_rel": cfg_path.relative_to(root).as_posix(),
        "segments": segments,
        "errors": errors,
        "warnings": warnings,
        "longcat_max_audio_sec": longcat_max_sec,
        "submit_audio_sec": submit_audio_sec,
    }


def default_batch_dir_rel(stem: str) -> str:
    return f"material/longcat_batch/{stem}"


def run_ffmpeg(args: list[str]) -> None:
    r = subprocess.run(
        args,
        capture_output=True,
        text=True,
    )
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip()
        raise RuntimeError(msg[:2000] if msg else f"ffmpeg 失败 ({r.returncode})")


def _normalize_video_clip(
    src: Path,
    out: Path,
    width: int,
    height: int,
    fps: int,
) -> None:
    # lanczos：缩放/对齐画布时更锐利，接近原片观感
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos+accurate_rnd+full_chroma_int,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={fps}"
    )
    has_audio = _ffprobe_has_audio_stream(src)
    args: list[str] = [_FFMPEG, "-y", "-i", str(src)]
    if not has_audio:
        args += [
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=channel_layout=stereo:sample_rate={_STITCH_AUDIO_RATE}",
        ]
    args += [
        "-vf",
        vf,
        "-map",
        "0:v:0",
        "-c:v",
        "libx264",
        "-preset",
        _STITCH_X264_PRESET,
        "-crf",
        _STITCH_X264_CRF,
        "-pix_fmt",
        "yuv420p",
        *_STITCH_X264_COLOR_OPTS,
    ]
    if has_audio:
        args += [
            "-map",
            "0:a:0",
            "-c:a",
            "aac",
            "-ar",
            str(_STITCH_AUDIO_RATE),
            "-ac",
            str(_STITCH_AUDIO_CHANNELS),
            "-b:a",
            "192k",
        ]
    else:
        args += [
            "-map",
            "1:a:0",
            "-c:a",
            "aac",
            "-ar",
            str(_STITCH_AUDIO_RATE),
            "-ac",
            str(_STITCH_AUDIO_CHANNELS),
            "-b:a",
            "128k",
            "-shortest",
        ]
    args.append(str(out))
    run_ffmpeg(args)


def _solid_clip(
    out: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    color: str = "0x101010",
) -> None:
    if duration <= 1e-4:
        duration = 1.0 / float(max(1, fps))
    d = f"{duration:.4f}"
    run_ffmpeg(
        [
            _FFMPEG,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s={width}x{height}:r={fps}:d={d}",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=channel_layout=stereo:sample_rate={_STITCH_AUDIO_RATE}",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-t",
            d,
            "-c:v",
            "libx264",
            "-preset",
            _STITCH_X264_PRESET,
            "-crf",
            _STITCH_X264_CRF,
            "-pix_fmt",
            "yuv420p",
            *_STITCH_X264_COLOR_OPTS,
            "-c:a",
            "aac",
            "-ar",
            str(_STITCH_AUDIO_RATE),
            "-ac",
            str(_STITCH_AUDIO_CHANNELS),
            "-b:a",
            "128k",
            str(out),
        ]
    )


def _extract_last_video_frame_png(src_video: Path, dest_png: Path) -> None:
    """从视频中截取**最后一帧**为 PNG（用于静音 / gap 定格垫片）。

    实现要点：用 ``-sseof -1.0`` 仅回看片尾一小段（极短片段会自动夹到起点），再配合
    ``-update 1`` 逐帧覆盖写出，最终落盘的就是该段真正的最后一帧。

    历史问题：早先用 ``-ss (d - tail)`` 做**输入定位**取一帧，对 0.48s 这类很短的定格/垫片
    片段会定位越过末尾、解码 0 帧——ffmpeg 仍以 0 退出且**不产出文件**，导致后续
    ``参考图不存在`` 报错。改为「回看 + 逐帧覆盖」可彻底规避；并加全解码兜底与产出校验。
    """
    d = ffprobe_duration(src_video)
    if d <= 1e-6:
        raise RuntimeError(f"视频时长无效，无法取尾帧：{src_video}")

    def _try(seek_from_end: bool) -> bool:
        try:
            dest_png.unlink(missing_ok=True)
        except OSError:
            pass
        cmd = [_FFMPEG, "-y"]
        if seek_from_end:
            # 仅解码片尾约 1s（短于 1s 的片段会夹到起点，等价于整段解码）
            cmd += ["-sseof", "-1.0"]
        cmd += [
            "-i",
            str(src_video),
            "-an",
            "-update",
            "1",
            "-q:v",
            "2",
            str(dest_png),
        ]
        run_ffmpeg(cmd)
        try:
            return dest_png.is_file() and dest_png.stat().st_size > 0
        except OSError:
            return False

    # 先快速回看片尾；若仍未产出（极端封装/时间戳异常），整段解码兜底，必得最后一帧
    if _try(seek_from_end=True):
        return
    if _try(seek_from_end=False):
        return
    raise RuntimeError(f"无法从视频取尾帧（解码 0 帧）：{src_video}")


def _freeze_last_frame_hold_clip(
    src_video: Path,
    out: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
) -> None:
    """静音 / gap 垫片：使用上一段已输出视频的最后一帧定格。"""
    # 注意：勿用 ``._`` 前缀——其与 macOS AppleDouble 资源叉同名，iCloud/同步/dot_clean
    # 可能在写入与读取之间将其清除，导致「参考图不存在」。用单点隐藏名即可。
    tmp = out.parent / f".lf_{out.stem}_{uuid.uuid4().hex[:8]}.png"
    try:
        _extract_last_video_frame_png(src_video, tmp)
        _reference_image_hold_clip(tmp, out, duration, width, height, fps)
    finally:
        tmp.unlink(missing_ok=True)


def _reference_image_hold_clip(
    img_path: Path,
    out: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
) -> None:
    """静止图（含视频截取的一帧）拉成与成片同分辨率的垫片（居中裁切铺满画布）。"""
    if not img_path.is_file():
        raise FileNotFoundError(f"参考图不存在：{img_path}")
    if duration <= 1e-4:
        duration = 1.0 / float(max(1, fps))
    d = f"{duration:.4f}"
    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase:"
        f"flags=lanczos+accurate_rnd+full_chroma_int,"
        f"crop={width}:{height},"
        f"setsar=1"
    )
    run_ffmpeg(
        [
            _FFMPEG,
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(fps),
            "-i",
            str(img_path),
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=channel_layout=stereo:sample_rate={_STITCH_AUDIO_RATE}",
            "-t",
            d,
            "-vf",
            vf,
            "-r",
            str(fps),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            _STITCH_X264_PRESET,
            "-crf",
            _STITCH_X264_CRF,
            "-pix_fmt",
            "yuv420p",
            *_STITCH_X264_COLOR_OPTS,
            "-c:a",
            "aac",
            "-ar",
            str(_STITCH_AUDIO_RATE),
            "-ac",
            str(_STITCH_AUDIO_CHANNELS),
            "-b:a",
            "128k",
            str(out),
        ]
    )


def write_stitch_manifest_if_missing(
    work_dir: Path,
    *,
    template_rel: str,
    stem: str,
    segments: list[dict[str, Any]],
) -> None:
    """拼接完成后写入/刷新 manifest，供后续留白/对齐读取。"""
    mp = work_dir / "manifest.json"
    from longcat_stitch_timeline import _filter_stitch_segments_for_disk

    items: list[dict[str, Any]] = []
    for seg in _filter_stitch_segments_for_disk(segments, work_dir):
        kind = str(seg.get("kind", ""))
        sid = str(seg.get("id", "")).strip()
        if not sid:
            continue
        if kind in ("scene", "bridge"):
            items.append(
                {
                    "id": sid,
                    "kind": kind,
                    "source_audio_duration_sec": seg.get("source_audio_duration_sec")
                    if seg.get("source_audio_duration_sec") is not None
                    else seg.get("audio_duration_sec"),
                    "audio_duration_sec": seg.get("audio_duration_sec"),
                    "pad_after_sec": seg.get("pad_after_sec", 0.0),
                }
            )
        elif kind == "silent":
            items.append(
                {
                    "id": sid,
                    "kind": "silent",
                    "silent_duration_sec": seg.get("silent_duration_sec"),
                    "pad_after_sec": seg.get("pad_after_sec", 0.0),
                }
            )
    if not items:
        return
    payload = {
        "template_rel": template_rel,
        "stem": stem,
        "items": items,
        "written_by": "stitch_longcat_batch",
    }
    try:
        mp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def stitch_longcat_batch(
    *,
    root: Path,
    work_dir: Path,
    canvas_w: int,
    canvas_h: int,
    canvas_fps: int,
    out_name: str = "longcat_stitched.mp4",
    plan_segments: list[dict[str, Any]] | None = None,
    template_rel: str = "",
    template_stem: str = "",
) -> dict[str, Any]:
    segments = _resolve_longcat_stitch_segments(work_dir, plan_segments=plan_segments)
    write_stitch_manifest_if_missing(
        work_dir,
        template_rel=template_rel,
        stem=template_stem,
        segments=segments,
    )
    if not segments:
        raise ValueError(
            "无法拼接：目录内既无有效的 manifest.json items，也无 sNNN/brNNN.mp4 片段文件。"
        )
    # 以磁盘上 LongCat 片段的真实宽高、帧率为准，避免与模版 canvas 不一致时被强行缩放
    out_w, out_h, out_fps = _stitch_canvas_from_segment_mp4s(
        segments, work_dir, canvas_w, canvas_h, canvas_fps
    )

    norm_dir = work_dir / ".stitch_norm"
    norm_dir.mkdir(parents=True, exist_ok=True)
    pieces: list[Path] = []
    try:
        idx = 0
        # 静音 / gap 垫片：取「当前时间轴」上紧邻的前一段成片（含本段刚归一化后的 mp4）的尾帧
        last_piece_for_pad: Path | None = None
        for seg in segments:
            sid = str(seg.get("id", ""))
            kind = str(seg.get("kind", ""))
            if kind in ("scene", "bridge"):
                mp4 = work_dir / f"{sid}.mp4"
                if not mp4.is_file():
                    raise FileNotFoundError(f"缺少片段视频：{mp4.name}（请先批量渲染）")
                nout = norm_dir / f"n_{idx:04d}.mp4"
                _normalize_video_clip(mp4, nout, out_w, out_h, out_fps)
                pieces.append(nout)
                last_piece_for_pad = nout
                idx += 1
            elif kind == "silent":
                dur = float(seg.get("silent_duration_sec") or 0.0)
                nout = norm_dir / f"n_{idx:04d}.mp4"
                if last_piece_for_pad and last_piece_for_pad.is_file():
                    _freeze_last_frame_hold_clip(
                        last_piece_for_pad, nout, dur, out_w, out_h, out_fps
                    )
                else:
                    _solid_clip(nout, dur, out_w, out_h, out_fps)
                pieces.append(nout)
                last_piece_for_pad = nout
                idx += 1
            else:
                continue

            pad = segment_stitch_pad_after_sec(seg, work_dir / f"{sid}.mp4")
            if pad > 1e-3:
                pout = norm_dir / f"n_{idx:04d}.mp4"
                if last_piece_for_pad and last_piece_for_pad.is_file():
                    _freeze_last_frame_hold_clip(
                        last_piece_for_pad, pout, pad, out_w, out_h, out_fps
                    )
                else:
                    _solid_clip(pout, pad, out_w, out_h, out_fps)
                pieces.append(pout)
                last_piece_for_pad = pout
                idx += 1

        if not pieces:
            raise ValueError("无可拼接片段")

        concat_list = work_dir / ".stitch_concat.txt"
        lines = []
        for p in pieces:
            ap = p.resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{ap}'")
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
        out_path = work_dir / out_name
        run_ffmpeg(
            [
                _FFMPEG,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(out_path),
            ]
        )
        return {
            "stitched_rel": out_path.relative_to(root).as_posix(),
            "duration_sec": ffprobe_duration(out_path),
            "effective_width": out_w,
            "effective_height": out_h,
            "effective_fps": out_fps,
            "template_canvas_width": canvas_w,
            "template_canvas_height": canvas_h,
            "template_canvas_fps": canvas_fps,
        }
    finally:
        shutil.rmtree(norm_dir, ignore_errors=True)
        try:
            (work_dir / ".stitch_concat.txt").unlink(missing_ok=True)
        except OSError:
            pass
        # 清理可能残留的旧版 ``._`` 命名工作产物
        shutil.rmtree(work_dir / "._stitch_norm", ignore_errors=True)
        try:
            (work_dir / "._stitch_concat.txt").unlink(missing_ok=True)
        except OSError:
            pass


_batch_jobs: dict[str, dict[str, Any]] = {}
_batch_lock = threading.Lock()


def batch_job_new() -> str:
    jid = uuid.uuid4().hex[:12]
    with _batch_lock:
        _batch_jobs[jid] = {
            "status": "queued",
            "created": time.time(),
            "segments_total": 0,
            "segments_done": 0,
            "segments_failed": 0,
            "current": "",
            "error": None,
            "errors": [],
            "outputs": [],
        }
    return jid


def batch_job_update(jid: str, **kwargs: Any) -> None:
    with _batch_lock:
        j = _batch_jobs.get(jid)
        if not j:
            return
        j.update(kwargs)


def batch_job_append_error(jid: str, message: str) -> list[str]:
    """Record one non-fatal segment error on a batch job and return all errors."""
    msg = str(message or "").strip()
    if not msg:
        return []
    with _batch_lock:
        j = _batch_jobs.get(jid)
        if not j:
            return []
        errors = j.get("errors")
        if not isinstance(errors, list):
            errors = []
        errors.append(msg)
        j["errors"] = errors
        j["segments_failed"] = int(j.get("segments_failed") or 0) + 1
        j["error"] = msg
        return list(errors)


def batch_job_get(jid: str) -> dict[str, Any] | None:
    with _batch_lock:
        j = _batch_jobs.get(jid)
        return dict(j) if j else None
