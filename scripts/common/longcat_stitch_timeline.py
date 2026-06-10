"""LongCat 批量目录内 ``longcat_stitched.mp4`` 的时间轴：与 ``longcat_batch.stitch`` 顺序一致。"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

_STITCH_OUT_DEFAULT = "longcat_stitched.mp4"
_MP4_SEGMENT_RE = re.compile(r"^(?P<pre>s|br)(?P<num>\d{3})\.mp4$", re.IGNORECASE)


@dataclass(frozen=True)
class LongcatSceneAlign:
    """单镜在 ``longcat_stitched`` 上的口型对齐参数。"""

    stitch_offset_sec: float
    video_sec: float
    pad_sec: float
    source_audio_sec: float
    align_speech_sec: float
    speech_intro_sec: float = 0.0
    media_playback_speed: float = 1.0

    def to_dict(self) -> dict[str, float]:
        return {k: float(v) for k, v in asdict(self).items()}

    @classmethod
    def from_dict(cls, raw: Any) -> LongcatSceneAlign | None:
        if not isinstance(raw, dict):
            return None
        try:
            return cls(
                stitch_offset_sec=float(raw.get("stitch_offset_sec", 0.0)),
                video_sec=float(raw.get("video_sec", 0.0)),
                pad_sec=float(raw.get("pad_sec", 0.0)),
                source_audio_sec=float(raw.get("source_audio_sec", 0.0)),
                align_speech_sec=float(raw.get("align_speech_sec", 0.0)),
                speech_intro_sec=float(raw.get("speech_intro_sec", 0.0)),
                media_playback_speed=float(
                    raw.get("media_playback_speed", 1.0) or 1.0
                ),
            )
        except (TypeError, ValueError):
            return None


def _filter_stitch_segments_for_disk(
    segments: list[dict[str, Any]],
    work_dir: Path,
) -> list[dict[str, Any]]:
    """scene/bridge 须有对应 mp4；silent 段保留（桥接定格垫片）。"""
    out: list[dict[str, Any]] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        kind = str(seg.get("kind", ""))
        sid = str(seg.get("id", "")).strip()
        if kind in ("scene", "bridge"):
            if sid and (work_dir / f"{sid}.mp4").is_file():
                out.append(dict(seg))
        elif kind == "silent":
            out.append(dict(seg))
    return out


def _merge_stitch_segment_plan(
    segments: list[dict[str, Any]],
    plan_segments: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """用模版 plan 补全 manifest/磁盘回退段上缺失的源口播时长等字段。"""
    if not plan_segments:
        return list(segments)
    by_id: dict[str, dict[str, Any]] = {}
    for seg in plan_segments:
        if not isinstance(seg, dict):
            continue
        sid = str(seg.get("id", "")).strip()
        if sid:
            by_id[sid] = seg
    if not by_id:
        return list(segments)

    merged: list[dict[str, Any]] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        out = dict(seg)
        sid = str(out.get("id", "")).strip()
        plan = by_id.get(sid)
        if plan:
            for key in (
                "source_audio_duration_sec",
                "audio_duration_sec",
                "silent_duration_sec",
                "pad_after_sec",
                "kind",
            ):
                if out.get(key) is None and plan.get(key) is not None:
                    out[key] = plan[key]
        merged.append(out)
    return merged


def resolve_longcat_stitch_segments(
    work_dir: Path,
    *,
    plan_segments: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """拼接时间轴：优先 ``manifest.json``；无 manifest 时用模版 plan；最后回退 sNNN/brNNN 扫描。"""
    manifest_items: list[dict[str, Any]] | None = None
    mp = work_dir / "manifest.json"
    if mp.is_file():
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            items = data.get("items")
            if isinstance(items, list) and items:
                manifest_items = list(items)
        except (OSError, json.JSONDecodeError, TypeError):
            pass

    # 拼接 API 传入 plan 时以模版时间轴为准（避免旧 manifest 漏掉后补下的 sNNN，如 s006）
    if plan_segments:
        filtered = _filter_stitch_segments_for_disk(list(plan_segments), work_dir)
        if filtered:
            if manifest_items:
                return _merge_stitch_segment_plan(filtered, manifest_items)
            return filtered

    if manifest_items:
        merged = _merge_stitch_segment_plan(manifest_items, plan_segments)
        filtered = _filter_stitch_segments_for_disk(merged, work_dir)
        if filtered:
            return filtered

    rows: list[tuple[int, int, str]] = []
    for p in work_dir.iterdir():
        if not p.is_file():
            continue
        name = p.name
        if name.startswith("._") or name == _STITCH_OUT_DEFAULT:
            continue
        m = _MP4_SEGMENT_RE.match(name)
        if not m:
            continue
        num = int(m.group("num"))
        pre = m.group("pre").lower()
        kind_order = 0 if pre == "s" else 1
        sid = f"{pre}{m.group('num')}"
        rows.append((num, kind_order, sid))
    rows.sort(key=lambda t: (t[0], t[1]))
    return [
        {"id": sid, "kind": "scene" if sid.startswith("s") else "bridge", "pad_after_sec": 0.0}
        for _, _, sid in rows
    ]


def segment_stitch_pad_after_sec(
    seg: dict[str, Any],
    video_mp4: Path,
    *,
    ffprobe_duration: Callable[[Path], float],
) -> float:
    """口播/桥接镜：留白 = 源音频总时长 − 远端成片时长；其余类型沿用 manifest 字段。"""
    kind = str(seg.get("kind", ""))
    if kind in ("scene", "bridge"):
        raw = seg.get("source_audio_duration_sec")
        if raw is None:
            raw = seg.get("audio_duration_sec")
        if raw is not None:
            try:
                source_f = max(0.0, float(raw))
                if source_f > 1e-6 and video_mp4.is_file():
                    vid_dur = ffprobe_duration(video_mp4)
                    return max(0.0, source_f - vid_dur)
            except (TypeError, ValueError):
                pass
    if kind == "silent":
        return 0.0
    try:
        return max(0.0, float(seg.get("pad_after_sec") or 0.0))
    except (TypeError, ValueError):
        return 0.0


def segment_timeline_duration_sec(
    seg: dict[str, Any],
    work_dir: Path,
    *,
    ffprobe_duration: Callable[[Path], float],
) -> float:
    """该段在 ``longcat_stitched`` 时间轴上占用的秒数（含镜后留白）。"""
    kind = str(seg.get("kind", ""))
    if kind == "silent":
        try:
            return max(0.0, float(seg.get("silent_duration_sec") or 0.0))
        except (TypeError, ValueError):
            return 0.0
    sid = str(seg.get("id", "")).strip()
    if not sid:
        return 0.0
    mp4 = work_dir / f"{sid}.mp4"
    if not mp4.is_file():
        return 0.0
    vid = max(0.0, ffprobe_duration(mp4))
    return vid + segment_stitch_pad_after_sec(seg, mp4, ffprobe_duration=ffprobe_duration)


def stitch_offset_sec_before_scene(
    scene_index: int,
    work_dir: Path,
    *,
    ffprobe_duration: Callable[[Path], float],
) -> float | None:
    """返回 ``s{scene_index:03d}`` 在拼接片中的起点秒数；缺段或无法解析时 ``None``。"""
    if scene_index < 0:
        return None
    target = f"s{int(scene_index):03d}"
    segments = resolve_longcat_stitch_segments(work_dir)
    if not segments:
        return None
    offset = 0.0
    found_target = False
    for seg in segments:
        sid = str(seg.get("id", "")).strip()
        if sid == target:
            found_target = True
            break
        offset += segment_timeline_duration_sec(
            seg, work_dir, ffprobe_duration=ffprobe_duration
        )
    if not found_target:
        return None
    return max(0.0, offset)


def _probe_voice_source_audio_sec(
    scene_index: int,
    root: Path,
    voice_stem: str,
    scene: dict[str, Any] | None,
    work_dir: Path,
    *,
    ffprobe_duration: Callable[[Path], float],
) -> float | None:
    """分镜源口播时长：与 LongCat 批量提交时使用的 ``voice/{stem}_sNNN`` 一致。"""
    if voice_stem:
        for name in (
            f"{voice_stem}_s{int(scene_index):03d}.mp3",
            f"{voice_stem}_s{int(scene_index):03d}_local.m4a",
            f"{voice_stem}_s{int(scene_index):03d}_local.mp3",
        ):
            p = (root / "voice" / name).resolve()
            if p.is_file():
                d = ffprobe_duration(p)
                if d > 1e-6:
                    return d
    if isinstance(scene, dict):
        audio_key = str(scene.get("audio", "")).strip()
        if audio_key:
            p = (root / audio_key).resolve()
            if p.is_file():
                d = ffprobe_duration(p)
                if d > 1e-6:
                    return d
    submit = work_dir / ".submit_audio" / f"s{int(scene_index):03d}.mp3"
    if submit.is_file():
        d = ffprobe_duration(submit)
        if d > 1e-6:
            return d
    return None


def resolve_longcat_scene_align(
    scene_index: int,
    work_dir: Path,
    root: Path,
    voice_stem: str,
    scene: dict[str, Any] | None,
    *,
    align_speech_sec: float,
    speech_intro_sec: float = 0.0,
    media_playback_speed: float = 1.0,
    ffprobe_duration: Callable[[Path], float],
) -> LongcatSceneAlign | None:
    """解析单镜 LongCat 片段（``sNNN`` 口型 + 留白）与成片口播时长的对齐参数。"""
    off = stitch_offset_sec_before_scene(
        scene_index, work_dir, ffprobe_duration=ffprobe_duration
    )
    if off is None:
        return None
    sid = f"s{int(scene_index):03d}"
    mp4 = work_dir / f"{sid}.mp4"
    if not mp4.is_file():
        return None
    video_sec = max(0.0, ffprobe_duration(mp4))

    segments = resolve_longcat_stitch_segments(work_dir)
    seg_meta: dict[str, Any] = {}
    for seg in segments:
        if str(seg.get("id", "")).strip() == sid:
            seg_meta = seg
            break
    pad = segment_stitch_pad_after_sec(
        seg_meta, mp4, ffprobe_duration=ffprobe_duration
    )

    source = _probe_voice_source_audio_sec(
        scene_index, root, voice_stem, scene, work_dir, ffprobe_duration=ffprobe_duration
    )
    if source is None or source < 1e-6:
        source = video_sec + pad
    if pad < 1e-6 and source > video_sec + 0.05:
        pad = max(0.0, source - video_sec)

    spd = float(media_playback_speed)
    if not (spd > 0 and spd < 100):
        spd = 1.0

    return LongcatSceneAlign(
        stitch_offset_sec=off,
        video_sec=video_sec,
        pad_sec=pad,
        source_audio_sec=max(source, video_sec + pad),
        align_speech_sec=max(1e-6, float(align_speech_sec)),
        speech_intro_sec=max(0.0, float(speech_intro_sec)),
        media_playback_speed=spd,
    )


def map_scene_local_to_stitch_media_sec(
    align: LongcatSceneAlign | dict[str, Any],
    local_t: float,
) -> float:
    """将分镜内时间轴秒数映射到 ``longcat_stitched`` 上的 seek 位置。

    - 标题/片头段（``local_t < speech_intro``）：片段起点（口型 t=0）。
    - 正文口播：按 ``align_speech_sec`` 与 ``source_audio_sec``（口型视频+留白）线性拉伸。
    - 口型段内走 Lip 视频；留白段定格在口型最后一帧。
    """
    a = align if isinstance(align, LongcatSceneAlign) else LongcatSceneAlign.from_dict(align)
    if a is None:
        return max(0.0, float(local_t))

    t = max(0.0, float(local_t))
    intro = max(0.0, a.speech_intro_sec)
    base = max(0.0, a.stitch_offset_sec)
    vid = max(0.0, a.video_sec)
    ref = max(a.source_audio_sec, vid + a.pad_sec, 1e-6)
    align_dur = max(1e-6, a.align_speech_sec)

    if t < intro + 1e-6:
        return base

    body_t = t - intro
    content_t = body_t * (ref / align_dur)
    content_t = min(max(0.0, content_t), max(ref - 1e-4, 0.0))

    if vid > 1e-6 and content_t <= vid:
        seg_pos = content_t
    elif vid > 1e-6:
        seg_pos = max(0.0, vid - 1e-3)
    else:
        seg_pos = 0.0

    spd = max(0.05, min(20.0, float(a.media_playback_speed)))
    return base + seg_pos / spd


def longcat_batch_dir_from_background_media(media_path: Path) -> Path | None:
    """若 ``media`` 为批量目录下的 ``longcat_stitched.mp4``，返回该目录。"""
    if not media_path.is_file():
        return None
    if media_path.name.lower() != _STITCH_OUT_DEFAULT:
        return None
    parent = media_path.parent
    if "longcat_batch" not in parent.as_posix().split("/"):
        return None
    return parent


def attach_longcat_scene_align(
    scene: dict[str, Any],
    scene_index: int,
    *,
    background_cfg: dict | None,
    root: Path,
    voice_stem: str,
    align_speech_sec: float,
    speech_intro_sec: float = 0.0,
    ffprobe_duration: Callable[[Path], float],
) -> str | None:
    """写入 ``scene['_longcat_align']``；成功时可选返回日志说明。"""
    scene.pop("_longcat_align", None)
    if not isinstance(background_cfg, dict) or not background_cfg.get("enabled"):
        return None
    raw_media = (
        background_cfg.get("media")
        or background_cfg.get("image")
        or background_cfg.get("image_path")
    )
    rel = str(raw_media or "").strip()
    if not rel:
        return None
    media_path = (root / rel).resolve()
    work_dir = longcat_batch_dir_from_background_media(media_path)
    if work_dir is None:
        return None
    try:
        spd = float(background_cfg.get("media_playback_speed", 1.0) or 1.0)
    except (TypeError, ValueError):
        spd = 1.0
    align = resolve_longcat_scene_align(
        scene_index,
        work_dir,
        root,
        voice_stem,
        scene,
        align_speech_sec=align_speech_sec,
        speech_intro_sec=speech_intro_sec,
        media_playback_speed=spd,
        ffprobe_duration=ffprobe_duration,
    )
    if align is None:
        return None
    scene["_longcat_align"] = align.to_dict()
    ratio = align.source_audio_sec / align.align_speech_sec
    hint = (
        f"口型对齐：拼接段 s{int(scene_index):03d} 口型 {align.video_sec:.2f}s + 留白 {align.pad_sec:.2f}s "
        f"≈ 源口播 {align.source_audio_sec:.2f}s；成片正文 {align.align_speech_sec:.2f}s"
    )
    if abs(ratio - 1.0) > 0.08:
        hint += f"（拉伸比 {ratio:.3f}）"
    return hint


def resolve_background_timeline_base_sec(
    scene_index: int,
    t_cursor: float,
    background_cfg: dict | None,
    root: Path,
    *,
    ffprobe_duration: Callable[[Path], float],
    drift_warn_sec: float = 0.35,
) -> tuple[float, str | None]:
    """口播底片在 ``longcat_stitched`` 上的本镜片段起点（秒）。分镜内 seek 见 ``map_scene_local_to_stitch_media_sec``。"""
    pipeline_base = max(0.0, float(t_cursor))
    if not isinstance(background_cfg, dict) or not background_cfg.get("enabled"):
        return pipeline_base, None
    raw_media = (
        background_cfg.get("media")
        or background_cfg.get("image")
        or background_cfg.get("image_path")
    )
    rel = str(raw_media or "").strip()
    if not rel:
        return pipeline_base, None
    media_path = (root / rel).resolve()
    work_dir = longcat_batch_dir_from_background_media(media_path)
    if work_dir is None:
        return pipeline_base, None
    off = stitch_offset_sec_before_scene(
        scene_index, work_dir, ffprobe_duration=ffprobe_duration
    )
    if off is None:
        return pipeline_base, None
    drift = abs(off - pipeline_base)
    if drift <= 1e-3:
        return off, None
    hint = (
        f"本镜 longcat 片段起点 {off:.3f}s（成片时间线 {pipeline_base:.3f}s，差 {drift:.2f}s）"
    )
    if drift >= float(drift_warn_sec):
        hint += "；将按源口播与 20s 口型+留白拉伸对齐"
    return off, hint
