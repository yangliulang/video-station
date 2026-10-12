#!/usr/bin/env python3
"""
口播视频流水线 · 阶段二「渲染成片」：每一段文案 + 专属画面素材 + TTS 配音（时长以配音为准），拼接字幕与输出。

用法（在 video-work/ 下）：
  python3 scripts/render/pipeline_07_render_video.py
  python3 scripts/render/pipeline_07_render_video.py material/日期_主题/config_scenes.json

通用可调（写在主题 `config_scenes.json` 或 `scene/pipeline_scene_template.json5`，与具体口播稿无关）：
  - 分镜主素材：推荐 `scenes[].assets.image` / `assets.video`（或 `assets.primary`）；仍兼容顶层 `image`/`video`/`media`（解析时以 assets 优先）
  - `disclaimer`：根级全局免责声明（FFmpeg drawtext，默认全程、左上小字）；在 ass 烧录字幕之后叠加，见模板示例
  - `global_brand`：根级全片频道角标（默认左下叠字）；`text` 或 `image`/`path`（含圆形视频角标、边缘羽化）在成片最后一遍叠加
  - 分镜间默认**硬切**（无镜尾淡出/片头淡入、无全局镜间静音）；单镜仍可用 `scenes[].gap_after_sec` 或 `bridge_after.pause_before_sec` 控制本镜后停顿
  - `subtitles.min_display_units`：合并过短的字幕行，减少「一个字一行」（默认约 10）
  - `subtitles.max_chars`：单行字幕显示宽度预算（不传则按画布与字号自动推算）
  - `subtitles.bridge_font_name` / `bridge_font_size` / `bridge_margin_v` / `bridge_italic` / `bridge_underline`：`bridge_after` 过渡段烧录字幕的 ASS 样式（与主字幕 Main 区分；默认 PingFang SC、略小字号、底边距略抬、默认非斜体、默认无下划线）
  - `render.burn_subtitles`：是否把 ASS 字幕烧录进视频，默认 true；false 时仍会输出字幕 sidecar，且 disclaimer/global_brand 仍可单独叠加
  - `audio_fx`：按 `scenes[].emotion_tag` 从音效库混入短 SFX（默认关闭，见 docs/EMOTION_TAGS_AND_SFX.md）
  - `scenes[].tts_overrides`：可选，与根级 `tts` 浅合并后再合成该 scene 旁白（用于分镜级语速、参考音频等）
  - `scenes[].tts_text`：可选，仅用于 TTS 朗读的文案；未写时与原先一致（用 `text`）。若与 `text` 不同，字幕仍以 `text` 为准断句与显示；热词 `timing_mode=spoken_text` 若无法在朗读稿中定位，会依赖 `subtitle_match` / 字幕同步
  - `scenes[].audio` 预录旁白时，默认仍按「字数比例」把整段口播时长分给各字幕行，与真实语速易错位；可写 `scenes[].subtitle_segments`（每行 `text` + `start_sec`/`end_sec`，相对本镜口播起点秒）精确对齐，或设 `subtitles.timing_mode` / `scenes[].subtitle_timing_mode` 为 `equal`（按行均分）、`speech_weighted`（按中英词与标点停顿估算口播节奏）、`proportional_display`（按显示宽度加权）等
  - `preview`：指定 `image` 后默认复制为侧栏 `{stem}{filename_suffix}.*`（网页 poster）；可选 `embed_in_mp4` 将同图以 mjpeg **attached_pic** 写入 MP4（访达图标仍可能采主轨采样帧，见 docs）。**不再**把预览图叠入主视频轨首/末帧。
  - 根模板可为 **JSON5**（`scene/pipeline_scene_template.json5`，可写注释，需 `pip install json5`）；主题配置仍可用纯 `.json`
  - `scenes[].bridge_after`：写在**哪一镜**就在**该镜片尾**（口播与主画面段结束后）接一段过渡视频，再进入下一镜；**最后一镜**也可写，过渡接在全片末尾。`subtitle`/`text`/`scene_title.text` 为过渡烧录字幕（无 ASR）。`pipeline_06` 若写了过渡口播会 T2A 并写入 `_pipeline_bridge_tts_mp3`；有复刻音且 `use_video_audio` 且素材有音轨时默认 **amix 同播**（`mix_tts_with_video_audio` 默认 true）；仅复刻 / 仅素材 / 静音见分支。另有 `max_duration_sec`、`source_start_sec`、`fit_mode`、`motion`（默认 `static`）等。**进入素材前后间隔**：`pause_before_sec`（若写在本对象内则**替代**同镜 `gap_after_sec`，作为口播结束至过渡素材之间的静音秒数）、`pause_after_sec`（过渡段内容结束后、下一镜之前的黑场+静音秒数；过渡烧录字幕仍以过渡视频时长为准，不含本尾段；最后一镜时即为全片末尾黑场）。**全局 BGM**：默认 `mute_bgm: true`（或未写），在过渡**素材有效编码时长**内将全局 bed 压至静音；`pause_before_sec` / `pause_after_sec` 段仍正常铺 BGM。设 `mute_bgm: false` 则过渡全程保留 BGM
  - `scenes[].scene_title`：可选，在画面上叠加分镜标题或短时金句（drawtext + enable 时间窗）。对象内可写 `sfx`（或 `sfx_path`/`audio`）及 `sfx_gain_db`、`sfx_max_duration_sec`，在标题出现时刻（默认 `start`，可用 `sfx_start_sec` 覆盖）叠短音效。另可设 `speak_before_body`（或 `narrate_title_first`）为 true：先按同一 TTS 合成朗读 `text`，再 `pause_after_title_sec`（默认约 1.5s， clamp 0.5～3）静音，可选 `pause_before_body_extra_sec` 追加静音，最后合成 `scenes[].text` 正文口播；打字机可调 `typewriter_anim_fraction` 等。字幕与热词时间轴相对正文段平移。`hold_assets_until_body`（默认 true）：该段时长内仅铺全局 `background` 底色/底图，不展示本分镜 `assets` 主轨与 broll，正文开始后再按原逻辑展示素材，见 docs/SHORT_VIDEO_STYLE_RESEARCH.md 第三节。（旧键 `overlay_text` 仍兼容读取，新稿请只用 `scene_title`。）
  - `scenes[].assets.broll[].transition`：相邻素材衔接，`cut`（默认）或 `fade`（xfade；全局硬切时 fade 等效于 cut）
  - `scenes[].assets.mute_video`：默认 true；主轨与 broll 中的**视频**素材是否静音（false 时抽取素材音轨与口播时间线 amix）。`assets.broll[]` 单项可写 `mute_video` 覆盖。多段素材且衔接为 fade 时暂不支持混入素材音轨
  - `scenes[].assets.motion`：主轨画面动效，`pan`（默认）为随时间平移裁切；`static` / `none` / `still` 为**无动画**、全程居中裁切
  - `background.media_playback_speed`（可选，默认 **1**，常量 ``DEFAULT_MEDIA_PLAYBACK_SPEED``；同义 `playback_speed`）：根级 `background.media` 为**视频**时调节底片相对倍速（`>1` 加快、`<1` 放慢）；`0`/非正数与热词同义键一致，按默认值 **1**；静图/纯色底忽略。钩子叠层视频写 ``hooks.<id>.media_playback_speed`` 时，未写 ``duration_sec`` 的叠层时间窗按 **源时长÷倍速** 钉在时间轴上（倍速播完即关，不循环到原片长）
  - `default_assets`：分镜**未**提供主素材（无 `assets.image` / `assets.video` 等）时，与 `scenes[].assets` 合并，分镜字段覆盖根级；至少须含 `image` 或 `video`（或同义 **`path`**）之一，供全片缺素材分镜共用
  - `scene_title_defaults`（根级；旧名 `overlay_text_defaults` 仍可读）：全片分镜叠字默认（与 `scenes[].scene_title` 同字段，**不含**每镜必异的 `text`）；并入各镜 `scene_title`，**分镜覆盖根级**。未写分镜 `scene_title` 时不注入。（仅存旧键 `overlay_text` 的分镜仍会对该键合并。）
    - `hotwords_defaults` / `hotword_defaults`（根级）：**仅 `text`、未声明 `media`/`media_group` 的纯文案热词**在烧录字幕**同一行 Dialogue** 内高亮（匹配子串、`font_size`/`uniform_font_size`、`ink_color`/`font_color`），高亮时长与该行字幕一致。热词片段字号为 ``max(显式 uniform_font_size/font_size, 本行字幕字号×emphasis_scale+emphasis_boost_px)``；未写 ``emphasis_scale`` 时默认 **1.1**；``emphasis_scale: 1`` 且不写 boost 时仅取显式字号与基准的 max。烧录色自 `subtitles.font_color`（Bridge 为 `bridge_font_color`）。可选 **`ink_progress`** / **`ink_progress_duration_sec`**、词级 `sfx` 等。声明了 media 的热词仍走叠层与音效。热词 **media 为视频**时可写 `media_playback_speed` 等；与 `scenes[].hotwords_defaults` 浅合并，**分镜覆盖根级**
    - **口播对齐染色**（默认开）：`subtitle_ink_sync_speech` 未写或为 true 时，`instant` / `karaoke` / `smooth` 的 ASS 时间轴按**本行字幕时长 × 热词在该行规范化文案中的 timing 单位占比**插值（与同镜 `estimate_hotword_span_from_spoken` 一致，非 ASR 音素）；口播未到热词前热词字形与常文**同色、同基准字号**（不提前应用 ``emphasis_scale`` 放大），进入窗口后再与染色同步过渡到强调字号/高亮色。写 **`subtitle_ink_sync_speech: false`** 则恢复旧行为（自该行 0ms 起整行窗渐变/瞬时高亮，扫色字元自始即强调字号）。
  - 热词与 `scene_title` 共用**同一分镜时间轴**（从 0 秒起计）。`speak_before_body` 时正文从 `_scene_speech_intro_sec` 起（标题 TTS + `pause_after_title_sec` + 可选 `pause_before_body_extra_sec`，由合成阶段写入）。默认 `restrict_to_body_after_title: true`（可在 `hotwords_defaults`/单条热词关闭）：热词 `start` 不低于该时刻，避免叠在标题段；需故意叠在标题上时设 `allow_during_title_intro: true` 或手写 `t_in_sec`/`t_sec`
  - `scenes[].bgm_segment`：根级 `bgm.enabled` 时，可仅用分镜 `path` 铺 bed（可无全局曲）；可选 `gain_db`、`loop`、`crossfade_in_sec`/`crossfade_out_sec`。根级 `bgm.segment_crossfade_sec` 控制镜间 acrossfade 默认时长
  - `render.audio_tracks`：可选分轨输出；`enabled: true` 时默认仅导出 `*_spoken.*`（口播），可用 `sidecar_scope: all` 额外导出 `*_full_mix.*` 与 `*_other.*`；`mux_multi_track` 控制是否写入同一 mp4 多音轨（默认 false）；`sidecar_format` 可选 `m4a`（默认）/`wav`
  - `scenes[].hooks.<id>`：纯文本叠层为 FFmpeg `drawtext`，**默认不画** `box` 半透明底（仅描边字）；根级 `hooks_defaults` 里写 `box: true` 可统一开启底；单钩可再覆盖。`boxcolor` / `boxborderw` 仅在 `box` 为真时生效。`hooks_defaults` 顶层可与 `hook_1` 等并列写 `font_size`、`box` 等标量，会并入每个 hook id 的合并配置。可选 **`font`**（或 **`font_family`** / **`font_name`**）：**系统字库中的字体名**（如 ``PingFang SC``、``Source Han Sans SC``），由 ``fc-match``（fontconfig）或常见目录扫描解析为 `fontfile`；解析失败时回退 `find_font_file()`。另可写 **`fontfile`** 为**本机绝对路径**作覆盖（不推荐模版内写死路径）。**叠层动效**（文案与图视频均适用）：`hook_enter` / `hook_exit` 为预设 id（同义 `enter_preset` / `exit_preset`、`hook_enter_preset` / `hook_exit_preset`），`hook_anim_duration_sec` 为入/出场时长（可选 `hook_enter_duration_sec` / `hook_exit_duration_sec`）；预设含 `none`、`fade_in`、`fade_out`、`slide_up` / `slide_down` / `slide_left` / `slide_right`、`zoom_in`（媒体为主）、`pop_in`、`paste` 等，见 ``scripts/render/hook_overlay_motion.py``。**多段递进叠画**：同一钩无显式可选 ``text``、无解析到的图/视频素材、``overlay_segments`` 至少 2 条且（可选）``overlay_stack_preset`` 指明集中叠画风格时，各段顺序入画、同框保留，见 ``scripts/render/hook_overlay_segments.py``；未写 ``duration_sec`` 时总长按字数/预设推断。**时间重叠错位**：前序钩仍显示时后序钩默认垂直错位以免挤在同一中心，可 `hook_stack_avoid_overlap: false` 关闭，或 `hook_stack_step_px` 调步长。**钩子音效**（与热词 SFX 同轨混入）：`sfx_enter` / `sfx_exit`（或 `hook_sfx_enter` / `hook_sfx_exit`，或嵌套 `hook_sfx: { enter: { path, gain_db, max_duration_sec, offset_sec }, exit: {…} }`）为相对项目根或 `audio` 库的路径；可选 `sfx_enter_gain_db` / `sfx_exit_gain_db`（默认约 -10）、`sfx_enter_max_duration_sec` / `sfx_exit_max_duration_sec`（默认约 0.8s）、`sfx_enter_offset_sec` / `sfx_exit_offset_sec`（相对叠层开始/结束时刻的秒偏移）。**跨镜叠层**（仅图/视频）：单钩 ``span_next_scene: true`` 时，本镜内叠层可拉长至镜尾，未播完的素材在**紧邻下一镜**正文段从 t=0 接续（``bridge_after`` 为独立拼接段，接续落在下一镜 ``part_*_v`` 上，不经过过渡片）；仅支持相邻镜，可链式延续多镜；接续段不重复叠 ``drawtext`` 文案、不播入场音效，离场音效在素材真正结束时播放
  - **`scenes[].hooks.<id>.narration_pip`**：全局口播视频**小窗**（默认与根级 ``background.media`` **视频底**同源；无视频底时可回退主轨 ``assets`` / ``default_assets`` 的 **video/media**；可写 ``video`` 覆盖为其它文件）。底片为 ``material/longcat_batch/.../longcat_stitched.mp4`` 时，**每镜**按拼接轴 ``sNNN`` 起点 seek（与单镜试跑一致），**不**用成片 ``t_cursor`` 累计（后者含 bridge/钩子静音等，与 LongCat 片段轴易漂移）。字幕/混音仍按成片时间线。外形由 ``shape`` 控制：**方形**（默认，同义 ``square`` / ``rect`` / ``rectangle``）或 **圆形**（``circle`` / ``round`` / ``circular``）。对象内 ``enabled: true`` 时生效；内置默认几何见 ``DEFAULT_HOOK_NARRATION_PIP``（``margin_top_px`` **60**、``margin_left_px`` **22**、``margin_right_px`` **22**、``inner_scale`` **1.5**、``inner_offset_x`` **20**、``inner_offset_y`` **-40**、``shape`` **square**；可与根级 ``hooks_defaults.narration_pip`` 及单钩浅合并覆盖）。另可选 ``size_ratio``（方形为边长、圆形为直径，相对画布宽，默认 **0.2**）、``position``（仅 ``left`` / ``center`` / ``right``，默认 **left**；旧写法 ``top_left`` / ``top_right`` / 四角等会规范到此三者）、``margin_px``（未单独写的边暂缺时用，默认 **22**）、``margin_bottom_px``、``overlay_offset_x`` / ``overlay_offset_y``、圆形时 ``circle_feather_px`` 等。几何：**left** / **right** 为上沿 ``margin_top_px``（默认距顶 60px）、左右距边 ``margin_left_px`` / ``margin_right_px``（默认各 22px）；**center** 为**水平居中**，垂直方向与左右一致，取 ``margin_top_px``（默认距顶 60px；仍可加 ``overlay_offset_*`` 微调）。启用时合成顺序为：钩子图/视频 + 热词 **media** → 小窗 → 钩子 **drawtext** + 热词 **text**（烧录字幕仍在更后），故小窗不被热词媒体或钩子媒体遮挡。
  - `bgm.global`：`gain_db` 为全局 bed 音量（dB，越大越响，如 -12 比 -20 更响）；可选 `boost_db`（同义 `gain_boost_db`）叠加到 `gain_db` 上，便于在保留基准电平时单独加大/减小配乐。钩子 ``is_mixin_timeline`` 为真时默认在叠层时段压低 BGM，显式 ``is_mute_bgm`` 可覆盖；钩后恢复
  - 钩子 ``is_mixin_timeline``：成片会按钩位把**正文口播分段重算**（插入与视频等长的静音）。分段配音若存在 ``minimax._pipeline_resolved_voice_id``（由 ``pipeline_06`` 写入）、或根级 ``minimax.voice_id``、或环境变量 ``MINIMAX_TTS_VOICE_ID``，则走 **MiniMax T2A**；否则回退根级 ``tts``（默认易为 ``say``）。标题轨仍用 ``*_title.mp3``。分段 T2A 与 ``pipeline_06`` 共用 **``minimax.cache``** 与 ``--no-minimax-cache`` / ``MINIMAX_VOICE_CACHE`` 开关，缓存文件在 ``<cache.dir>/mixin_t2a/<指纹>.mp3`` + 同目录 ``*.minimax.meta.json``（与整段 T2A sidecar 规则一致）。
  - `render.cache`：增量渲染缓存（`enabled`、`dir`，默认 `.render_cache`）；指纹命中则跳过同配置下的分镜时间线音频、分镜画面编码与 bridge 重算。`--no-cache` 或环境变量 `RENDER_CACHE=0` 强制全量重跑；根级 `render_debug: true` 时也不走缓存（等同关缓存），且指纹 stamp 带 `-rd` 后缀。分镜指纹里口播正文以**去钩稿**为准，另含 `hook_layout`（仅钩 id、在去钩稿中的起点，**不含**钩内字）；改钩内展示文案不使缓存失效
  - `scenes[].render_break`：为 true 时成片只渲染从首镜到该镜（含），**其下分镜不参与成片**（加载配置后截断）；与 `pipeline_06` 一致，便于只测前半段。多镜标记时以最先出现的分镜为准
  - `scenes[].render_continue`：为 true 时**跳过本分镜**（不跑该镜 TTS/音轨扩展/画面编码，不参与时间线；`pipeline_06` 亦跳过该镜 T2A）。须至少有一镜未标记，否则无可成片

依赖：ffmpeg-full（含 subtitles）、ffprobe。默认压低 FFmpeg 日志（无 banner、无逐帧进度、无 Input/Stream 等）；调试可设环境变量 ``RENDER_FFMPEG_VERBOSE=1`` 恢复完整 stderr。

旁白 TTS：未写 `tts.engine` 时默认 `edge_tts`（在线，失败回退 `say`）；根级 `local_tts_debug: true` 且未写 `engine` 时同样默认 `edge_tts`（纯离线可显式 `say` / `macos_say` / `gpt_sovits` 等）；也可为每 scene 提供 `audio` 预录 m4a。详见 `voices/README.md`。
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

_SCRIPTS_ROOT = Path(__file__).resolve().parents[1]
# 须包含 scripts/ 本目录，才能 `import minimax.*`（如 is_mixin_timeline 分段 T2A）
_sr = str(_SCRIPTS_ROOT)
if _sr not in sys.path:
    sys.path.insert(0, _sr)
for _d in ("common", "render", "topic"):
    _p = str(_SCRIPTS_ROOT / _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hook_markers import hook_layout_for_fingerprint, parse_hook_markers, strip_hook_markers
from hook_overlay_motion import (
    hook_drawtext_motion,
    hook_expr_add_py_offset,
    hook_media_chain_suffix,
    hook_media_overlay_xy,
    hook_overlay_stack_depth,
    hook_stack_vertical_shift_px,
    resolve_hook_motion_from_cfg,
)
from hook_lr_layout import (
    build_lr_layout_layers,
    hook_cfg_uses_lr_layout,
    normalize_hook_lr_layout_preset,
    parse_lr_hook_sides,
)
from hook_overlay_segments import (
    expand_hook_overlay_segment_plan,
    normalize_overlay_stack_preset_key,
    normalized_overlay_segments,
    hook_cfg_eligible_for_overlay_segment_stack,
    overlay_segments_smart_window_sec,
)

from minimax.pipeline_05_minimax_voice import (
    minimax_pronunciation_dict_from_cfg,
    minimax_voice_setting_from_cfg,
)

from minimax.minimax_voice_cache import (
    minimax_cache_enabled,
    minimax_cache_root,
    save_t2a_sidecar,
    t2a_cache_key,
    t2a_identity,
    try_skip_t2a,
)

from load_json_config import (
    load_json_config,
    scene_skips_render_continue,
    truncate_scenes_at_render_break,
)
from longcat_stitch_timeline import (
    attach_longcat_scene_align,
    map_scene_local_to_stitch_media_sec,
    resolve_background_timeline_base_sec,
)
from term_style import (
    SpinnerThread,
    fmt_label_path,
    path_for_log,
    style_dim,
    style_heading,
    style_path,
    style_tag,
    style_warn,
    tty_spinner_stream,
)

# 视频素材 ``media_playback_speed`` / ``playback_speed`` 未写、≤0 或非有限时的默认值（与文档一致，数值为 1）
DEFAULT_MEDIA_PLAYBACK_SPEED = 1.0

try:
    from pipeline_04_scaffold_topic import (
        ffmpeg_escape_path,
        find_font_file,
        resolve_font_file_by_query,
        rewrite_formal_phrases,
        strip_structural_labels,
    )
except Exception:
    def rewrite_formal_phrases(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def strip_structural_labels(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def ffmpeg_escape_path(path: Path) -> str:
        value = str(path)
        value = value.replace("\\", "\\\\").replace(":", r"\:")
        value = value.replace("'", r"\'")
        return value

    def find_font_file() -> Path | None:
        font_dirs = [
            Path.home() / "Library/Fonts",
            Path("/Library/Fonts"),
            Path("/System/Library/Fonts"),
        ]
        candidates: list[Path] = []
        for font_dir in font_dirs:
            if not font_dir.exists():
                continue
            for pattern in (
                "*SourceHanSans*Heavy*.otf",
                "*SourceHanSans*Bold*.otf",
                "*SourceHanSans*.otf",
            ):
                candidates.extend(sorted(font_dir.glob(pattern)))
        return candidates[0] if candidates else None

    def resolve_font_file_by_query(query: str) -> Path | None:
        return None

_FFMPEG_FULL = Path("/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg")
_FFPROBE_FULL = Path("/opt/homebrew/opt/ffmpeg-full/bin/ffprobe")
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg"}
_SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
_SUPPORTED_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
_GPT_SOVITS_STATE: dict[str, str | None] = {
    "api_base": None,
    "gpt_weights": None,
    "sovits_weights": None,
    "api_log_path": None,
}


def ffmpeg_bin() -> str:
    if os.environ.get("FFMPEG"):
        return os.environ["FFMPEG"]
    if _FFMPEG_FULL.is_file():
        return str(_FFMPEG_FULL)
    return "ffmpeg"


def ffprobe_bin() -> str:
    if os.environ.get("FFPROBE"):
        return os.environ["FFPROBE"]
    if _FFPROBE_FULL.is_file():
        return str(_FFPROBE_FULL)
    return "ffprobe"


def _ffmpeg_global_quiet_prefix() -> list[str]:
    """默认精简 FFmpeg 输出；``RENDER_FFMPEG_VERBOSE=1`` 时保持调用方原样参数。"""
    v = os.environ.get("RENDER_FFMPEG_VERBOSE", "").strip().lower()
    if v in ("1", "true", "yes", "on"):
        return []
    return ["-hide_banner", "-nostats", "-loglevel", "error"]


def run(cmd: list[str], cwd: Path | None = None) -> None:
    if not cmd:
        raise RuntimeError("empty command")
    # ffmpeg 的进度与绝大多数诊断在 stderr；沿用 stderr→stdout 便于长任务时管道不空读
    if Path(cmd[0]).name == "ffmpeg":
        quiet = _ffmpeg_global_quiet_prefix()
        cmd = [cmd[0], *quiet, *cmd[1:]] if quiet else cmd
        p = subprocess.run(cmd, cwd=cwd, stderr=sys.stdout, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"命令失败 ({p.returncode}): {' '.join(cmd)}")
        return
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if p.returncode != 0:
        sys.stderr.write(p.stderr or p.stdout or "")
        raise RuntimeError(f"命令失败 ({p.returncode}): {' '.join(cmd)}")


def ffprobe_duration(path: Path) -> float:
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr)
    return float(p.stdout.strip())


def _parse_r_frame_rate(s: str) -> float | None:
    """解析 ffprobe 的 r_frame_rate（如 ``60/1``、``30000/1001``）为 float。"""
    t = str(s).strip()
    if not t or t in ("0/0", "N/A", "nan"):
        return None
    if "/" in t:
        a, _, b = t.partition("/")
        try:
            x, y = float(a), float(b)
            if y == 0:
                return None
            return x / y
        except ValueError:
            return None
    try:
        return float(t)
    except ValueError:
        return None


def ffprobe_video_r_frame_rate(path: Path) -> float | None:
    """首个视频流的 ``r_frame_rate``；失败或无效时返回 ``None``。"""
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=r_frame_rate",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return None
    line = (p.stdout or "").strip().splitlines()
    if not line:
        return None
    return _parse_r_frame_rate(line[0])


def ffprobe_video_stream_duration(path: Path) -> float | None:
    """仅 v:0 的 ``stream.duration``（秒）；无则 ``None``（勿与更长的 format.duration 混用）。"""
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return None
    line = (p.stdout or "").strip().splitlines()
    if not line or line[0] in ("N/A", ""):
        return None
    try:
        x = float(line[0])
        return x if x > 1e-9 else None
    except ValueError:
        return None


def ffprobe_video_nb_frames(path: Path) -> int | None:
    """v:0 的 ``nb_frames``；未知或非正时 ``None``。"""
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=nb_frames",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        return None
    line = (p.stdout or "").strip().splitlines()
    if not line or line[0] in ("N/A", ""):
        return None
    try:
        n = int(line[0])
        return n if n > 0 else None
    except ValueError:
        return None


def ffprobe_has_audio(path: Path) -> bool:
    cmd = [
        ffprobe_bin(),
        "-v",
        "error",
        "-select_streams",
        "a",
        "-show_entries",
        "stream=index",
        "-of",
        "csv=p=0",
        str(path),
    ]
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.returncode == 0 and bool((p.stdout or "").strip())


def _resolve_preview_source(cfg: dict, root: Path) -> tuple[dict, Path] | None:
    """返回 (preview 子 dict, 素材绝对路径)；未配置或无效则 None。"""
    raw = cfg.get("preview")
    if raw is False:
        return None
    if not isinstance(raw, dict):
        return None
    if not bool(raw.get("enabled", True)):
        return None
    rel = str(raw.get("image", raw.get("path", ""))).strip()
    if not rel:
        return None
    src = (root / rel).resolve()
    if not src.is_file():
        print(f"警告: preview.image 不存在，已跳过预览图: {src}", file=sys.stderr)
        return None
    return raw, src


def copy_preview_image_if_configured(cfg: dict, root: Path, out_path: Path) -> Path | None:
    """将 preview.image 复制到成片同目录，供网页 poster 等。"""
    resolved = _resolve_preview_source(cfg, root)
    if resolved is None:
        return None
    raw, src = resolved
    suffix = str(raw.get("filename_suffix", "_poster")).strip() or "_poster"
    dst = out_path.parent / f"{out_path.stem}{suffix}{src.suffix}"
    shutil.copy2(src, dst)
    return dst


def embed_preview_attached_pic_in_mp4(video_path: Path, image_path: Path) -> None:
    """
    将静态图作为第二条视频轨（mjpeg、disposition=attached_pic）封进 MP4。
    部分播放器与元数据工具会显示该封面；macOS 访达图标**仍可能**使用主视频轨采样帧，不保证与本图一致。
    """
    tmp = video_path.with_name(f"{video_path.stem}._embed{video_path.suffix}")
    has_a = ffprobe_has_audio(video_path)
    cmd: list[str] = [
        ffmpeg_bin(),
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(image_path),
        "-map",
        "0:v:0",
    ]
    if has_a:
        cmd.extend(["-map", "0:a:0"])
    cmd.extend(
        [
            "-map",
            "1:v:0",
            "-c:v:0",
            "copy",
            "-c:v:1",
            "mjpeg",
            "-disposition:v:1",
            "attached_pic",
        ]
    )
    if has_a:
        cmd.extend(["-c:a:0", "copy"])
    cmd.append(str(tmp))
    try:
        run(cmd)
    except RuntimeError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    tmp.replace(video_path)


def bridge_after_config_resolves_to_file(bridge: Any, root: Path) -> bool:
    """``bridge_after`` 含有效 ``video``/``path`` 且文件存在于项目根下。"""
    if not isinstance(bridge, dict):
        return False
    rel = _bridge_after_video_rel(bridge)
    if not rel:
        return False
    return (root / rel).resolve().is_file()


def bridge_pause_after_sec(bridge: dict) -> float:
    """过渡段末尾追加的黑场+静音（秒），不参与过渡字幕窗。"""
    raw = bridge.get("pause_after_sec")
    if raw is None:
        return 0.0
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return 0.0


def compute_bridge_core_duration_sec(
    bridge: dict, src: Path, root: Path | None = None
) -> float:
    """与 render_bridge_after_segment 画面/音轨编码长度一致（不含 pause_after_sec 尾段）。"""
    raw_dur = ffprobe_duration(src)
    cap = bridge.get("max_duration_sec")
    cap_f = float(cap) if cap is not None else None
    v_eff = min(raw_dur, cap_f) if cap_f is not None else raw_dur

    t_dur = 0.0
    rel_tts = str(bridge.get("_pipeline_bridge_tts_mp3", "")).strip()
    if root is not None and rel_tts:
        p = (root / rel_tts).resolve()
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
    bridge: dict, src: Path, root: Path | None = None
) -> float:
    """时间线占位：core 过渡编码 + 可选 pause_after_sec 尾静音/黑场。"""
    return compute_bridge_core_duration_sec(bridge, src, root) + bridge_pause_after_sec(
        bridge
    )


def render_bridge_after_segment(
    bridge: dict,
    scene_idx: int,
    root: Path,
    work: Path,
    width: int,
    height: int,
    fps: int,
    background_cfg,
) -> tuple[Path, Path, float]:
    """
    分镜 scene_idx **片尾**过渡视频（再接下一镜或全片结束）：画面缩放进画布，时长默认取源视频（可 max_duration_sec）。
    默认 motion=static；fit_mode stretch 时为整幅拉伸至 WxH（不裁切、与 cover 的放大裁切不同）。
    音频：若有 `_pipeline_bridge_tts_mp3` 且 `use_video_audio` 为 true 且素材有音轨，默认 **amix 叠播** 复刻口播与素材原声（`mix_tts_with_video_audio` 默认 true）；仅 TTS、仅素材、或静音见分支。BGM 拼接时该段沿用 scene_idx 对应分镜的 bgm 配置。
    """
    rel = _bridge_after_video_rel(bridge)
    if not rel:
        raise SystemExit(f"场景 {scene_idx}: bridge_after 缺少 video/path")
    src = (root / rel).resolve()
    if not src.is_file():
        raise SystemExit(f"场景 {scene_idx}: bridge_after 找不到视频 {src}")
    bdur = compute_bridge_core_duration_sec(bridge, src, root)
    ss = float(bridge.get("source_start_sec", 0.0))
    fade_b = float(bridge.get("fade_seconds", 0.0))
    fit_mode = str(bridge.get("fit_mode", "cover")).strip().lower() or "cover"
    fg_scale = float(bridge.get("foreground_scale", 1.0))
    motion_bridge = str(bridge.get("motion", bridge.get("image_motion", "static"))).strip().lower() or "static"

    out_v = work / f"bridge_after_{scene_idx:03d}_v.mp4"
    trim_video_to_duration(
        src,
        bdur,
        out_v,
        width,
        height,
        fps,
        fade_b,
        9000 + int(scene_idx),
        None,
        None,
        background_cfg,
        fit_mode,
        fg_scale,
        ss,
        motion_bridge,
    )
    out_a = work / f"bridge_after_{scene_idx:03d}_a.m4a"
    tts_rel = str(bridge.get("_pipeline_bridge_tts_mp3", "")).strip()
    tts_path = (root / tts_rel).resolve() if tts_rel else None
    has_tts = tts_path is not None and tts_path.is_file()
    use_va = bool(bridge.get("use_video_audio", True))
    has_va = use_va and ffprobe_has_audio(src)
    mix_on = bool(bridge.get("mix_tts_with_video_audio", True))

    if has_tts and has_va and mix_on:
        va_tmp = work / f"_bridge_va_mix_{scene_idx:03d}.m4a"
        tts_tmp = work / f"_bridge_tts_mix_{scene_idx:03d}.m4a"
        try:
            run(
                [
                    ffmpeg_bin(),
                    "-y",
                    "-ss",
                    f"{ss:.4f}",
                    "-i",
                    str(src),
                    "-t",
                    f"{bdur:.4f}",
                    "-vn",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "192k",
                    str(va_tmp),
                ]
            )
            _normalize_bridge_tts_to_m4a(tts_path, bdur, tts_tmp)
            vgdb, tgdb = _bridge_mix_gain_db(bridge)
            _amix_bridge_video_and_tts_audio(
                va_tmp, tts_tmp, out_a, video_gain_db=vgdb, tts_gain_db=tgdb
            )
        finally:
            for p in (va_tmp, tts_tmp):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
    elif has_tts:
        _normalize_bridge_tts_to_m4a(tts_path, bdur, out_a)
    elif has_va:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-ss",
                f"{ss:.4f}",
                "-i",
                str(src),
                "-t",
                f"{bdur:.4f}",
                "-vn",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_a),
            ]
        )
    else:
        make_silence_m4a(bdur, 44100, out_a)
    return out_v, out_a, bdur


def append_bridge_pause_after_trailer(
    bridge: dict,
    out_v: Path,
    out_a: Path,
    bdur_core: float,
    scene_idx: int,
    work: Path,
    width: int,
    height: int,
    fps: int,
    background_cfg,
) -> tuple[Path, Path, float]:
    """在过渡段末尾追加 pause_after_sec 的黑场 + 静音（concat 到下一镜之前）。"""
    ps = bridge_pause_after_sec(bridge)
    if ps <= 1e-6:
        return out_v, out_a, bdur_core
    col = str((background_cfg or {}).get("color", "#101010")).strip() or "#101010"
    pad_v = work / f"bridge_after_{scene_idx:03d}_pause_v.mp4"
    pad_a = work / f"bridge_after_{scene_idx:03d}_pause_a.m4a"
    out_v2 = work / f"bridge_after_{scene_idx:03d}_v_padded.mp4"
    out_a2 = work / f"bridge_after_{scene_idx:03d}_a_padded.m4a"
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={col}:s={width}x{height}:r={fps}:d={ps:.4f}",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "12M",
            "-pix_fmt",
            "yuv420p",
            str(pad_v),
        ]
    )
    make_silence_m4a(ps, 44100, pad_a)
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(out_v),
            "-i",
            str(pad_v),
            "-filter_complex",
            "[0:v]setsar=1[v0];[1:v]format=yuv420p,setsar=1[v1];[v0][v1]concat=n=2:v=1:a=0[outv]",
            "-map",
            "[outv]",
            "-an",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "12M",
            "-pix_fmt",
            "yuv420p",
            str(out_v2),
        ]
    )
    concat_m4a_parts_unified_rate([out_a, pad_a], out_a2)
    return out_v2, out_a2, bdur_core + ps


def _bridge_mix_gain_db(bridge: dict) -> tuple[float, float]:
    """叠播时素材 / 复刻两路增益（dB）。默认略压低素材、抬高口播，避免 amix normalize 把复刻压没。"""
    vd = bridge.get("mix_video_gain_db", bridge.get("bridge_video_gain_db"))
    td = bridge.get("mix_tts_gain_db", bridge.get("bridge_tts_gain_db"))
    try:
        vgdb = float(vd) if vd is not None else -3.0
    except (TypeError, ValueError):
        vgdb = -3.0
    try:
        tgdb = float(td) if td is not None else 9.0
    except (TypeError, ValueError):
        tgdb = 9.0
    return (vgdb, tgdb)


def _amix_bridge_video_and_tts_audio(
    va_m4a: Path,
    tts_m4a: Path,
    out_m4a: Path,
    *,
    video_gain_db: float = -3.0,
    tts_gain_db: float = 9.0,
) -> None:
    """素材音轨与复刻 TTS 叠播：先按 dB 调两路电平再 amix（normalize=0，避免再压扁口播）。"""
    vg = f"{video_gain_db:.2f}"
    tg = f"{tts_gain_db:.2f}"
    fc = (
        f"[0:a]aresample=44100,volume={vg}dB[a0];"
        f"[1:a]aresample=44100,volume={tg}dB[a1];"
        f"[a0][a1]amix=inputs=2:duration=longest:normalize=0[out]"
    )
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(va_m4a),
            "-i",
            str(tts_m4a),
            "-filter_complex",
            fc,
            "-map",
            "[out]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def _normalize_bridge_tts_to_m4a(tts_src: Path, target_sec: float, out_m4a: Path) -> None:
    """将 TTS（多为 MP3）转为 AAC m4a，时长对齐 target_sec：过长截断、过短末尾补静音。"""
    if target_sec <= 1e-6:
        raise RuntimeError("bridge TTS 目标时长须大于 0")
    td = ffprobe_duration(tts_src)
    if td <= 1e-6:
        make_silence_m4a(target_sec, 44100, out_m4a)
        return
    if td > target_sec + 1e-3:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(tts_src),
                "-t",
                f"{target_sec:.4f}",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )
        return
    pad = max(0.0, target_sec - td)
    if pad <= 1e-4:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(tts_src),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )
        return
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(tts_src),
            "-af",
            f"apad=pad_dur={pad:.4f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def seconds_to_srt_ts(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def seconds_to_ass_ts(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:d}:{m:02d}:{s:05.2f}"


def write_srt(entries: list[dict], path: Path) -> None:
    lines = []
    for i, e in enumerate(entries, 1):
        lines.append(str(i))
        lines.append(
            f"{seconds_to_srt_ts(e['start'])} --> {seconds_to_srt_ts(e['end'])}"
        )
        lines.append(e["text"].strip())
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def escape_ass_text(text: str) -> str:
    return (
        text.replace("\\", r"\\")
        .replace("{", r"\{")
        .replace("}", r"\}")
        .replace("\n", " ")
    )


def _overlay_font_color_to_ass_primary(color: str) -> str:
    """drawtext 风格颜色名 / #RRGGBB → ASS PrimaryColour（BGR &H AABBGGRR）。"""
    c = (color or "white").strip()
    if not c:
        return "&H00FFFFFF"
    low = c.lower()
    if low.startswith("#") and len(low) == 7:
        try:
            r = int(low[1:3], 16)
            g = int(low[3:5], 16)
            b = int(low[5:7], 16)
            return f"&H00{b:02X}{g:02X}{r:02X}"
        except ValueError:
            return "&H00FFFFFF"
    # 去掉 @alpha 后缀，ASS 另行用 \\alpha
    if "@" in low:
        low = low.split("@", 1)[0].strip()
    known = {
        "white": "&H00FFFFFF",
        "yellow": "&H0000FFFF",
        "black": "&H00000000",
        "red": "&H000000FF",
        "lime": "&H0000FF00",
    }
    return known.get(low, "&H00FFFFFF")


def _write_scene_title_typewriter_ass(
    path: Path,
    width: int,
    height: int,
    *,
    font_name: str,
    font_size: int,
    primary_bgr: str,
    outline: int,
    box_on: bool,
    segments: list[tuple[float, float, str]],
) -> None:
    """
    分镜标题打字机：每段一条 Dialogue、时间互不重叠，由 libass 单帧只渲染一条，避免多层 drawtext 居中重算叠影。
    """
    ol = max(1, min(24, int(outline)))
    ol_style = min(20, ol + 10) if box_on else ol
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: TitleTW,{font_name},{font_size},{primary_bgr},&H00FFFFFF,&H00101010,&H80000000,"
        f"0,0,0,0,100,100,0,0,1,{ol_style},0,5,60,60,0,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for start, end, raw_txt in segments:
        et = escape_ass_text(raw_txt)
        tag = r"{\an5\bord3\be0.5\3c&H101010&}" if box_on else r"{\an5}"
        lines.append(
            "Dialogue: 0,"
            f"{seconds_to_ass_ts(start)},{seconds_to_ass_ts(end)},"
            f"TitleTW,,0,0,0,,{tag}{et}"
        )
    path.write_text("\n".join(lines), encoding="utf-8")


_SUBTITLE_BREAKS = "。！？；，、：,:!?;"
_SUBTITLE_PUNCTUATION = (
    "，。！？；：、,:!?;"
    "()（）[]【】{}<>《》〈〉"
    "“”\"'‘’「」『』"
    "—–-…·"
)


def normalize_subtitle_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def clean_subtitle_display_text(text: str, strip_punctuation: bool = True) -> str:
    if not strip_punctuation:
        return normalize_subtitle_text(text)
    stripped = text.strip()
    if not stripped:
        return ""
    # 标点转为空格后若整体 strip，会吃掉「句末标点→空格」，下一条子句拼接会粘连（如 你好世界）。
    # 故在原文以标点结尾时保留一个尾部空格，供 append_subtitle_display_text 衔接。
    had_trailing_punct = stripped[-1] in _SUBTITLE_PUNCTUATION
    cleaned = []
    for ch in text:
        if ch in _SUBTITLE_PUNCTUATION:
            cleaned.append(" ")
        else:
            cleaned.append(ch)
    raw = "".join(cleaned)
    s = re.sub(r"\s+", " ", raw.lstrip())
    if had_trailing_punct:
        core = s.rstrip()
        if not core:
            return ""
        return core + " "
    return s.strip()


def subtitle_display_units(text: str) -> float:
    units = 0.0
    for ch in text:
        if ch.isspace():
            continue
        if ch.isascii() and (ch.isalpha() or ch.isdigit()):
            units += 0.65
        else:
            units += 1.0
    return units


def subtitle_timing_units(text: str) -> float:
    return float(sum(1 for ch in text if not ch.isspace()))


def _is_subtitle_ascii_word_char(ch: str) -> bool:
    return bool(ch) and ch.isascii() and (ch.isalpha() or ch.isdigit())


def _subtitle_should_keep_separator(prev_ch: str, next_ch: str) -> bool:
    return _is_subtitle_ascii_word_char(prev_ch) or _is_subtitle_ascii_word_char(next_ch)


def subtitle_speech_timing_units(text: str) -> float:
    """粗估中文口播时长权重：字词 + 标点停顿，避免长句字幕只按字数硬均分。"""
    total = 0.0
    ascii_buf = ""

    def flush_ascii() -> None:
        nonlocal total, ascii_buf
        if not ascii_buf:
            return
        token = ascii_buf
        ascii_buf = ""
        if any(ch.isalpha() for ch in token):
            if token.isupper() and len(token) <= 6:
                total += max(1.0, len(token) * 0.9)
            else:
                total += max(1.2, 0.58 * len(token) + 0.45)
        else:
            total += max(1.0, len(token) * 0.55)

    for ch in text:
        if ch.isspace():
            flush_ascii()
            continue
        if ch.isascii() and (ch.isalpha() or ch.isdigit()):
            ascii_buf += ch
            continue
        flush_ascii()
        if ch in "。！？!?；;":
            total += 1.85
        elif ch in "，、,:":
            total += 0.75
        elif ch in _SUBTITLE_PUNCTUATION:
            total += 0.25
        else:
            total += 1.0
    flush_ascii()
    return max(1.0, total)


def append_subtitle_display_text(current: str, addition: str) -> str:
    if not current:
        return addition
    if not addition:
        return current
    return f"{current}{addition}"


def split_long_subtitle_clause(
    text: str,
    max_chars: int,
    strip_punctuation: bool = True,
) -> list[dict]:
    chunks: list[dict] = []
    spoken = ""
    display = ""
    units = 0.0
    target_units = float(max_chars)
    pending_separator = False

    for ch in text:
        spoken += ch
        if ch.isspace() or (strip_punctuation and ch in _SUBTITLE_PUNCTUATION):
            if display:
                pending_separator = True
            continue
        sep = ""
        if pending_separator and display and _subtitle_should_keep_separator(display[-1], ch):
            sep = " "
        next_display = append_subtitle_display_text(display, sep + ch)
        next_units = subtitle_display_units(next_display)
        if display and next_units > target_units:
            chunks.append(
                {"spoken": spoken[:-1], "display": display.rstrip(), "hard_end": False}
            )
            spoken = ch
            display = ch
            units = subtitle_display_units(display)
            pending_separator = False
            continue
        display = next_display
        units = next_units
        pending_separator = False

    cleaned_display = clean_subtitle_display_text(spoken, strip_punctuation=strip_punctuation)
    if cleaned_display:
        if chunks and not display:
            chunks[-1]["spoken"] += spoken
        else:
            chunks.append(
                {"spoken": spoken, "display": cleaned_display.rstrip(), "hard_end": False}
            )
    return chunks


def merge_subtitle_chunks_by_min_display(
    chunks: list[dict],
    min_units: float,
    max_units: float,
    strip_punctuation: bool = True,
) -> list[dict]:
    """合并显示宽度过小的字幕条，但不能突破单行最大宽度。"""
    if min_units <= 0 or len(chunks) <= 1:
        return chunks

    merged = [
        {
            "spoken": c["spoken"],
            "display": c["display"],
            "hard_end": bool(c.get("hard_end", False)),
        }
        for c in chunks
    ]
    idx = 0
    while idx < len(merged):
        current = merged[idx]
        current_units = subtitle_display_units(current["display"])
        if current_units <= 0 or current_units >= min_units:
            idx += 1
            continue

        merged_to_neighbor = False
        if idx > 0:
            prev = merged[idx - 1]
            if not prev.get("hard_end"):
                prev_display = clean_subtitle_display_text(
                    prev["spoken"] + current["spoken"],
                    strip_punctuation=strip_punctuation,
                )
                allow_prev_units = max_units
                if current_units <= 2.0:
                    allow_prev_units += 2.0
                if subtitle_display_units(prev_display) <= allow_prev_units:
                    prev["spoken"] += current["spoken"]
                    prev["display"] = prev_display.rstrip()
                    prev["hard_end"] = bool(current.get("hard_end", False))
                    merged.pop(idx)
                    merged_to_neighbor = True
                    idx = max(0, idx - 1)
        if merged_to_neighbor:
            continue

        if idx + 1 < len(merged):
            nxt = merged[idx + 1]
            if not current.get("hard_end"):
                next_spoken = current["spoken"] + nxt["spoken"]
                next_display = clean_subtitle_display_text(
                    next_spoken,
                    strip_punctuation=strip_punctuation,
                )
                allow_next_units = max_units
                if current_units <= 2.0:
                    allow_next_units += 2.0
                if subtitle_display_units(next_display) <= allow_next_units:
                    nxt["spoken"] = next_spoken
                    nxt["display"] = next_display.rstrip()
                    merged.pop(idx)
                    merged_to_neighbor = True
        if not merged_to_neighbor:
            idx += 1

    return merged


def split_text_for_subtitles(
    text: str,
    max_chars: int = 26,
    min_display_units: float = 0.0,
    strip_punctuation: bool = True,
) -> list[dict]:
    normalized = re.sub(r"\s+", " ", text.strip())
    if not normalized:
        return []

    clauses = [
        m.group(0).strip()
        for m in re.finditer(rf"[^{re.escape(_SUBTITLE_BREAKS)}]+[{re.escape(_SUBTITLE_BREAKS)}]*", normalized)
        if m.group(0).strip()
    ]
    if not clauses:
        clauses = [normalized]

    chunks: list[dict] = []
    current_spoken = ""
    current_display = ""
    target_units = float(max_chars)
    hard_boundary_delims = "。！？!?；;"

    for clause in clauses:
        clause_display = clean_subtitle_display_text(clause, strip_punctuation=strip_punctuation)
        if not clause_display:
            if chunks:
                chunks[-1]["spoken"] += clause
            continue

        clause_units = subtitle_display_units(clause_display)
        hard_boundary = bool(clause and clause[-1] in hard_boundary_delims)
        if clause_units > target_units:
            if current_display:
                chunks.append(
                    {
                        "spoken": current_spoken,
                        "display": current_display.rstrip(),
                        "hard_end": False,
                    }
                )
                current_spoken = ""
                current_display = ""
            clause_chunks = split_long_subtitle_clause(
                clause,
                max_chars,
                strip_punctuation=strip_punctuation,
            )
            if clause_chunks:
                clause_chunks[-1]["hard_end"] = hard_boundary
            chunks.extend(clause_chunks)
            continue

        combined_display = append_subtitle_display_text(current_display, clause_display)
        combined_units = subtitle_display_units(combined_display)
        if current_display and combined_units > target_units:
            chunks.append(
                {
                    "spoken": current_spoken,
                    "display": current_display.rstrip(),
                    "hard_end": False,
                }
            )
            current_spoken = clause
            current_display = clause_display
        else:
            current_spoken += clause
            current_display = combined_display

        if hard_boundary and current_display:
            chunks.append(
                {
                    "spoken": current_spoken,
                    "display": current_display.rstrip(),
                    "hard_end": True,
                }
            )
            current_spoken = ""
            current_display = ""

    if current_display:
        chunks.append(
            {
                "spoken": current_spoken,
                "display": current_display.rstrip(),
                "hard_end": False,
            }
        )
    return merge_subtitle_chunks_by_min_display(
        chunks,
        min_display_units,
        target_units,
        strip_punctuation=strip_punctuation,
    )


def derive_subtitle_max_chars(width: int, font_size: int, side_margin: int) -> int:
    usable_width = max(320, width - side_margin * 2)
    approx_char_width = max(16.0, font_size * 0.78)
    raw = int(usable_width / approx_char_width)
    return max(12, min(40, raw))


def _finalize_subtitle_timeline(entries: list[dict]) -> list[dict]:
    """消除相邻字幕条目的时间重叠。

    libass 在 ``{\\an2}`` 底中居中对齐时若两条 Dialogue 同时有效，会把两行叠在一起，
    新行首字与同行后续字的垂直位置不一致（分镜切换处最常见，约十余毫秒）。
    """
    out: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        st = float(entry.get("start", 0.0))
        en = float(entry.get("end", st))
        if en <= st + 1e-6:
            continue
        e = dict(entry)
        e["start"] = st
        e["end"] = en
        if out and st < float(out[-1]["end"]) - 1e-6:
            out[-1]["end"] = st
        out.append(e)
    return out


def build_subtitle_entries(
    scene_entries: list[dict],
    max_chars: int = 26,
    min_display_units: float = 0.0,
    strip_punctuation: bool = True,
) -> list[dict]:
    out: list[dict] = []
    for scene in scene_entries:
        sub_hw_meta = {
            "_hw_scene_idx": scene.get("_hw_scene_idx"),
            "_scene_global_start": float(
                scene.get("_scene_global_start", scene["start"])
            ),
            "_hotword_resolve_duration_sec": float(
                scene.get("_hotword_resolve_duration_sec") or 0.0
            ),
        }
        local = scene.get("_subtitle_local_entries")
        if isinstance(local, list) and len(local) > 0:
            scene_start = float(scene["start"])
            speech_end = float(scene.get("speech_end", scene["end"]))
            scene_timeline_end = float(scene.get("end", speech_end))
            ass_style = str(scene.get("ass_style", "main")).strip() or "main"
            for entry in local:
                st = scene_start + float(entry["start"])
                en = scene_start + float(entry["end"])
                en = min(en, speech_end, scene_timeline_end)
                if en <= st + 1e-6:
                    continue
                out.append(
                    {
                        "start": st,
                        "end": en,
                        "text": str(entry.get("text", "")),
                        "ass_style": ass_style,
                        **sub_hw_meta,
                    }
                )
            continue
        chunks = split_text_for_subtitles(
            scene["text"],
            max_chars=max_chars,
            min_display_units=min_display_units,
            strip_punctuation=strip_punctuation,
        )
        if not chunks:
            continue
        total_units = sum(max(1.0, subtitle_timing_units(chunk["spoken"])) for chunk in chunks)
        cursor = scene["start"]
        speech_end = float(scene.get("speech_end", scene["end"]))
        scene_timeline_end = float(scene.get("end", speech_end))
        scene_duration = speech_end - scene["start"]
        if scene_duration <= 0:
            continue
        ass_style = str(scene.get("ass_style", "main")).strip() or "main"
        for idx, chunk in enumerate(chunks):
            units = max(1.0, subtitle_timing_units(chunk["spoken"]))
            if idx == len(chunks) - 1:
                end = min(speech_end, scene_timeline_end)
            else:
                end = cursor + scene_duration * (units / total_units)
            end = min(end, scene_timeline_end)
            if end <= cursor + 1e-6:
                continue
            out.append(
                {
                    "start": cursor,
                    "end": end,
                    "text": chunk["display"],
                    "ass_style": ass_style,
                    **sub_hw_meta,
                }
            )
            cursor = end
    return _finalize_subtitle_timeline(out)


def build_scene_subtitle_entries_local(
    text: str,
    speech_duration: float,
    max_chars: int = 26,
    min_display_units: float = 0.0,
    strip_punctuation: bool = True,
) -> list[dict]:
    chunks = split_text_for_subtitles(
        text,
        max_chars=max_chars,
        min_display_units=min_display_units,
        strip_punctuation=strip_punctuation,
    )
    if not chunks or speech_duration <= 0:
        return []
    total_units = sum(max(1.0, subtitle_timing_units(chunk["spoken"])) for chunk in chunks)
    cursor = 0.0
    out: list[dict] = []
    for idx, chunk in enumerate(chunks):
        units = max(1.0, subtitle_timing_units(chunk["spoken"]))
        if idx == len(chunks) - 1:
            end = speech_duration
        else:
            end = cursor + speech_duration * (units / total_units)
        out.append({"start": cursor, "end": end, "text": chunk["display"]})
        cursor = end
    return out


def _subtitle_seg_float(d: dict, *keys: str) -> float | None:
    for k in keys:
        if k not in d or d[k] is None:
            continue
        s = str(d[k]).strip()
        if not s:
            continue
        try:
            return float(s)
        except ValueError:
            raise SystemExit(f"subtitle_segments 中 {k}={d[k]!r} 不是有效数字") from None
    return None


def build_scene_subtitle_entries_explicit(
    segments: list,
    speech_duration: float,
    strip_punctuation: bool = True,
) -> list[dict]:
    """按显式时间轴生成本镜字幕（秒，相对口播起点，不含镜尾 gap）。"""
    if speech_duration <= 0:
        return []
    if not isinstance(segments, list) or not segments:
        raise SystemExit("subtitle_segments 须为非空数组")
    rows: list[tuple[float | None, float | None, str]] = []
    for i, raw in enumerate(segments):
        if not isinstance(raw, dict):
            raise SystemExit(f"subtitle_segments[{i}] 须为对象")
        t_raw = str(raw.get("text", "")).strip()
        if not t_raw:
            raise SystemExit(f"subtitle_segments[{i}].text 不能为空")
        display = clean_subtitle_display_text(
            t_raw, strip_punctuation=strip_punctuation
        ).rstrip()
        if not display:
            raise SystemExit(f"subtitle_segments[{i}] 清理后文案为空")
        s = _subtitle_seg_float(raw, "start_sec", "start")
        e = _subtitle_seg_float(raw, "end_sec", "end")
        rows.append((s, e, display))

    # 补全缺省起止：首行默认从 0；末行默认到 speech_duration；中间用下一行 start 或上一行 end
    n = len(rows)
    starts: list[float] = []
    ends: list[float] = []
    for i, (s, e, _) in enumerate(rows):
        if s is None:
            if i == 0:
                s = 0.0
            else:
                s = ends[i - 1] if ends else 0.0
        s = max(0.0, min(float(s), speech_duration))
        starts.append(s)
        if e is None:
            if i == n - 1:
                e = speech_duration
            else:
                ns = rows[i + 1][0]
                if ns is not None:
                    e = float(ns)
                else:
                    raise SystemExit(
                        "subtitle_segments 除最后一行外须写 end_sec，或下一行写 start_sec"
                    )
        e = max(0.0, min(float(e), speech_duration))
        if e < s:
            raise SystemExit(
                f"subtitle_segments 第 {i} 行 end_sec 不能小于 start_sec（{s:.3f}～{e:.3f}）"
            )
        ends.append(e)

    for i in range(n - 1):
        if starts[i + 1] < ends[i] - 1e-6:
            raise SystemExit(
                f"subtitle_segments 第 {i} 与 {i + 1} 行时间重叠或顺序错乱"
            )

    out: list[dict] = []
    for i in range(n):
        out.append({"start": starts[i], "end": ends[i], "text": rows[i][2]})
    return out


def build_scene_subtitle_entries_equal(
    text: str,
    speech_duration: float,
    max_chars: int = 26,
    min_display_units: float = 0.0,
    strip_punctuation: bool = True,
) -> list[dict]:
    """与 split 规则相同，但每行占用相同时长（适合预录与 TTS  pacing 与字数不成比例时）。"""
    chunks = split_text_for_subtitles(
        text,
        max_chars=max_chars,
        min_display_units=min_display_units,
        strip_punctuation=strip_punctuation,
    )
    if not chunks or speech_duration <= 0:
        return []
    n = len(chunks)
    out: list[dict] = []
    for idx, chunk in enumerate(chunks):
        start = idx * speech_duration / n
        end = speech_duration if idx == n - 1 else (idx + 1) * speech_duration / n
        out.append({"start": start, "end": end, "text": chunk["display"]})
    return out


def build_scene_subtitle_entries_local_weighted(
    text: str,
    speech_duration: float,
    max_chars: int = 26,
    min_display_units: float = 0.0,
    strip_punctuation: bool = True,
    *,
    weight: str = "chars",
) -> list[dict]:
    """比例分配：`chars` 同原逻辑；`display` 按显示宽度；`speech` 近似口播节奏。"""
    chunks = split_text_for_subtitles(
        text,
        max_chars=max_chars,
        min_display_units=min_display_units,
        strip_punctuation=strip_punctuation,
    )
    if not chunks or speech_duration <= 0:
        return []

    def chunk_weight(spoken: str) -> float:
        if weight in ("speech", "speech_weighted", "spoken", "spoken_units"):
            return subtitle_speech_timing_units(spoken)
        if weight in ("display", "display_units"):
            disp = clean_subtitle_display_text(
                spoken, strip_punctuation=strip_punctuation
            )
            return max(1.0, subtitle_display_units(disp))
        return max(1.0, subtitle_timing_units(spoken))

    total_units = sum(chunk_weight(c["spoken"]) for c in chunks)
    cursor = 0.0
    out: list[dict] = []
    for idx, chunk in enumerate(chunks):
        units = chunk_weight(chunk["spoken"])
        if idx == len(chunks) - 1:
            end = speech_duration
        else:
            end = cursor + speech_duration * (units / total_units)
        out.append({"start": cursor, "end": end, "text": chunk["display"]})
        cursor = end
    return out


def resolve_scene_subtitle_local_entries(
    sc: dict,
    subtitle_for_scene: str,
    speech_dur: float,
    max_chars: int,
    min_display_units: float,
    strip_punctuation: bool,
    subtitle_cfg: dict | None = None,
) -> list[dict]:
    """本镜字幕时间轴：显式 subtitle_segments 优先，否则按 timing_mode。"""
    explicit = sc.get("subtitle_segments")
    if isinstance(explicit, list) and len(explicit) > 0:
        return build_scene_subtitle_entries_explicit(
            explicit, speech_dur, strip_punctuation=strip_punctuation
        )

    root_mode = ""
    if isinstance(subtitle_cfg, dict):
        root_mode = str(subtitle_cfg.get("timing_mode", "")).strip().lower()
    sc_mode = str(
        sc.get("subtitle_timing_mode") or sc.get("subtitle_timebase") or ""
    ).strip().lower()
    mode = sc_mode or root_mode or "proportional"

    if mode in ("equal", "equal_per_line", "uniform"):
        return build_scene_subtitle_entries_equal(
            subtitle_for_scene,
            speech_dur,
            max_chars=max_chars,
            min_display_units=min_display_units,
            strip_punctuation=strip_punctuation,
        )
    if mode in ("proportional_display", "display", "display_units"):
        return build_scene_subtitle_entries_local_weighted(
            subtitle_for_scene,
            speech_dur,
            max_chars=max_chars,
            min_display_units=min_display_units,
            strip_punctuation=strip_punctuation,
            weight="display",
        )
    if mode in ("speech_weighted", "speech", "spoken_weighted", "spoken"):
        return build_scene_subtitle_entries_local_weighted(
            subtitle_for_scene,
            speech_dur,
            max_chars=max_chars,
            min_display_units=min_display_units,
            strip_punctuation=strip_punctuation,
            weight="speech",
        )
    # proportional / default / chars
    return build_scene_subtitle_entries_local(
        subtitle_for_scene,
        speech_dur,
        max_chars=max_chars,
        min_display_units=min_display_units,
        strip_punctuation=strip_punctuation,
    )


def normalize_hotword_match_text(text: str) -> str:
    text = clean_subtitle_display_text(text or "", strip_punctuation=True)
    text = re.sub(r"\s+", "", text).strip().lower()
    return text


def merge_root_hotwords_defaults_into_scenes(cfg: dict, scenes: list[dict]) -> None:
    """根级 `hotwords_defaults` / `hotword_defaults` 并入各镜；分镜同名字段覆盖（与 default_assets 语义类似）。"""
    root_hw = cfg.get("hotwords_defaults")
    if not isinstance(root_hw, dict):
        root_hw = cfg.get("hotword_defaults")
    if not isinstance(root_hw, dict) or not root_hw:
        return
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        cur = sc.get("hotwords_defaults")
        if not isinstance(cur, dict):
            cur = sc.get("hotword_defaults")
        if isinstance(cur, dict) and cur:
            sc["hotwords_defaults"] = {**root_hw, **cur}
        else:
            sc["hotwords_defaults"] = dict(root_hw)


def _hooks_defaults_spread_into_scene_hooks(root: dict[str, Any]) -> dict[str, Any]:
    """``hooks_defaults`` 里与 ``sc['hooks']`` 合并时用的副本。

    ``narration_pip`` 为**整块对象**（与 ``hook_1`` 等 id 并列时不是「单个钩」配置），必须保留在根级
    ``cfg['hooks_defaults']``，由 ``_hooks_defaults_narration_pip`` 读取；若用 ``{**root, **cur}`` 原样展平，
    会把 ``narration_pip`` 塞进 ``hooks`` 顶层，易与分镜钩 id 混淆，且与 ``narration_pip: true`` 的
    浅合并语义不一致。
    """
    return {k: v for k, v in root.items() if k != "narration_pip"}


def merge_root_hooks_defaults_into_scenes(cfg: dict, scenes: list[dict]) -> None:
    """根级 `hooks_defaults` 并入各镜 `hooks`；分镜覆盖根级。"""
    root = cfg.get("hooks_defaults")
    if not isinstance(root, dict) or not root:
        return
    spread = _hooks_defaults_spread_into_scene_hooks(root)
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        cur = sc.get("hooks")
        if isinstance(cur, dict) and cur:
            sc["hooks"] = {**spread, **cur}
        else:
            sc["hooks"] = dict(spread)


def _resolve_hook_overlay_window_sec(cfg: dict, root: Path) -> float:
    """B 方案：叠层时长（**成片时间轴秒**）。

    视频：显式 ``duration_sec`` 为时间轴窗口；未写时取 ``ffprobe`` 源时长 ÷ ``media_playback_speed``，
    使倍速播完后叠层结束，而非按原长循环。静图等同 ``duration_sec`` 或默认约 1.5s。
    """
    ds = cfg.get("duration_sec")
    vkey = _hook_cfg_video_rel(cfg)
    vid_p = (root / vkey).resolve() if vkey else None
    if vid_p is not None and vid_p.is_file() and not is_image_file(vid_p):
        spd = _resolve_hook_media_playback_speed(cfg)
        if ds is not None:
            try:
                return max(0.12, float(ds))
            except (TypeError, ValueError):
                pass
        vd = ffprobe_duration(vid_p)
        src_dur = max(0.12, float(vd)) if vd and vd > 0.12 else 1.5
        return max(0.12, src_dur / spd)
    if ds is not None:
        try:
            return max(0.12, float(ds))
        except (TypeError, ValueError):
            pass
    return 1.5


def _resolve_hook_overlay_window_sec_with_segments(
    cfg_h: dict[str, Any], root: Path, scene: dict[str, Any]
) -> float:
    """同 ``_resolve_hook_overlay_window_sec``；无显式 ``duration_sec`` 时，多段 ``overlay_segments`` 纯文案钩按需拉长窗。"""
    base = _resolve_hook_overlay_window_sec(cfg_h, root)
    if cfg_h.get("duration_sec") is not None:
        return base
    if hook_cfg_uses_lr_layout(cfg_h):
        ch = _scene_canvas_height_from_cfg(scene)
        inner = str(cfg_h.get("text", "")).strip()
        if not inner:
            inner = str(cfg_h.get("_hook_lr_content", "")).strip()
        left, right = parse_lr_hook_sides(inner)
        n = len(left) + len(right)
        chars = sum(len(s) for s in left + right)
        return max(base, min(18.0, 2.2 + chars * 0.045 + float(n) * 0.38))
    segs = normalized_overlay_segments(cfg_h)
    if not hook_cfg_eligible_for_overlay_segment_stack(cfg_h, root, segs):
        return base
    ch = _scene_canvas_height_from_cfg(scene)
    pk = normalize_overlay_stack_preset_key(cfg_h.get("overlay_stack_preset"))
    return max(base, overlay_segments_smart_window_sec(segs, pk, canvas_h=ch))


def _hook_is_mixin_timeline_flag(cfg_h: dict) -> bool:
    """配置里 ``is_mixin_timeline`` 是否为真（兼容 JSON true / 1 / \"yes\"）。"""
    v = cfg_h.get("is_mixin_timeline")
    if v is True:
        return True
    if v is False or v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def _hook_truthy_config(v: Any) -> bool:
    if v is True:
        return True
    if v is False or v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def _hook_cfg_scalar_entries(hooks_dict: Any) -> dict[str, Any]:
    """`scenes[].hooks` / `hooks_defaults` 中与 hook id 并列的顶层标量（如 font_size、box）。"""
    if not isinstance(hooks_dict, dict):
        return {}
    return {k: v for k, v in hooks_dict.items() if not isinstance(v, dict)}


def _norm_cfg_rel_str(v: Any) -> str:
    """配置里相对根路径的字符串；``None`` / ``False`` / 空 / ``none`` 视为未设置（避免出现 ``str(None)``）。"""
    if v is None or v is False:
        return ""
    s = str(v).strip()
    if not s or s.lower() in ("none", "false"):
        return ""
    return s


def _hook_cfg_video_rel(cfg_h: dict[str, Any]) -> str:
    """钩子合并配置中的视频/主路径键；键存在且为 ``null`` 时不回落到另一键（显式关闭叠层素材）。"""
    if not isinstance(cfg_h, dict):
        return ""
    if "video" in cfg_h:
        return _norm_cfg_rel_str(cfg_h.get("video"))
    if "path" in cfg_h:
        return _norm_cfg_rel_str(cfg_h.get("path"))
    return ""


def _hook_cfg_image_rel(cfg_h: dict[str, Any]) -> str:
    if not isinstance(cfg_h, dict):
        return ""
    if "image" in cfg_h:
        return _norm_cfg_rel_str(cfg_h.get("image"))
    if "img" in cfg_h:
        return _norm_cfg_rel_str(cfg_h.get("img"))
    return ""


def _bridge_after_video_rel(bridge: dict[str, Any]) -> str:
    """``bridge_after`` 的视频路径；``video: null`` 时不读 ``path``。"""
    if not isinstance(bridge, dict):
        return ""
    if "video" in bridge:
        return _norm_cfg_rel_str(bridge.get("video"))
    if "path" in bridge:
        return _norm_cfg_rel_str(bridge.get("path"))
    return ""


def _merged_hook_cfg_for_id(
    root_hooks: Any,
    scene_hooks: Any,
    hid: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """根级默认（顶层标量 + hooks_defaults[id]）与分镜 hooks（顶层标量 + hooks[id]）合并，后者覆盖前者。"""
    if not isinstance(root_hooks, dict):
        root_hooks = {}
    if not isinstance(scene_hooks, dict):
        scene_hooks = {}
    hid = str(hid).strip()
    root_global = _hook_cfg_scalar_entries(root_hooks)
    root_h = root_hooks.get(hid)
    root_per = dict(root_h) if isinstance(root_h, dict) else {}
    scene_global = _hook_cfg_scalar_entries(scene_hooks)
    sh = scene_hooks.get(hid)
    scene_per = dict(sh) if isinstance(sh, dict) else {}
    out: dict[str, Any] = {
        **root_global,
        **root_per,
        **scene_global,
        **scene_per,
    }
    if isinstance(extra, dict) and extra:
        out = {**out, **extra}
    return out


def _hook_drawtext_use_box(cfg_h: dict) -> bool:
    """纯文本钩子叠层是否绘制 drawtext 的 box 底色；缺省 false；显式 ``box: true`` 开启。"""
    if not isinstance(cfg_h, dict) or "box" not in cfg_h:
        return False
    return _hook_truthy_config(cfg_h.get("box"))


def _hook_drawtext_font_piece(
    cfg_h: dict[str, Any], default_font: Path | None
) -> str:
    """``drawtext`` 的 ``fontfile`` 片段（前导冒号）；``font`` 等为系统字库名，``fontfile`` 可为绝对路径。"""
    chosen: Path | None = None
    raw_name: str | None = None
    for key in ("font", "font_family", "font_name"):
        v = cfg_h.get(key)
        if v is not None and str(v).strip():
            raw_name = str(v).strip()
            break
    if raw_name:
        chosen = resolve_font_file_by_query(raw_name)
        if chosen is None:
            print(
                f"警告: 钩子 drawtext 无法从系统字库解析字体名 {raw_name!r}，回退默认",
                file=sys.stderr,
            )
    if chosen is None:
        for alt in ("fontfile", "font_path"):
            lp = cfg_h.get(alt)
            if lp is None or not str(lp).strip():
                continue
            cand = Path(str(lp).strip()).expanduser()
            if cand.is_file():
                chosen = cand.resolve()
                break
    if chosen is None and default_font is not None and default_font.is_file():
        chosen = default_font
    if chosen is None:
        return ""
    return f":fontfile='{ffmpeg_escape_path(chosen)}'"


def _hook_media_fill_canvas(cfg_h: dict) -> bool:
    """钩子图/视频是否 cover 铺满主画布。

    显式 ``media_fill_canvas: true`` 时启用；为 false 时关闭。未写该键但有图/视频且未指定
    ``media_size`` 小框时，默认全幅（与画中热词 media 默认铺满一致）。
    """
    if not isinstance(cfg_h, dict):
        return False
    if "media_fill_canvas" in cfg_h:
        return _hook_truthy_config(cfg_h.get("media_fill_canvas"))
    if _hook_media_size_specifies_overlay_box(cfg_h):
        return False
    return bool(
        _hook_cfg_video_rel(cfg_h) or _hook_cfg_image_rel(cfg_h)
    )


def _hook_media_size_specifies_overlay_box(cfg_h: dict) -> bool:
    """合并配置里是否带有有效 ``media_size``（scale 或宽高），表示要小框叠层而非整幅铺满。"""
    if not isinstance(cfg_h, dict):
        return False
    ms = cfg_h.get("media_size")
    if not isinstance(ms, dict):
        return False
    for key in ("width", "height"):
        v = ms.get(key)
        if v is None:
            continue
        try:
            if float(v) > 0:
                return True
        except (TypeError, ValueError):
            pass
    sc = ms.get("scale")
    if sc is not None:
        try:
            if float(sc) > 0:
                return True
        except (TypeError, ValueError):
            pass
    return False


def _hook_should_mute_bgm(cfg_h: dict) -> bool:
    """叠层 ``[start,end]`` 内是否压低全局 BGM：显式 ``is_mute_bgm`` 优先；未写时 ``is_mixin_timeline`` 为真则默认压低。"""
    if "is_mute_bgm" in cfg_h:
        return _hook_truthy_config(cfg_h.get("is_mute_bgm"))
    return _hook_is_mixin_timeline_flag(cfg_h)


def _validate_hook_mixin_timeline_prereq(hook_id: str, cfg_h: dict, root: Path) -> None:
    """已设 is_mixin_timeline 时必须有可读的**视频**文件，否则直接失败（避免静默退回普通叠层）。"""
    if not _hook_is_mixin_timeline_flag(cfg_h):
        return
    vkey = _hook_cfg_video_rel(cfg_h)
    root = Path(root).resolve()
    if not vkey:
        raise SystemExit(
            f"钩子 {hook_id}: 已设 is_mixin_timeline，须配置 video（或 path）指向视频素材"
        )
    vp = (root / vkey).resolve()
    if not vp.is_file():
        raise SystemExit(
            f"钩子 {hook_id}: is_mixin_timeline 找不到视频文件（相对项目根）：{vkey}\n"
            f"  解析路径：{vp}"
        )
    if is_image_file(vp):
        raise SystemExit(
            f"钩子 {hook_id}: is_mixin_timeline 仅对视频生效，当前为图片类素材：{vp.name}"
        )


def _mixin_subtitle_segment_slice(
    subtitle_for_scene: str, stripped: str, i0: int, i1: int
) -> str:
    """将「去钩正文」下标区间映射到字幕稿同结构子串（长度不一致时按长度比例取整）。"""
    if i0 >= i1:
        return ""
    if not stripped:
        return ""
    ls = len(stripped)
    lm = len(subtitle_for_scene)
    j0 = int(round(i0 * lm / ls)) if ls else 0
    j1 = int(round(i1 * lm / ls)) if ls else lm
    j0 = max(0, min(lm, j0))
    j1 = max(j0, min(lm, j1))
    return subtitle_for_scene[j0:j1]


def build_hook_mixin_timeline_spec(scene: dict, root: Path, cfg: dict) -> list[dict[str, Any]] | None:
    """若存在 ``is_mixin_timeline`` + 视频钩子，生成分段口播与间隙列表；否则 None。

    仅在 TTS 路径使用：在钩位插入与素材等长的静音段，口播在间隙后再继续；叠层时间窗与音轨对齐。
    """
    metas = scene.get("_hook_metas") or []
    if not metas:
        return None
    root_hooks = cfg.get("hooks_defaults") if isinstance(cfg.get("hooks_defaults"), dict) else {}
    scene_hooks = scene.get("hooks")
    if not isinstance(scene_hooks, dict):
        scene_hooks = {}
    stripped = str(scene.get("_text_stripped_hooks") or "")
    spec: list[dict[str, Any]] = []
    cursor = 0
    for hm in metas:
        hid = str(hm.get("id", "")).strip()
        if not hid:
            continue
        cfg_h: dict[str, Any] = _merged_hook_cfg_for_id(root_hooks, scene_hooks, hid)
        _validate_hook_mixin_timeline_prereq(hid, cfg_h, root)
        prefix = int(hm.get("prefix_stripped_len", 0))
        prefix = max(cursor, min(len(stripped), prefix))
        chunk = stripped[cursor:prefix]
        cursor = prefix
        if chunk.strip():
            spec.append({"kind": "speech", "text": chunk})
        vkey = _hook_cfg_video_rel(cfg_h)
        vp = (root / vkey).resolve() if vkey else None
        if (
            _hook_is_mixin_timeline_flag(cfg_h)
            and vp is not None
            and vp.is_file()
            and not is_image_file(vp)
        ):
            gap_sec = _resolve_hook_overlay_window_sec(cfg_h, root)
            spec.append(
                {
                    "kind": "gap",
                    "hook_id": hid,
                    "inner": hm.get("inner", ""),
                    "gap_sec": float(gap_sec),
                    "cfg": cfg_h,
                }
            )
    if cursor < len(stripped):
        tail = stripped[cursor:]
        if tail.strip():
            spec.append({"kind": "speech", "text": tail})
    if not any(x.get("kind") == "gap" for x in spec):
        return None
    return spec


def resolve_minimax_voice_for_hook_mixin(
    cfg: dict,
) -> tuple[str | None, str, float, float, float, str | None, dict | None]:
    """is_mixin_timeline 分段口播：与 pipeline_06 整段 T2A 使用同一复刻音色与 ``voice_setting``。"""
    mc = cfg.get("minimax") if isinstance(cfg.get("minimax"), dict) else {}
    vid = str(
        mc.get("_pipeline_resolved_voice_id")
        or mc.get("voice_id")
        or os.environ.get("MINIMAX_TTS_VOICE_ID", "")
        or ""
    ).strip()
    model = str(mc.get("_pipeline_t2a_model") or mc.get("model") or "speech-2.8-hd").strip() or "speech-2.8-hd"
    sp, vo, pit, emo = minimax_voice_setting_from_cfg(mc)
    pron = minimax_pronunciation_dict_from_cfg(mc)
    return (vid if vid else None, model, sp, vo, pit, emo, pron)


def synthesize_hook_mixin_body_m4a(
    spec: list[dict[str, Any]],
    work: Path,
    scene_idx: int,
    root: Path,
    scene_tts: dict,
    subtitle_for_scene: str,
    stripped: str,
    *,
    minimax_voice_id: str | None = None,
    minimax_model: str = "speech-2.8-hd",
    minimax_speed: float = 1.0,
    minimax_vol: float = 1.0,
    minimax_pitch: float = 0.0,
    minimax_emotion: str | None = None,
    minimax_pronunciation_dict: dict[str, Any] | None = None,
    minimax_t2a_cache_on: bool = True,
    mixin_t2a_mp3_dir: Path | None = None,
) -> tuple[Path, list[dict[str, Any]], float, list[dict[str, Any]]]:
    """合成分段正文 m4a；返回叠层时间窗、纯口播时长、各段字幕用的 {i0,i1,dur,t0_body}。

    MiniMax 分段 T2A：在 ``minimax_t2a_cache_on`` 且提供 ``mixin_t2a_mp3_dir`` 时，按 ``t2a_identity`` 指纹复用
    ``<dir>/<sha256>.mp3``，与 ``pipeline_06`` 的 ``try_skip_t2a`` / ``save_t2a_sidecar`` 一致。
    """
    sr = int(scene_tts.get("sample_rate", 24000))
    parts: list[Path] = []
    timeline: list[dict[str, Any]] = []
    t_cursor = 0.0
    speech_only = 0.0
    ev_idx = 0
    mark = 0
    speech_spans: list[dict[str, Any]] = []
    for item in spec:
        if item.get("kind") == "speech":
            raw_t = str(item.get("text") or "")
            i0 = mark
            i1 = mark + len(raw_t)
            mark = i1
            spoken = transform_text_for_tts(raw_t, scene_tts)
            if not spoken.strip():
                raise SystemExit(
                    f"场景 {scene_idx}: is_mixin_timeline 某段口播经口语化后为空（请检查钩位文案）"
                )
            t_body_0 = t_cursor
            seg = ev_idx
            ev_idx += 1
            if minimax_voice_id:
                try:
                    from minimax.pipeline_05_minimax_voice import t2a_v2_to_mp3
                except ImportError as e:
                    raise SystemExit(
                        "is_mixin_timeline 需要 MiniMax 分段 T2A，但无法导入 minimax.pipeline_05_minimax_voice"
                    ) from e
                part = work / f"scene_{scene_idx:03d}_mixbody_{seg:02d}.m4a"
                identity = t2a_identity(
                    spoken,
                    minimax_voice_id,
                    minimax_model,
                    speed=minimax_speed,
                    vol=minimax_vol,
                    pitch=minimax_pitch,
                    emotion=minimax_emotion,
                    pronunciation_dict=minimax_pronunciation_dict,
                )
                use_disk_cache = (
                    minimax_t2a_cache_on
                    and mixin_t2a_mp3_dir is not None
                )
                tmp_mp3: Path | None = None
                if use_disk_cache:
                    mixin_t2a_mp3_dir.mkdir(parents=True, exist_ok=True)
                    key_hex = t2a_cache_key(identity)
                    dest_mp3 = mixin_t2a_mp3_dir / f"{key_hex}.mp3"
                    if try_skip_t2a(dest_mp3, identity):
                        src_mp3 = dest_mp3
                    else:
                        t2a_v2_to_mp3(
                            spoken,
                            minimax_voice_id,
                            dest_mp3,
                            model=minimax_model,
                            speed=minimax_speed,
                            vol=minimax_vol,
                            pitch=minimax_pitch,
                            emotion=minimax_emotion,
                            pronunciation_dict=minimax_pronunciation_dict,
                        )
                        save_t2a_sidecar(dest_mp3, identity)
                        src_mp3 = dest_mp3
                else:
                    tmp_mp3 = work / f"scene_{scene_idx:03d}_mixbody_{seg:02d}.mp3"
                    t2a_v2_to_mp3(
                        spoken,
                        minimax_voice_id,
                        tmp_mp3,
                        model=minimax_model,
                        speed=minimax_speed,
                        vol=minimax_vol,
                        pitch=minimax_pitch,
                        emotion=minimax_emotion,
                        pronunciation_dict=minimax_pronunciation_dict,
                    )
                    src_mp3 = tmp_mp3
                run(
                    [
                        ffmpeg_bin(),
                        "-y",
                        "-i",
                        str(src_mp3),
                        "-c:a",
                        "aac",
                        "-b:a",
                        "192k",
                        str(part),
                    ]
                )
                if tmp_mp3 is not None:
                    try:
                        tmp_mp3.unlink(missing_ok=True)
                    except OSError:
                        pass
            else:
                part = work / f"scene_{scene_idx:03d}_mixbody_{seg:02d}.m4a"
                synthesize_scene_narration_to_m4a(spoken, part, root, scene_tts)
            d = float(ffprobe_duration(part))
            speech_only += d
            parts.append(part)
            timeline.append({"kind": "speech", "path": part, "dur": d})
            speech_spans.append(
                {
                    "i0": i0,
                    "i1": i1,
                    "dur": d,
                    "t0_body": t_body_0,
                }
            )
            t_cursor += d
        elif item.get("kind") == "gap":
            gap_sec = float(item.get("gap_sec") or 0.0)
            if gap_sec <= 1e-4:
                continue
            sil = work / f"scene_{scene_idx:03d}_mixgap_{ev_idx:02d}.m4a"
            ev_idx += 1
            make_silence_m4a(gap_sec, sr, sil)
            parts.append(sil)
            hid = str(item.get("hook_id") or "").strip()
            cfg_h = item.get("cfg") if isinstance(item.get("cfg"), dict) else {}
            t0 = t_cursor
            t1 = t_cursor + gap_sec
            timeline.append(
                {
                    "kind": "gap",
                    "start": t0,
                    "end": t1,
                    "hook_id": hid,
                    "inner": item.get("inner", ""),
                    "cfg": cfg_h,
                }
            )
            t_cursor = t1
    if not parts:
        raise SystemExit(f"场景 {scene_idx}: is_mixin_timeline 分段口播为空")
    out = work / f"scene_{scene_idx:03d}_body.m4a"
    concat_m4a_parts_unified_rate(parts, out)
    windows: list[dict[str, Any]] = []
    for g in timeline:
        if g.get("kind") != "gap":
            continue
        cfg_h = g.get("cfg") if isinstance(g.get("cfg"), dict) else {}
        windows.append(
            {
                "id": g.get("hook_id"),
                "inner": g.get("inner", ""),
                "start": float(g["start"]),
                "end": float(g["end"]),
                "cfg": cfg_h,
            }
        )
    return out, windows, speech_only, speech_spans


def build_hook_mixin_subtitle_local_entries(
    sc: dict,
    subtitle_for_scene: str,
    stripped: str,
    speech_spans: list[dict[str, Any]],
    max_chars: int,
    min_display_units: float,
    strip_punctuation: bool,
    subtitle_cfg: dict | None,
) -> list[dict]:
    """分段字幕按口播片段时间生成，再平移到正文时间轴（视频间隙内无字幕）。"""
    entries_acc: list[dict] = []
    for sp in speech_spans:
        i0 = int(sp.get("i0", 0))
        i1 = int(sp.get("i1", 0))
        dur_seg = float(sp.get("dur", 0.0))
        t0b = float(sp.get("t0_body", 0.0))
        if dur_seg <= 1e-4:
            continue
        sub_seg = _mixin_subtitle_segment_slice(subtitle_for_scene, stripped, i0, i1)
        if not sub_seg.strip():
            continue
        piece = resolve_scene_subtitle_local_entries(
            sc,
            sub_seg,
            dur_seg,
            max_chars,
            min_display_units,
            strip_punctuation,
            subtitle_cfg,
        )
        for e in piece:
            e2 = dict(e)
            e2["start"] = float(e2.get("start", 0.0)) + t0b
            e2["end"] = float(e2.get("end", 0.0)) + t0b
            entries_acc.append(e2)
    return entries_acc


def _body_local_time_at_stripped_prefix(
    scene: dict, prefix: int, duration: float
) -> float:
    """正文时间轴上，去钩稿在 ``prefix`` 字符位置对应的叠层起点（秒，相对正文起点 0）。

    存在 ``_hook_mixin_speech_spans`` 时按各口播片段时间累加（含 is_mixin_timeline 插入的静音），
    避免与「整段正文时长 × 字数比例」混用导致叠层落在静音区内错位。
    """
    p = int(prefix)
    spans = scene.get("_hook_mixin_speech_spans")
    if isinstance(spans, list) and spans:
        for sp in spans:
            i0 = int(sp.get("i0", 0))
            i1 = int(sp.get("i1", 0))
            dur = float(sp.get("dur", 0.0))
            t0b = float(sp.get("t0_body", 0.0))
            if i1 <= i0 or dur <= 1e-9:
                continue
            if i0 <= p < i1:
                frac = (p - i0) / float(i1 - i0)
                return t0b + frac * dur
            if p == i1:
                return t0b + dur
        if spans:
            last_i1 = max(int(sp.get("i1", 0)) for sp in spans)
            last_t = max(
                float(sp.get("t0_body", 0.0)) + float(sp.get("dur", 0.0))
                for sp in spans
            )
            if p >= last_i1:
                return last_t
        return 0.0
    stripped = str(scene.get("_text_stripped_hooks", ""))
    L = max(1, len(stripped))
    _, speech_w = hotword_body_timeline_window(scene, duration)
    return float(speech_w) * min(1.0, max(0.0, float(p) / float(L)))


def _parse_hook_low_volume_lin(cfg_h: dict[str, Any]) -> float | None:
    """钩内视频原声相对电平（线性倍率）。未设置返回 None；支持 ``0.5``、``50``、``\"50%\"`` 表示保留原幅的 50%。

    ``>1`` 且 ``≤100`` 的裸数字视为百分数；``≤1`` 视为比例。超出 ``[0,1]`` 的倍率会被钳制。
    """
    raw = cfg_h.get("low_volume")
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip().replace("％", "%")
        if s.endswith("%"):
            try:
                p = float(s[:-1].strip())
                return max(0.0, min(1.0, p / 100.0))
            except (TypeError, ValueError):
                return None
        try:
            v = float(s)
        except (TypeError, ValueError):
            return None
    elif isinstance(raw, (int, float)):
        v = float(raw)
    else:
        return None
    if v < 0:
        return None
    if v <= 1.0:
        return max(0.0, min(1.0, v))
    return max(0.0, min(1.0, v / 100.0))


def _hook_audio_mix_item(
    vp: Path,
    start_sec: float,
    dur_sec: float,
    cfg_h: dict[str, Any],
    *,
    source_trim_start: float = 0.0,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "path": str(vp.resolve()),
        "start": float(start_sec),
        "duration": float(dur_sec),
    }
    if float(source_trim_start) > 1e-6:
        item["source_trim_start"] = float(source_trim_start)
    lv = _parse_hook_low_volume_lin(cfg_h)
    if lv is not None:
        item["volume_lin"] = float(lv)
    return item


def _hook_span_next_scene_flag(cfg_h: dict[str, Any]) -> bool:
    """钩配置 ``span_next_scene``：图/视频叠层未播完时延续到**紧邻下一镜**正文段（不经过 ``bridge_after``）。"""
    return _hook_truthy_config(cfg_h.get("span_next_scene"))


def _hook_plan_span_media_total_sec(
    hk: dict[str, Any], cfg_h: dict[str, Any], root: Path, scene: dict
) -> float | None:
    if hk.get("_span_media_total_sec") is not None:
        try:
            return max(0.12, float(hk["_span_media_total_sec"]))
        except (TypeError, ValueError):
            pass
    if _hook_span_next_scene_flag(cfg_h) or hk.get("_hook_span_continuation"):
        return _resolve_hook_overlay_window_sec_with_segments(cfg_h, root, scene)
    return None


def _apply_hook_span_next_scene_extensions(
    plan: list[dict[str, Any]],
    duration: float,
    root: Path,
    scene: dict,
) -> None:
    """镜内拉长叠层至镜尾，并为未播完的跨镜素材打标（仅相邻下一镜接续）。"""
    d = float(duration)
    root_p = Path(root).resolve()
    for hk in plan:
        if not isinstance(hk, dict):
            continue
        cfg_h = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        total = _hook_plan_span_media_total_sec(hk, cfg_h, root_p, scene)
        if total is None:
            continue
        if not hook_cfg_has_resolved_media_overlay(cfg_h, root_p):
            continue
        try:
            t0 = float(hk.get("start", 0.0))
            t1 = float(hk.get("end", 0.0))
        except (TypeError, ValueError):
            continue
        try:
            shown_before = max(0.0, float(hk.get("_span_shown_sec", 0.0)))
        except (TypeError, ValueError):
            shown_before = 0.0
        shown_this = max(0.0, t1 - t0)
        cumulative = shown_before + shown_this
        if total <= cumulative + 1e-3:
            continue
        old_end = t1
        if t1 < d - 1e-3:
            hk["end"] = d
            t1 = d
            shown_this = max(0.0, t1 - t0)
            cumulative = shown_before + shown_this
            if old_end < t1 - 1e-3:
                hk["_suppress_hook_exit_sfx"] = True
        remaining = total - cumulative
        if remaining > 1e-3:
            hk["_span_continues_next"] = True
            hk["_span_media_total_sec"] = total
            hk["_span_shown_sec"] = cumulative
            hk["_suppress_hook_exit_sfx"] = True


def _hook_span_cache_token(scene: dict) -> list[dict[str, Any]]:
    """上一镜跨镜接续指纹：供下一镜画面缓存键区分接续叠层。"""
    plan = scene.get("_hook_overlay_plan")
    if not isinstance(plan, list):
        return []
    out: list[dict[str, Any]] = []
    for hk in plan:
        if not isinstance(hk, dict) or not hk.get("_span_continues_next"):
            continue
        try:
            out.append(
                {
                    "id": str(hk.get("id", "")),
                    "shown": round(float(hk.get("_span_shown_sec", 0.0)), 4),
                    "total": round(float(hk.get("_span_media_total_sec", 0.0)), 4),
                }
            )
        except (TypeError, ValueError):
            continue
    return out


def _inject_hook_span_continuations_from_previous(
    prev_scene: dict,
    cur_scene: dict,
    prev_duration: float,
    cur_duration: float,
    root: Path,
) -> None:
    """上一镜 ``_span_continues_next`` 的图/视频叠层在本镜 t=0 起接续（跳过 bridge 段）。"""
    prev_plan = prev_scene.get("_hook_overlay_plan")
    if not isinstance(prev_plan, list):
        return
    root_p = Path(root).resolve()
    cur_d = float(cur_duration)
    if cur_d <= 1e-3:
        return
    new_entries: list[dict[str, Any]] = []
    for hk in prev_plan:
        if not isinstance(hk, dict) or not hk.get("_span_continues_next"):
            continue
        cfg_h = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        if not hook_cfg_has_resolved_media_overlay(cfg_h, root_p):
            continue
        try:
            total = float(hk.get("_span_media_total_sec", 0.0))
            shown_cum = float(hk.get("_span_shown_sec", 0.0))
        except (TypeError, ValueError):
            continue
        remaining = total - shown_cum
        if remaining <= 1e-3:
            continue
        cont_end = min(cur_d, remaining)
        if cont_end <= 1e-3:
            continue
        new_entries.append(
            {
                "id": str(hk.get("id", "")),
                "inner": hk.get("inner", ""),
                "start": 0.0,
                "end": float(cont_end),
                "cfg": cfg_h,
                "_hook_span_continuation": True,
                "_span_media_total_sec": total,
                "_span_shown_sec": shown_cum,
                "_hook_span_source_trim_start": shown_cum,
                "_suppress_hook_enter_sfx": True,
            }
        )
    if not new_entries:
        return
    merged = new_entries + list(cur_scene.get("_hook_overlay_plan") or [])
    _finalize_hook_overlay_plan_and_audio_mix(cur_scene, merged, cur_d, root_p)


def _hook_is_clear_before_hooks_flag(cfg_h: dict) -> bool:
    """钩子 ``is_clear_before_hooks``：本钩进入时结束时间轴上仍显示的旧钩，且不为其播放离场音效。"""
    v = cfg_h.get("is_clear_before_hooks")
    if v is True:
        return True
    if v is False or v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def _rebuild_hook_overlay_audio_mix(
    plan: list[dict[str, Any]], duration: float, root: Path
) -> list[dict[str, Any]]:
    """由最终 ``_hook_overlay_plan`` 生成钩子视频音轨混入项（截断后时长须与此一致）。"""
    out: list[dict[str, Any]] = []
    root = Path(root)
    d = float(duration)
    for hk in plan:
        if not isinstance(hk, dict):
            continue
        raw_cfg = hk.get("cfg")
        cfg_h: dict[str, Any] = raw_cfg if isinstance(raw_cfg, dict) else {}
        try:
            t0 = float(hk.get("start", 0.0))
            t1 = min(d, float(hk.get("end", 0.0)))
        except (TypeError, ValueError):
            continue
        if t1 <= t0 + 1e-4:
            continue
        vkey = _hook_cfg_video_rel(cfg_h)
        vp = (root / vkey).resolve() if vkey else None
        if (
            vp is not None
            and vp.is_file()
            and not is_image_file(vp)
            and not bool(cfg_h.get("mute_video", False))
            and ffprobe_has_audio(vp)
        ):
            src_trim = 0.0
            try:
                src_trim = max(0.0, float(hk.get("_hook_span_source_trim_start", 0.0)))
            except (TypeError, ValueError):
                pass
            out.append(
                _hook_audio_mix_item(vp, t0, t1 - t0, cfg_h, source_trim_start=src_trim)
            )
    return out


def _finalize_hook_overlay_plan_and_audio_mix(
    scene: dict,
    plan: list[dict[str, Any]],
    duration: float,
    root: Path,
) -> None:
    """排序、按 ``is_clear_before_hooks`` 截断旧叠层（并标记不播离场音）、去掉零时长窗、写回 plan 与 audio_mix。"""
    if not plan:
        scene["_hook_overlay_plan"] = []
        scene["_hook_audio_mix"] = []
        return
    plan.sort(key=lambda x: float(x.get("start", 0.0)))
    ch = _scene_canvas_height_from_cfg(scene)
    expand_hook_overlay_segment_plan(plan, float(duration), Path(root).resolve(), ch)
    plan.sort(key=lambda x: float(x.get("start", 0.0)))
    d = float(duration)
    _apply_hook_span_next_scene_extensions(plan, d, root, scene)
    for i, hk in enumerate(plan):
        if not isinstance(hk, dict):
            continue
        cfg = hk.get("cfg")
        if not isinstance(cfg, dict) or not _hook_is_clear_before_hooks_flag(cfg):
            continue
        try:
            t_cut = float(hk.get("start", 0.0))
        except (TypeError, ValueError):
            continue
        for j in range(i):
            hj = plan[j]
            if not isinstance(hj, dict):
                continue
            try:
                sj = float(hj.get("start", 0.0))
                ej = float(hj.get("end", 0.0))
            except (TypeError, ValueError):
                continue
            if sj >= t_cut - 1e-9:
                continue
            if ej <= t_cut + 1e-9:
                continue
            old_end = ej
            hj["end"] = min(d, t_cut)
            if old_end > float(hj["end"]) + 1e-6:
                hj["_suppress_hook_exit_sfx"] = True
    plan[:] = [
        hk
        for hk in plan
        if isinstance(hk, dict)
        and float(hk.get("end", 0.0)) > float(hk.get("start", 0.0)) + 1e-4
    ]
    scene["_hook_overlay_plan"] = plan
    scene["_hook_audio_mix"] = _rebuild_hook_overlay_audio_mix(plan, d, root)


def build_hook_overlay_plan(scene: dict, duration: float, root: Path, cfg: dict) -> None:
    """按正文声部比例将钩子叠层钉在分镜时间轴（B：不拉长口播时长）；若已写入 ``_hook_mixin_overlay_windows`` 则优先。

    ``_hook_mixin_overlay_windows`` 的 start/end 相对**正文音轨起点**（与分段 TTS 一致）；若存在
    ``speak_before_body``，最终分镜音轨为「标题 + 停顿 + 正文」，须加上 ``_scene_speech_intro_sec``
    才能与 ``apath`` 时间对齐（字幕 mixin 分支已对字幕做同样平移）。

    同一镜可混用：仅部分钩写 ``is_mixin_timeline`` 时，其余钩仍按去钩稿位置叠入（不插入口播静音）。

    若某钩 ``is_clear_before_hooks`` 为真，在其 ``start`` 时刻将此前已开始且仍在显示的旧钩叠层截断至该时刻，
    被截断的旧钩不播放离场音效（``sfx_exit``）；钩子视频音轨混入时长与截断后的窗一致。
    """
    win_pre = scene.get("_hook_mixin_overlay_windows")
    if isinstance(win_pre, list) and win_pre:
        intro = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
        mixin_ids = {
            str(w.get("id", "")).strip()
            for w in win_pre
            if str(w.get("id", "")).strip()
        }
        root_hooks = cfg.get("hooks_defaults") if isinstance(cfg.get("hooks_defaults"), dict) else {}
        scene_hooks = scene.get("hooks")
        if not isinstance(scene_hooks, dict):
            scene_hooks = {}
        plan: list[dict[str, Any]] = []
        for w in win_pre:
            hid_w = str(w.get("id", "")).strip()
            w_cfg = w.get("cfg") if isinstance(w.get("cfg"), dict) else {}
            cfg_h = _merged_hook_cfg_for_id(root_hooks, scene_hooks, hid_w, w_cfg)
            t0 = float(w.get("start", 0.0)) + intro
            t1 = float(w.get("end", 0.0)) + intro
            if t1 <= t0 + 1e-4:
                continue
            plan.append(
                {
                    "id": str(w.get("id", "")),
                    "inner": w.get("inner", ""),
                    "start": t0,
                    "end": min(float(duration), t1),
                    "cfg": cfg_h,
                }
            )
        metas = scene.get("_hook_metas") or []
        for hm in metas:
            hid = str(hm.get("id", "")).strip()
            if not hid or hid in mixin_ids:
                continue
            cfg_h: dict[str, Any] = _merged_hook_cfg_for_id(root_hooks, scene_hooks, hid)
            prefix = int(hm.get("prefix_stripped_len", 0))
            t_body_local = _body_local_time_at_stripped_prefix(scene, prefix, duration)
            t0 = intro + t_body_local
            win = _resolve_hook_overlay_window_sec_with_segments(cfg_h, root, scene)
            t1 = min(float(duration), float(t0) + float(win))
            if t1 <= float(t0) + 1e-3:
                continue
            plan.append(
                {
                    "id": hid,
                    "inner": hm.get("inner", ""),
                    "start": float(t0),
                    "end": float(t1),
                    "cfg": cfg_h,
                }
            )
        _finalize_hook_overlay_plan_and_audio_mix(scene, plan, float(duration), Path(root))
        return

    metas = scene.get("_hook_metas") or []
    if not metas:
        scene.pop("_hook_overlay_plan", None)
        scene.pop("_hook_audio_mix", None)
        return
    root_hooks = cfg.get("hooks_defaults") if isinstance(cfg.get("hooks_defaults"), dict) else {}
    scene_hooks = scene.get("hooks")
    if not isinstance(scene_hooks, dict):
        scene_hooks = {}
    stripped = str(scene.get("_text_stripped_hooks", ""))
    L = max(1, len(stripped))
    t_line, speech_w = hotword_body_timeline_window(scene, duration)
    plan: list[dict[str, Any]] = []
    for hm in metas:
        hid = str(hm.get("id", "")).strip()
        if not hid:
            continue
        cfg_h: dict[str, Any] = _merged_hook_cfg_for_id(root_hooks, scene_hooks, hid)
        prefix = int(hm.get("prefix_stripped_len", 0))
        t0 = t_line + float(speech_w) * min(1.0, max(0.0, float(prefix) / float(L)))
        win = _resolve_hook_overlay_window_sec_with_segments(cfg_h, root, scene)
        t1 = min(float(duration), float(t0) + float(win))
        if t1 <= float(t0) + 1e-3:
            continue
        plan.append(
            {
                "id": hid,
                "inner": hm.get("inner", ""),
                "start": float(t0),
                "end": float(t1),
                "cfg": cfg_h,
            }
        )
    _finalize_hook_overlay_plan_and_audio_mix(scene, plan, float(duration), Path(root))


def append_hotword_video_audio_mix_items(
    scene: dict, duration: float, *, scene_idx: int
) -> None:
    """单格热词视频在 ``mute_video`` 不为真时，将素材音轨按热词时间窗追加进 ``_hook_audio_mix``。

    默认与 `assets.mute_video` 一致：未写或 true 表示静音（不混入时间线）。须在热词 SFX 解析之后调用，
    以便 ``array_order`` / ``list_order`` / ``script_order`` 已写入 ``_hotword_resolved_windows``。
    仅处理单路径 ``media`` / ``image`` / ``video``；``media_group`` 多格不在此列。
    """
    mix = list(scene.get("_hook_audio_mix") or [])
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        scene["_hook_audio_mix"] = mix
        return
    d = float(duration)
    for idx, raw_item in enumerate(raw):
        if not isinstance(raw_item, dict):
            continue
        item = merge_hotword_item(scene, raw_item)
        if not hotword_entry_participates_timeline(scene, item):
            continue
        mg = item.get("media_group")
        if isinstance(mg, list) and len(mg) > 0:
            continue
        if not any(str(item.get(k, "") or "").strip() for k in ("media", "image", "video")):
            continue
        if bool(item.get("mute_video", True)):
            continue
        p, is_vid = resolve_hotword_media_abs(scene, item, scene_idx=scene_idx)
        if not is_vid or not p.is_file() or not ffprobe_has_audio(p):
            continue
        start, end = resolve_hotword_window(item, scene, d, hotword_raw_index=idx)
        if hotword_persist_until_scene_end(item):
            end = float(d)
        end = min(d, float(end))
        if end <= float(start) + 1e-3:
            continue
        win_dur = float(end) - float(start)
        mix.append(_hook_audio_mix_item(p, float(start), win_dur, item))
    scene["_hook_audio_mix"] = mix


def _hook_overlay_max_width_px(cfg_h: dict, canvas_w: int) -> int:
    """叠层图/视频最大宽度：默认画布宽度的 1/4，可用 `overlay_width_fraction` 覆盖（0.05～1）。"""
    raw = cfg_h.get("overlay_width_fraction")
    if raw is None:
        frac = 0.25
    else:
        try:
            frac = float(raw)
        except (TypeError, ValueError):
            frac = 0.25
    frac = max(0.05, min(1.0, frac))
    return max(48, int(canvas_w * frac))


def _hook_box_cover_scale_filter(
    box_w: int, box_h: int, *, overscan: float = 1.0
) -> str:
    """按比例 **cover** 放大后居中裁切至目标框；与 ``_background_canvas_fit_filters`` cover 分支一致。

    ``overscan``>1 时先按略大于目标框的比例放大再裁切，避免 SAR/舍入在叠层边缘露底。
    末尾 ``scale=W:H`` 强制输出像素尺寸与画布一致。
    """
    w = max(2, int(box_w))
    h = max(2, int(box_h))
    osf = float(overscan)
    if not math.isfinite(osf) or osf < 1.0:
        osf = 1.0
    sw, sh = w, h
    if osf > 1.001:
        sw = max(w + 2, int(math.ceil(w * osf)))
        sh = max(h + 2, int(math.ceil(h * osf)))
        if sw % 2:
            sw += 1
        if sh % 2:
            sh += 1
    return (
        f"setsar=1,"
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=bilinear,"
        f"crop={w}:{h}:max(0\\,min(iw-{w}\\,(iw-{w})/2)):max(0\\,min(ih-{h}\\,(ih-{h})/2)),"
        f"scale={w}:{h}:flags=bilinear"
    )


def _hook_canvas_cover_scale_filter(canvas_w: int, canvas_h: int) -> str:
    """钩子/热词全幅 media：cover 铺满主画布（略 overscan 防露边）。"""
    return _hook_box_cover_scale_filter(canvas_w, canvas_h, overscan=1.03)


def _hook_overlay_media_scale_filters(
    cfg_h: dict[str, Any], canvas_w: int, canvas_h: int
) -> str:
    """钩子图/视频的 scale（及必要时 crop）链，供 filter_complex 使用。`media_size` 对纯文本 drawtext 无效。

    凡需铺满某一矩形区域时均用 **cover**（放大后居中裁切），不用 decrease+pad，避免比例不一致时叠层内留空露出底片。
    若 ``media_fill_canvas: true``：铺满主画布。否则 ``media_size`` 宽高框 / 占屏宽比例 / 默认小框高度同画布高，均 cover 进该框。
    """
    if _hook_media_fill_canvas(cfg_h):
        return _hook_canvas_cover_scale_filter(canvas_w, canvas_h)
    ms = cfg_h.get("media_size")
    if isinstance(ms, dict):

        def _pos_float(key: str) -> float | None:
            v = ms.get(key)
            if v is None:
                return None
            try:
                x = float(v)
                return x if x > 0 else None
            except (TypeError, ValueError):
                return None

        w = _pos_float("width")
        h = _pos_float("height")
        raw_sc = ms.get("scale")
        sc_v: float | None = None
        if raw_sc is not None:
            try:
                sc_v = float(raw_sc)
            except (TypeError, ValueError):
                sc_v = None

        if w is not None and h is not None:
            wi = max(2, int(round(w)))
            hi = max(2, int(round(h)))
            return _hook_box_cover_scale_filter(wi, hi)

        if sc_v is not None:
            if sc_v > 1.0:
                frac = max(0.05, min(1.0, sc_v / 100.0))
            else:
                frac = max(0.05, min(1.0, sc_v))
            if frac >= 0.99:
                return _hook_canvas_cover_scale_filter(canvas_w, canvas_h)
            mw = max(48, int(canvas_w * frac))
            return _hook_box_cover_scale_filter(mw, canvas_h)

        if w is not None:
            wi = max(2, int(round(w)))
            return _hook_box_cover_scale_filter(wi, canvas_h)
        if h is not None:
            hi = max(2, int(round(h)))
            return _hook_box_cover_scale_filter(canvas_w, hi)

    mw = _hook_overlay_max_width_px(cfg_h, canvas_w)
    return _hook_box_cover_scale_filter(mw, canvas_h)


def mix_hook_overlay_audio_into_timeline(
    base_m4a: Path,
    scene: dict,
    work: Path,
    scene_idx: int,
) -> Path:
    """将 ``_hook_audio_mix`` 中的视频音轨（钩子 + 单格热词视频）按时间窗叠入分镜时间线（amix）。

    钩子默认不静音除非 ``mute_video``；热词视频默认静音（``mute_video`` 默认 true），与 ``assets.mute_video`` 一致。
    """
    items = scene.get("_hook_audio_mix") or []
    if not items:
        return base_m4a
    cur = base_m4a
    for k, it in enumerate(items):
        hook_path = Path(it["path"])
        st = float(it["start"])
        dur = float(it["duration"])
        if dur <= 1e-4 or not hook_path.is_file():
            continue
        src_trim = 0.0
        try:
            src_trim = max(0.0, float(it.get("source_trim_start", 0.0)))
        except (TypeError, ValueError):
            pass
        out = work / f"scene_{scene_idx:03d}_hookmix_{k:02d}.m4a"
        delay_ms = max(0, int(round(st * 1000.0)))
        dur_s = f"{dur:.4f}"
        trim_s = f"{src_trim:.4f}"
        vol_lin = it.get("volume_lin")
        vol_f = ""
        if vol_lin is not None:
            try:
                g = max(0.0, min(1.0, float(vol_lin)))
                vol_f = f",volume={g:.8f}"
            except (TypeError, ValueError):
                vol_f = ""
        fc = (
            f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=start={trim_s}:duration={dur_s},"
            f"asetpts=PTS-STARTPTS{vol_f},adelay={delay_ms}:all=1[hx];"
            f"[0:a]aresample=48000,aformat=channel_layouts=stereo[bx];"
            f"[bx][hx]amix=inputs=2:duration=first:normalize=0:dropout_transition=0[outa]"
        )
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(cur),
                "-i",
                str(hook_path),
                "-filter_complex",
                fc,
                "-map",
                "[outa]",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out),
            ]
        )
        cur = out
    return cur


def _hotword_op_is_timeline_media(o: dict) -> bool:
    return o.get("kind") in ("media", "media_group")


def _filter_hotword_ops_for_emit(
    ops: list[dict], hotwords_emit: str | None
) -> list[dict]:
    if hotwords_emit == "media_only":
        return [o for o in ops if _hotword_op_is_timeline_media(o)]
    if hotwords_emit == "text_only":
        return [o for o in ops if not _hotword_op_is_timeline_media(o)]
    return ops


def _merge_hotwords_stage_into_hook_bun(
    hook_bun: dict[str, Any],
    vf_line: str,
    fc_hot: str | None,
    paper_pngs: list[Path],
    vf_aux_extra: list[dict],
) -> None:
    """将 ``append_hotwords_vf`` 一段结果写回钩子 bundle，供 narration_pip 等分阶段继续接链。"""
    out_label = str(hook_bun.get("filter_complex_out_label") or "outfc").strip() or "outfc"
    if fc_hot is not None:
        m = re.search(r"\[([A-Za-z0-9_]+)\]\s*$", str(fc_hot).strip())
        if m:
            out_label = str(m.group(1))
    hook_bun["vf"] = vf_line if fc_hot is None else None
    hook_bun["filter_complex"] = fc_hot
    hook_bun["filter_complex_out_label"] = out_label
    if vf_aux_extra:
        hook_bun["vf_aux_inputs"] = list(vf_aux_extra)
    else:
        hook_bun["vf_aux_inputs"] = [
            {"path": p, "mode": "loop1"} for p in (paper_pngs or [])
        ]


# 钩子口播小窗：固定 3:4 竖版；未在 hooks_defaults / 单钩 narration_pip 中覆盖的键沿用此默认
NARRATION_PIP_ASPECT: tuple[float, float] = (3.0, 4.0)
DEFAULT_HOOK_NARRATION_PIP: dict[str, Any] = {
    "margin_top_px": 60,
    "margin_left_px": 22,
    "margin_right_px": 22,
    "inner_scale": 1.5,
    "inner_offset_x": 20,
    "inner_offset_y": -40,
    "aspect_ratio": "3:4",
    "size_ratio": 0.18,
}
# 口播小窗外壳 PNG（矢量生成见 generate_narration_pip_shell.py）
DEFAULT_NARRATION_PIP_SHELL_REL = "face/narration_pip_shell.png"
DEFAULT_NARRATION_PIP_CLIP_MASK_REL = "face/narration_pip_clip_mask.png"


def _narration_pip_shell_disabled(raw: object) -> bool:
    if raw is None:
        return False
    if raw is False:
        return True
    s = str(raw).strip().lower()
    if not s:
        return False
    return s in ("false", "0", "off", "none", "no")


def resolve_narration_pip_shell_path(
    root: Path,
    *,
    pip_defaults: dict[str, Any] | None = None,
    frame_image_hint: str = "",
) -> Path | None:
    """解析口播小窗外壳 PNG；``frame_image_hint`` 为 ``false``/``none`` 时禁用。"""
    if _narration_pip_shell_disabled(frame_image_hint):
        return None
    root = Path(root).resolve()
    candidates: list[str] = []
    hint = str(frame_image_hint or "").strip()
    if hint:
        candidates.append(hint)
    if isinstance(pip_defaults, dict):
        for key in ("frame_image", "shell_image", "border_image"):
            v = pip_defaults.get(key)
            if v is not None and not _narration_pip_shell_disabled(v):
                s = str(v).strip()
                if s:
                    candidates.append(s)
    candidates.append(DEFAULT_NARRATION_PIP_SHELL_REL)
    seen: set[str] = set()
    for rel in candidates:
        if rel in seen:
            continue
        seen.add(rel)
        p = (root / rel).resolve()
        if p.is_file():
            return p
    return None


def resolve_narration_pip_clip_mask_path(
    root: Path,
    *,
    pip_defaults: dict[str, Any] | None = None,
    clip_mask_hint: str = "",
    shell_path: Path | None = None,
) -> Path | None:
    """解析口播小窗内窗裁切蒙版（灰度 PNG，白=视频可见区）。"""
    if _narration_pip_shell_disabled(clip_mask_hint):
        return None
    root = Path(root).resolve()
    candidates: list[str] = []
    hint = str(clip_mask_hint or "").strip()
    if hint:
        candidates.append(hint)
    if isinstance(pip_defaults, dict):
        for key in ("clip_mask", "clip_mask_image", "mask_image"):
            v = pip_defaults.get(key)
            if v is not None and not _narration_pip_shell_disabled(v):
                s = str(v).strip()
                if s:
                    candidates.append(s)
    if shell_path is not None:
        sibling = shell_path.parent / "narration_pip_clip_mask.png"
        if sibling.is_file():
            return sibling.resolve()
    candidates.append(DEFAULT_NARRATION_PIP_CLIP_MASK_REL)
    seen: set[str] = set()
    for rel in candidates:
        if rel in seen:
            continue
        seen.add(rel)
        p = (root / rel).resolve()
        if p.is_file():
            return p
    return None


def _parse_narration_pip_aspect_ratio(block: dict[str, Any]) -> tuple[float, float]:
    """口播小窗固定 3:4；配置里其它比例忽略。"""
    _ = block
    return NARRATION_PIP_ASPECT


def _narration_pip_box_px(
    canvas_w: int,
    canvas_h: int,
    size_ratio: float,
    aspect: tuple[float, float],
    *,
    margin_top: int,
) -> tuple[int, int]:
    """由 ``size_ratio`` 与 3:4 宽高比得到小窗外框像素（宽、高）。"""
    ratio = max(0.06, min(0.55, float(size_ratio)))
    cw = max(1, int(canvas_w))
    ch = max(1, int(canvas_h))
    mt = max(0, int(margin_top))
    aw, ah = aspect
    pip_w = max(32, int(round(cw * ratio)))
    pip_h = max(32, int(round(pip_w * ah / aw)))
    max_h = max(32, ch - mt - 8)
    if pip_h > max_h:
        pip_h = max_h
        pip_w = max(32, int(round(pip_h * aw / ah)))
    return pip_w, pip_h


def _canonical_narration_pip_position(raw: str) -> str:
    """将 ``position`` / ``corner`` 规范为 ``left`` | ``center`` | ``right``。"""
    s = (raw or "").strip().lower()
    if not s:
        return "left"
    if s in ("center", "middle", "centre", "mid"):
        return "center"
    if s in (
        "right",
        "top_right",
        "upper_right",
        "right_top",
        "east",
        "bottom_right",
        "lower_right",
        "right_bottom",
    ):
        return "right"
    return "left"


def _normalized_hook_narration_pip(
    cfg_h: dict[str, Any],
    pip_defaults: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """解析钩子上的口播小窗配置；未启用返回 None。

    固定 **3:4 竖版** + ``narration_pip_shell.png`` 透明区裁切口播视频。
    先并入 ``DEFAULT_HOOK_NARRATION_PIP``，再与根级 ``hooks_defaults.narration_pip``、单钩对象浅合并。
    ``position``（或 ``corner``）：成片仅 ``left`` / ``center`` / ``right``。
    """
    base: dict[str, Any] = dict(DEFAULT_HOOK_NARRATION_PIP)
    if isinstance(pip_defaults, dict):
        base = {
            **base,
            **{k: v for k, v in pip_defaults.items() if k != "enabled"},
        }
    raw = cfg_h.get("narration_pip")
    block: dict[str, Any]
    if raw is True:
        block = dict(base)
    elif isinstance(raw, dict):
        if raw.get("enabled") is False:
            return None
        block = {
            **base,
            **{k: v for k, v in raw.items() if k != "enabled"},
        }
    elif bool(cfg_h.get("narration_pip_enabled")) or bool(cfg_h.get("spoken_video_pip")):
        block = dict(base)
    else:
        return None
    ratio = float(block.get("size_ratio", block.get("diameter_ratio", 0.2)))
    ratio = max(0.06, min(0.55, ratio))
    pos_raw = str(block.get("position", block.get("corner", "left"))).strip().lower()
    pos = _canonical_narration_pip_position(pos_raw)
    base_margin = int(block.get("margin_px", 22))
    base_margin = max(0, min(240, base_margin))

    def _margin_edge_px(edge_key: str) -> int | None:
        if edge_key not in block or block[edge_key] is None:
            return None
        if isinstance(block[edge_key], str) and str(block[edge_key]).strip() == "":
            return None
        try:
            return max(0, min(240, int(block[edge_key])))
        except (TypeError, ValueError):
            return None

    mt = _margin_edge_px("margin_top_px")
    mr = _margin_edge_px("margin_right_px")
    mb = _margin_edge_px("margin_bottom_px")
    ml = _margin_edge_px("margin_left_px")
    if mt is None:
        mt = base_margin
    if mr is None:
        mr = base_margin
    if mb is None:
        mb = base_margin
    if ml is None:
        ml = base_margin
    inner_scale = float(block.get("inner_scale", block.get("pip_inner_scale", 1.0)))
    inner_scale = max(0.5, min(3.0, inner_scale))
    iox = int(block.get("inner_offset_x", block.get("pip_offset_x", 0)))
    ioy = int(block.get("inner_offset_y", block.get("pip_offset_y", 0)))
    oox = int(block.get("overlay_offset_x", block.get("pip_overlay_offset_x", 0)))
    ooy = int(block.get("overlay_offset_y", block.get("pip_overlay_offset_y", 0)))
    oox = max(-4096, min(4096, oox))
    ooy = max(-4096, min(4096, ooy))
    vid_override = str(block.get("video", block.get("path", ""))).strip()
    frame_image = ""
    for _fk in ("frame_image", "shell_image", "border_image"):
        if _fk in block:
            frame_image = block.get(_fk)
            break
    aspect = _parse_narration_pip_aspect_ratio(block)
    return {
        "size_ratio": ratio,
        "aspect_ratio": aspect,
        "position": pos,
        "margin_top": mt,
        "margin_right": mr,
        "margin_bottom": mb,
        "margin_left": ml,
        "inner_scale": inner_scale,
        "inner_offset_x": iox,
        "inner_offset_y": ioy,
        "overlay_offset_x": oox,
        "overlay_offset_y": ooy,
        "video_override": vid_override,
        "frame_image": frame_image,
    }


def scene_has_hook_narration_pip(scene: dict) -> bool:
    plan = scene.get("_hook_overlay_plan")
    if not isinstance(plan, list):
        return False
    pip_def = scene.get("_hooks_defaults_narration_pip")
    pip_def = pip_def if isinstance(pip_def, dict) else None
    for hk in plan:
        ch = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        if _normalized_hook_narration_pip(ch, pip_def):
            return True
    return False


def _narration_pip_source_time_at_scene_t(
    plan: list[dict] | None, t_local: float, fallback_src0: float
) -> float:
    """口播视频在场景本地时刻 ``t_local`` 对应的素材时间（秒）。"""
    t_local = float(t_local)
    base_fb = max(0.0, float(fallback_src0))
    if not plan:
        return base_fb + t_local
    primaries: list[dict] = []
    for it in plan:
        if it.get("intro_hold") or it.get("background_only"):
            continue
        if str(it.get("label", "")).strip() != "primary":
            continue
        if bool(it.get("is_image")):
            continue
        primaries.append(it)
    if not primaries:
        return base_fb + t_local

    def _t0(entry: dict) -> float:
        return float(entry.get("timeline_start_sec", 0.0) or 0.0)

    primaries.sort(key=_t0)
    if t_local + 1e-4 < _t0(primaries[0]):
        it0 = primaries[0]
        return max(0.0, float(it0.get("source_start_sec", 0.0) or 0.0))
    for it in primaries:
        t0 = _t0(it)
        d = float(it.get("duration_sec", 0.0) or 0.0)
        ss = float(it.get("source_start_sec", 0.0) or 0.0)
        if d <= 1e-6:
            continue
        if t_local + 1e-4 < t0:
            continue
        if t_local <= t0 + d + 1e-3:
            return max(0.0, ss + (t_local - t0))
    itl = primaries[-1]
    return max(
        0.0,
        float(itl.get("source_start_sec", 0.0) or 0.0) + float(itl.get("duration_sec", 0.0) or 0.0),
    )


def _pip_corner_xy(
    pos: str,
    cw: int,
    ch: int,
    pw: int,
    ph: int,
    margin_top: int,
    margin_right: int,
    margin_bottom: int,
    margin_left: int,
) -> tuple[int, int]:
    mt = max(0, int(margin_top))
    mr = max(0, int(margin_right))
    _ = max(0, int(margin_bottom))  # 保留形参与旧调用兼容；当前几何不用底边距
    ml = max(0, int(margin_left))
    pw = max(1, int(pw))
    _ = max(1, int(ph))
    pos_canon = _canonical_narration_pip_position(pos)
    if pos_canon == "center":
        return max(0, (cw - pw) // 2), mt
    if pos_canon == "right":
        return max(0, cw - pw - mr), mt
    return ml, mt


def _narration_pip_video_decode_normalize_vf(canvas_w: int, canvas_h: int, canvas_fps: int) -> str:
    """口播小窗源视频在 ``trim`` 之前统一到固定分辨率与帧率。

    拼接/长素材（如 ``longcat_stitched``）中途改宽高时，filter_complex 会触发
    ``Reconfiguring filter graph``；与多条 ``trim`` 共用一路解码及 ``h264_videotoolbox``
    组合时，可能在**尾帧**卡住（日志里 frame 不再增长、fps→0）。
    """
    w = max(32, int(canvas_w))
    h = max(32, int(canvas_h))
    cf = max(1, int(canvas_fps))
    return (
        f"scale={w}:{h}:force_original_aspect_ratio=increase,"
        f"crop={w}:{h}:(iw-{w})/2:(ih-{h})/2,setsar=1,fps={cf}:round=near,"
    )


def _join_filter_complex_segments(
    base_fc: str | None, parts: list[str]
) -> str:
    """拼接 filter_complex 片段，避免空前缀产生 ``;[label]``（ffmpeg: No such filter: ''）。"""
    base = str(base_fc or "").strip().rstrip(";")
    chunks = [str(p).strip().rstrip(";") for p in parts if p and str(p).strip()]
    if not base:
        return ";".join(chunks)
    if not chunks:
        return base
    return base + ";" + ";".join(chunks)


def _bootstrap_filter_complex_from_vf_line(bundle: dict[str, Any]) -> None:
    """仅有 ``-vf`` 链、尚无 filter_complex 时，生成 ``[0:v]…[outfc]`` 供后续 overlay 引用。"""
    fc = bundle.get("filter_complex")
    vf_line = bundle.get("vf")
    if fc or not vf_line:
        return
    vf_s = str(vf_line).strip()
    if not vf_s:
        return
    bundle["filter_complex"] = f"[0:v]{vf_s}[outfc]"
    bundle["vf"] = None
    bundle.setdefault("filter_complex_out_label", "outfc")


def append_narration_pip_to_bundle(
    bundle: dict[str, Any],
    scene: dict,
    duration: float,
    width: int,
    height: int,
    scene_idx: int,
    root: Path,
    canvas_fps: int,
    background_cfg: dict | None = None,
) -> None:
    """在钩子媒体与热词媒体之上、钩子/热词文案之下叠口播小窗（按 ``_hook_overlay_plan`` 时间窗；外形见 narration_pip.shape）。"""
    plan_raw = scene.get("_visual_plan_for_pip")
    plan: list[dict] | None = plan_raw if isinstance(plan_raw, list) else None
    fb = float(scene.get("_pip_fallback_source_start_sec", 0.0) or 0.0)
    hook_plan = scene.get("_hook_overlay_plan")
    if not isinstance(hook_plan, list):
        return
    root = Path(root).resolve()
    pip_def_raw = scene.get("_hooks_defaults_narration_pip")
    pip_def = pip_def_raw if isinstance(pip_def_raw, dict) else None
    pip_items: list[tuple[float, float, dict[str, Any], dict[str, Any]]] = []
    for hk in hook_plan:
        cfg_h = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        pip = _normalized_hook_narration_pip(cfg_h, pip_def)
        if not pip:
            continue
        st = float(hk.get("start", 0.0))
        en = float(hk.get("end", 0.0))
        en = min(float(duration), en)
        if en <= st + 1e-3:
            continue
        pip_items.append((st, en, pip, cfg_h))
    if not pip_items:
        return

    shell_path = resolve_narration_pip_shell_path(root, pip_defaults=pip_def)
    shell_vin: int | None = None
    clip_mask_vin: int | None = None

    vf_aux = list(bundle.get("vf_aux_inputs") or [])
    _bootstrap_filter_complex_from_vf_line(bundle)
    fc = bundle.get("filter_complex")
    cur = str(bundle.get("filter_complex_out_label") or "outfc").strip() or "outfc"
    extra: list[str] = []
    if shell_path is not None:
        clip_mask_path = resolve_narration_pip_clip_mask_path(
            root, pip_defaults=pip_def, shell_path=shell_path
        )
        vf_aux.append({"path": str(shell_path.resolve()), "mode": "loop1"})
        shell_vin = len(vf_aux)
        if clip_mask_path is not None:
            vf_aux.append({"path": str(clip_mask_path.resolve()), "mode": "loop1"})
            clip_mask_vin = len(vf_aux)
        else:
            print(
                f"警告: 场景 {scene_idx}: 未找到口播小窗裁切蒙版 "
                f"({DEFAULT_NARRATION_PIP_CLIP_MASK_REL})，"
                f"请运行 scripts/render/generate_narration_pip_shell.py",
                file=sys.stderr,
            )
    bg_eff: dict | None = (
        background_cfg if isinstance(background_cfg, dict) else None
    )
    if bg_eff is None:
        raw_bg = scene.get("_pip_background_cfg")
        if isinstance(raw_bg, dict):
            bg_eff = raw_bg

    for idx, (st, en, pip, _cfg_h) in enumerate(pip_items):
        pip_shell_vin = shell_vin
        if pip_shell_vin is not None:
            per_shell = resolve_narration_pip_shell_path(
                root,
                pip_defaults=pip_def,
                frame_image_hint=str(pip.get("frame_image", "")),
            )
            if per_shell is None:
                pip_shell_vin = None
        vk = pip["video_override"]
        use_bg_timeline = False
        bg_spd = DEFAULT_MEDIA_PLAYBACK_SPEED
        if vk:
            vp = (root / vk).resolve()
        else:
            bk = try_resolve_narration_pip_background_media_key(bg_eff, root)
            if bk:
                vp = (root / bk).resolve()
                use_bg_timeline = True
                try:
                    bg_spd = float((bg_eff or {}).get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
                except (TypeError, ValueError):
                    bg_spd = DEFAULT_MEDIA_PLAYBACK_SPEED
                if not math.isfinite(bg_spd) or bg_spd <= 0:
                    bg_spd = DEFAULT_MEDIA_PLAYBACK_SPEED
                bg_spd = max(0.05, min(20.0, bg_spd))
            else:
                pk = try_resolve_scene_media_key(scene)
                if not pk:
                    print(
                        f"警告: 场景 {scene_idx}: narration_pip 未指定 video，"
                        f"且根级 background 无视频底、无主轨视频素材，跳过小窗",
                        file=sys.stderr,
                    )
                    continue
                vp = (root / pk).resolve()
        if not vp.is_file() or is_image_file(vp):
            print(
                f"警告: 场景 {scene_idx}: narration_pip 素材非视频或不存在 {vp}，跳过",
                file=sys.stderr,
            )
            continue
        win_dur = max(0.05, en - st)
        if use_bg_timeline:
            align = scene.get("_longcat_align")
            if isinstance(align, dict):
                src_start = map_scene_local_to_stitch_media_sec(align, st)
                end_src = map_scene_local_to_stitch_media_sec(align, en)
                trim_dur_src = max(0.05, end_src - src_start)
            else:
                G = float(scene.get("_scene_global_start_sec", 0.0) or 0.0)
                src_start = max(0.0, G + st * bg_spd)
                trim_dur_src = max(0.05, win_dur * bg_spd)
        else:
            trim_dur_src = win_dur
            src_start = _narration_pip_source_time_at_scene_t(plan, st, fb)
        vdur = ffprobe_duration(vp)
        if math.isfinite(vdur) and vdur > 0.1:
            margin = trim_dur_src * 0.25 if use_bg_timeline else win_dur * 0.25
            src_start = min(src_start, max(0.0, vdur - margin))
        ratio = float(pip["size_ratio"])
        aspect = pip.get("aspect_ratio")
        if not isinstance(aspect, tuple):
            aspect = NARRATION_PIP_ASPECT
        pw, ph = _narration_pip_box_px(
            int(width),
            int(height),
            ratio,
            aspect,
            margin_top=int(pip["margin_top"]),
        )
        ox0, oy0 = _pip_corner_xy(
            pip["position"],
            int(width),
            int(height),
            pw,
            ph,
            pip["margin_top"],
            pip["margin_right"],
            pip["margin_bottom"],
            pip["margin_left"],
        )
        ox0 += int(pip.get("overlay_offset_x", 0))
        oy0 += int(pip.get("overlay_offset_y", 0))
        iscale = float(pip["inner_scale"])
        iox = int(pip["inner_offset_x"])
        ioy = int(pip["inner_offset_y"])
        scale_w = max(pw, int(round(pw * iscale)))
        scale_h = max(ph, int(round(ph * iscale)))
        enable = f"between(t\\,{st:.3f}\\,{en:.3f})"
            # 每枚小窗单独一路 ``-stream_loop -i``。多路 trim 曾共用同解码器仍会触发 VT 重配卡死；
            # 此外对长拼接素材关闭该路硬解（见 ``hwaccel_none``），避免中途改分辨率时尾帧挂死。
        vf_aux.append(
            {
                "path": str(vp.resolve()),
                "mode": "stream_loop",
                "hwaccel_none": True,
            }
        )
        vin = len(vf_aux)
        if use_bg_timeline:
            pre = ""
            mid_spd = ""
            if abs(bg_spd - DEFAULT_MEDIA_PLAYBACK_SPEED) > 1e-9:
                mid_spd = f"setpts=PTS/{bg_spd:.6f}/TB,"
            trim_chain = (
                f"trim=start={src_start:.4f}:duration={trim_dur_src:.4f},setpts=PTS-STARTPTS,"
                f"{mid_spd}setpts=PTS+{st:.6f}/TB,"
            )
        else:
            pre = _hotword_overlay_video_speed_prefix(
                vp, True, DEFAULT_MEDIA_PLAYBACK_SPEED, canvas_fps
            )
            trim_chain = (
                f"trim=start={src_start:.4f}:duration={win_dur:.4f},setpts=PTS-STARTPTS,"
                f"setpts=PTS+{st:.6f}/TB,"
            )
        lab_base = f"npip{scene_idx}_{idx}"
        nxt = f"{lab_base}o"
        _pip_norm = _narration_pip_video_decode_normalize_vf(width, height, canvas_fps)
        crop_tail = (
            f"scale={scale_w}:{scale_h}:force_original_aspect_ratio=increase,"
            f"crop={pw}:{ph}:(iw-{pw})/2+{iox}:(ih-{ph})/2+{ioy},"
        )
        lab_v0 = f"{lab_base}v0"
        if pip_shell_vin is not None and clip_mask_vin is not None:
            lab_srgb = f"{lab_base}sr"
            lab_cm = f"{lab_base}cm"
            chain = (
                f"[{vin}:v]{_pip_norm}{pre}{trim_chain}{crop_tail}format=rgba[{lab_v0}];"
                f"[{clip_mask_vin}:v]scale={pw}:{ph}:flags=lanczos,format=gray[{lab_cm}];"
                f"[{lab_v0}][{lab_cm}]alphamerge,setsar=1[{lab_base}];"
                f"[{pip_shell_vin}:v]scale={pw}:{ph}:flags=lanczos,format=rgba[{lab_srgb}];"
                f"[{lab_base}][{lab_srgb}]overlay=0:0:format=auto:shortest=1[{lab_base}tile];"
                f"[{cur}][{lab_base}tile]overlay=x={ox0}:y={oy0}:format=auto:shortest=0:enable='{enable}'[{nxt}]"
            )
        elif pip_shell_vin is not None:
            lab_srgb = f"{lab_base}sr"
            chain = (
                f"[{vin}:v]{_pip_norm}{pre}{trim_chain}{crop_tail}format=rgba[{lab_v0}];"
                f"[{pip_shell_vin}:v]scale={pw}:{ph}:flags=lanczos,format=rgba[{lab_srgb}];"
                f"[{lab_v0}][{lab_srgb}]overlay=0:0:format=auto:shortest=1[{lab_base}tile];"
                f"[{cur}][{lab_base}tile]overlay=x={ox0}:y={oy0}:format=auto:shortest=0:enable='{enable}'[{nxt}]"
            )
        else:
            chain = (
                f"[{vin}:v]{_pip_norm}{pre}{trim_chain}{crop_tail}setsar=1[{lab_base}];"
                f"[{cur}][{lab_base}]overlay=x={ox0}:y={oy0}:format=auto:shortest=0:enable='{enable}'[{nxt}]"
            )
        extra.append(chain)
        cur = nxt

    if not extra:
        return
    bundle["filter_complex"] = _join_filter_complex_segments(fc, extra)
    bundle["vf"] = None
    bundle["vf_aux_inputs"] = vf_aux
    bundle["filter_complex_out_label"] = cur


def hook_cfg_has_resolved_media_overlay(cfg_h: dict[str, Any], root: Path) -> bool:
    """本条 hook 配置是否在项目根下解析到**图或视频**叠层素材（与 ``append_scene_hooks_to_visual_bundle`` 媒体分支一致）。"""
    if not isinstance(cfg_h, dict):
        return False
    root = Path(root).resolve()
    vkey = _hook_cfg_video_rel(cfg_h)
    ikey = _hook_cfg_image_rel(cfg_h)
    if vkey:
        vp = (root / vkey).resolve()
        if vp.is_file() and not is_image_file(vp):
            return True
    if ikey:
        ip = (root / ikey).resolve()
        if ip.is_file() and is_image_file(ip):
            return True
    return False


def append_scene_hooks_to_visual_bundle(
    bundle: dict[str, Any],
    scene: dict,
    duration: float,
    width: int,
    height: int,
    work: Path,
    scene_idx: int,
    root: Path,
    canvas_fps: int = 30,
    *,
    hook_phase: str = "all",
) -> None:
    """叠钩子素材/文本：图/视频 overlay 与 drawtext 均在**热词 text 之下**（先钩子后热词，由 ``build_scene_visual_vf`` 顺序保证）。

    ``hook_phase``：``all`` 为默认；``media`` 仅图/视频；``drawtext`` 仅文案 drawtext（供 narration_pip 分阶段）。
    分阶段时 ``drawtext`` 阶段**不再**用钩内正文兜底叠字：若本条已有图/视频叠层，仅当配置里显式写了 ``text`` 才 drawtext（与「媒体钩以素材为准」一致）。
    """
    plan = scene.get("_hook_overlay_plan") or []
    if not plan:
        bundle.setdefault("filter_complex_out_label", "outfc")
        return
    root = Path(root).resolve()

    def _cfg_needs_extra_input(cfg_h: dict[str, Any]) -> bool:
        vkey = _hook_cfg_video_rel(cfg_h)
        ikey = _hook_cfg_image_rel(cfg_h)
        if vkey:
            vp = (root / vkey).resolve()
            if vp.is_file() and not is_image_file(vp):
                return True
        if ikey:
            ip = (root / ikey).resolve()
            if ip.is_file() and is_image_file(ip):
                return True
        return False

    need_aux = False
    for hk in plan:
        ch = hk.get("cfg")
        if isinstance(ch, dict) and _cfg_needs_extra_input(ch):
            need_aux = True
            break

    ff = find_font_file()
    vf_aux = list(bundle.get("vf_aux_inputs") or [])
    next_in = 1 + len(vf_aux)
    _bootstrap_filter_complex_from_vf_line(bundle)
    fc = bundle.get("filter_complex")
    vf_line = bundle.get("vf")
    cur = str(bundle.get("filter_complex_out_label") or "outfc").strip() or "outfc"
    extra_parts: list[str] = []
    vf_draw_parts: list[str] = []

    for j, hk in enumerate(plan):
        st = float(hk["start"])
        en = float(hk["end"])
        en = min(float(duration), en)
        if en <= st + 1e-3:
            continue
        cfg_h = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        if hk.get("_hook_span_continuation") and hook_phase == "drawtext":
            continue
        inner = str(hk.get("inner", ""))
        _has_media = hook_cfg_has_resolved_media_overlay(cfg_h, root)
        if hook_phase == "drawtext" and _has_media:
            disp = str(cfg_h.get("text", "")).strip()
        else:
            disp = str(cfg_h.get("text", inner)).strip()
        vkey = _hook_cfg_video_rel(cfg_h)
        ikey = _hook_cfg_image_rel(cfg_h)
        vid_p = (root / vkey).resolve() if vkey else None
        img_p = (root / ikey).resolve() if ikey else None
        enable = f"between(t\\,{st:.3f}\\,{en:.3f})"
        win_dur = max(0.12, en - st)
        _hk_fill = _hook_media_fill_canvas(cfg_h)
        _hk_stack_dep = hook_overlay_stack_depth(plan, j, st, float(duration), root)
        _hk_stack_dy = hook_stack_vertical_shift_px(_hk_stack_dep, int(height), cfg_h)
        # 全幅铺底须贴 (0,0)；与前序钩时间重叠时默认垂直错位会下移/上移叠层，露出下层全幅视频。
        if _hk_fill:
            _hk_stack_dy = 0.0
        do_media = hook_phase in ("all", "media")
        do_drawtext = hook_phase in ("all", "drawtext")

        if do_media and vid_p is not None and vid_p.is_file() and not is_image_file(vid_p):
            vf_aux.append({"path": str(vid_p.resolve()), "mode": "stream_loop"})
            vin = next_in
            next_in += 1
            scaled = f"hk{scene_idx}_{j}vs"
            vf_scale = _hook_overlay_media_scale_filters(cfg_h, width, height)
            _hk_spd = _resolve_hook_media_playback_speed(cfg_h)
            _hk_pre = _hotword_overlay_video_speed_prefix(
                vid_p, True, _hk_spd, canvas_fps
            )
            _hk_mot = resolve_hook_motion_from_cfg(cfg_h)
            _hk_msfx = hook_media_chain_suffix(
                st, en, win_dur, _hk_mot, fill_canvas=_hk_fill
            )
            _hk_ox, _hk_oy = hook_media_overlay_xy(
                st, en, win_dur, _hk_mot, fill_canvas=_hk_fill
            )
            if _hk_stack_dy:
                _hk_oy = hook_expr_add_py_offset(_hk_oy, _hk_stack_dy)
            _src_trim = 0.0
            try:
                _src_trim = max(0.0, float(hk.get("_hook_span_source_trim_start", 0.0)))
            except (TypeError, ValueError):
                pass
            # 叠层轨须对齐主时间轴：否则从 t=0 起播，到 enable 窗口 [st,en] 时已错帧/已过片，看起来像卡住不播
            _vchain = (
                f"[{vin}:v]{_hk_pre}trim=start={_src_trim:.4f}:duration={win_dur:.4f},setpts=PTS-STARTPTS,"
                f"setpts=PTS+{st:.6f}/TB,{vf_scale}"
            )
            if _hk_msfx:
                _vchain += f",{_hk_msfx}"
            extra_parts.append(f"{_vchain}[{scaled}]")
            nxt = f"hk{scene_idx}_{j}out"
            # 禁止 shortest=1：叠层轨经 trim 后比主轨短，会整条输出被截到叠层时长，成片在钩子处「突然结束」
            extra_parts.append(
                f"[{cur}][{scaled}]overlay=x={_hk_ox}:y={_hk_oy}:format=auto:shortest=0:enable='{enable}'[{nxt}]"
            )
            cur = nxt
            continue

        if do_media and img_p is not None and img_p.is_file() and is_image_file(img_p):
            vf_aux.append({"path": str(img_p.resolve()), "mode": "loop1"})
            iin = next_in
            next_in += 1
            scaled = f"hk{scene_idx}_{j}is"
            nxt = f"hk{scene_idx}_{j}out"
            vf_scale = _hook_overlay_media_scale_filters(cfg_h, width, height)
            _hk_mot = resolve_hook_motion_from_cfg(cfg_h)
            _hk_msfx = hook_media_chain_suffix(
                st, en, win_dur, _hk_mot, fill_canvas=_hk_fill
            )
            _hk_ox, _hk_oy = hook_media_overlay_xy(
                st, en, win_dur, _hk_mot, fill_canvas=_hk_fill
            )
            if _hk_stack_dy:
                _hk_oy = hook_expr_add_py_offset(_hk_oy, _hk_stack_dy)
            _ichain = f"[{iin}:v]{vf_scale},setpts=PTS+{st:.6f}/TB"
            if _hk_msfx:
                _ichain += f",{_hk_msfx}"
            extra_parts.append(f"{_ichain}[{scaled}]")
            extra_parts.append(
                f"[{cur}][{scaled}]overlay=x={_hk_ox}:y={_hk_oy}:format=auto:shortest=0:enable='{enable}'[{nxt}]"
            )
            cur = nxt
            continue

        if not do_drawtext or not disp:
            continue
        lr_pk = normalize_hook_lr_layout_preset(cfg_h.get("hook_lr_layout_preset"))
        lr_layers = (
            build_lr_layout_layers(
                lr_pk, disp, cfg_h, canvas_h=int(height), canvas_w=int(width)
            )
            if lr_pk
            else []
        )
        draw_layers: list[dict[str, Any]] = []
        if lr_layers:
            draw_layers = lr_layers
        else:
            draw_layers = [
                {
                    "text": disp,
                    "x": str(cfg_h.get("x", "(w-text_w)/2")).strip()
                    or "(w-text_w)/2",
                    "y": str(cfg_h.get("y", "(h-text_h)*0.62")).strip()
                    or "(h-text_h)*0.62",
                    "font_size": int(
                        cfg_h.get("font_size", max(36, min(64, int(height * 0.07))))
                    ),
                    "font_color": str(cfg_h.get("font_color", "white")).strip()
                    or "white",
                    "border_w": int(cfg_h.get("border_w", 2)),
                    "box": _hook_drawtext_use_box(cfg_h),
                }
            ]
        font_piece = _hook_drawtext_font_piece(cfg_h, ff)
        _hk_mot = resolve_hook_motion_from_cfg(cfg_h)
        for li, layer in enumerate(draw_layers):
            layer_text = str(layer.get("text", "")).strip()
            if not layer_text:
                continue
            tpath = work / f"_hook_text_{scene_idx:03d}_{j:02d}_{li:02d}.txt"
            tpath.write_text(layer_text, encoding="utf-8")
            esc_tf = ffmpeg_escape_path(tpath.resolve())
            fs = int(layer.get("font_size", max(36, min(64, int(height * 0.07)))))
            yexpr = str(layer.get("y", "(h-text_h)*0.62")).strip() or "(h-text_h)*0.62"
            xexpr = str(layer.get("x", "(w-text_w)/2")).strip() or "(w-text_w)/2"
            fcol = str(layer.get("font_color", "white")).strip() or "white"
            bw = int(layer.get("border_w", 2))
            use_box = bool(layer.get("box")) or (
                not lr_layers and _hook_drawtext_use_box(cfg_h)
            )
            box_part = ""
            if use_box:
                bcol = str(cfg_h.get("boxcolor", "black@0.45")).strip() or "black@0.45"
                bbw = int(cfg_h.get("boxborderw", 10))
                box_part = f"box=1:boxcolor={bcol}:boxborderw={bbw}:"
            _hk_al, _hk_xe, _hk_ye = hook_drawtext_motion(
                st, en, win_dur, _hk_mot, yexpr, xexpr
            )
            if _hk_stack_dy:
                _hk_ye = hook_expr_add_py_offset(_hk_ye, _hk_stack_dy)
            dt = (
                f"drawtext=textfile='{esc_tf}'{font_piece}:fontsize={fs}:fontcolor={fcol}:borderw={bw}:"
                f"{box_part}x={_hk_xe}:y={_hk_ye}:enable='{enable}'"
            )
            if _hk_al is not None:
                dt += f":alpha='{_hk_al}'"
            if fc:
                nxt = f"hk{scene_idx}_{j}dt{li:02d}"
                extra_parts.append(f"[{cur}]{dt}[{nxt}]")
                cur = nxt
            else:
                vf_draw_parts.append(dt)

    if extra_parts:
        bundle["filter_complex"] = _join_filter_complex_segments(fc, extra_parts)
        bundle["vf"] = None
        bundle["vf_aux_inputs"] = vf_aux
        bundle["filter_complex_out_label"] = cur
    elif fc is not None:
        bundle["filter_complex"] = fc
        bundle["vf_aux_inputs"] = vf_aux
        bundle["filter_complex_out_label"] = cur
    elif vf_draw_parts:
        v0 = str(vf_line or "")
        for p in vf_draw_parts:
            v0 = f"{v0},{p}" if v0 else p
        bundle["vf"] = v0
        bundle["vf_aux_inputs"] = vf_aux
    elif vf_line is not None:
        bundle["vf"] = vf_line
        bundle["vf_aux_inputs"] = vf_aux

    bundle.setdefault(
        "filter_complex_out_label", bundle.get("filter_complex_out_label") or "outfc"
    )


def merge_root_scene_title_defaults_into_scenes(cfg: dict, scenes: list[dict]) -> None:
    """根级 `scene_title_defaults`（或旧名 `overlay_text_defaults`）并入各镜 `scene_title`；分镜覆盖根级。

    若某镜仍只使用旧键 `overlay_text`，则对该键合并以保持旧稿兼容。
    """
    root = cfg.get("scene_title_defaults")
    if not isinstance(root, dict):
        root = cfg.get("overlay_text_defaults")
    if not isinstance(root, dict) or not root:
        return
    for sc in scenes:
        if not isinstance(sc, dict):
            continue
        key: str | None = None
        if isinstance(sc.get("scene_title"), dict):
            key = "scene_title"
        elif isinstance(sc.get("overlay_text"), dict):
            key = "overlay_text"
        if not key:
            continue
        cur = sc[key]
        if not isinstance(cur, dict):
            continue
        sc[key] = {**root, **cur}


def merge_hotword_item(scene: dict, item: dict) -> dict:
    """分镜级 hotwords_defaults（或 hotword_defaults）与单条热词浅合并，后者覆盖。"""
    base = scene.get("hotwords_defaults")
    if not isinstance(base, dict):
        base = scene.get("hotword_defaults")
    if not isinstance(base, dict):
        base = {}
    return {**base, **item}


def _hotword_project_root(scene: dict) -> Path:
    r = scene.get("_pipeline_root")
    try:
        return Path(r).resolve() if r else Path.cwd()
    except (OSError, TypeError, ValueError):
        return Path.cwd()


def hotword_item_declares_media(item: dict) -> bool:
    """热词是否带有素材路径：请使用 `media`；`image` / `video` 仅为旧稿兼容别名；`media_group` 为一组路径。"""
    if any(str(item.get(k, "") or "").strip() for k in ("media", "image", "video")):
        return True
    mg = item.get("media_group")
    return isinstance(mg, list) and any(str(x or "").strip() for x in mg)


def hotword_is_text_only_emphasis(item: dict) -> bool:
    """纯文案热词：仅参与口播时间线与字幕内高亮，不叠 drawtext、不播热词音效。"""
    if not str(item.get("text", "") or "").strip():
        return False
    return not hotword_item_declares_media(item)


def hotword_media_row_is_center(item: dict) -> bool:
    """无 `text` 的素材热词是否走**画中**（与左列纸条堆叠分离）。

    - 新稿：只写 `media` 路径时默认画中；可写 `media_placement`: ``center`` | ``left_stack`` 覆盖。
    - 旧稿：仅写 `image` / `video`（未写 `media`）时视为左列小图，与当前默认一致。
    """
    if str(item.get("text", "")).strip():
        return False
    mg = item.get("media_group")
    if isinstance(mg, list) and any(str(x or "").strip() for x in mg):
        pl = str(item.get("media_placement", "") or "").strip().lower()
        if pl in ("left_stack", "left", "stack"):
            return False
        return True
    med = str(item.get("media", "") or "").strip()
    img = str(item.get("image", "") or "").strip()
    vid = str(item.get("video", "") or "").strip()
    if not med and not img and not vid:
        return False
    pl = str(item.get("media_placement", "") or "").strip().lower()
    if pl in ("left_stack", "left", "stack"):
        return False
    if pl in ("center", "middle", "fullscreen"):
        return True
    if med:
        return True
    return False


def hotword_center_media_fill_canvas(item: dict, defaults: dict) -> bool:
    """仅画中 center media：是否铺满画布（cover）。默认 true；false 时为小框居中（旧行为）。"""
    v = item.get("media_fill_canvas")
    if v is None:
        v = defaults.get("media_fill_canvas")
    if v is None:
        return True
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("0", "false", "no", "off"):
            return False
        if s in ("1", "true", "yes", "on"):
            return True
    return bool(v)


def hotword_is_center_timeline_media(_scene: dict, item: dict) -> bool:
    """画中、无 text、仅 media（含 ``media_fill_canvas`` 全幅与小框）。重复 ``subtitle_match`` 时按口播第 N 次出现对齐；带 ``text`` 的热词仍为 1。"""
    if str(item.get("text", "")).strip():
        return False
    if not hotword_item_declares_media(item):
        return False
    return hotword_media_row_is_center(item)


def _hotword_subtitle_match_norm_for_occurrence(item: dict) -> str:
    return normalize_hotword_match_text(
        str(item.get("subtitle_match", item.get("text", ""))).strip()
    )


def count_prior_center_timeline_media_same_subtitle_match(
    scene: dict, raw_idx: int, match_key: str
) -> int:
    """同一分镜 hotwords 数组中，在 raw_idx 之前、同为画中 timeline media（无 text、center）且 subtitle_match 规范化后相同的条数。"""
    if not match_key:
        return 0
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return 0
    n = 0
    for j in range(max(0, int(raw_idx))):
        ri = raw[j]
        if not isinstance(ri, dict):
            continue
        mj = merge_hotword_item(scene, ri)
        if not hotword_is_center_timeline_media(scene, mj):
            continue
        if _hotword_subtitle_match_norm_for_occurrence(mj) == match_key:
            n += 1
    return n


def resolve_hotword_match_occurrence(
    scene: dict, item: dict, hotword_raw_index: int | None
) -> int:
    """口播短语第几次出现（1 起）。显式 ``subtitle_match_occurrence`` / ``match_occurrence`` 优先；
    **画中仅 media**（全幅与小框）在重复 subtitle_match 时自动按口播序递增；带 ``text`` 的热词固定为 1。"""
    ex = item.get("subtitle_match_occurrence", item.get("match_occurrence"))
    if ex is not None:
        try:
            return max(1, int(ex))
        except (TypeError, ValueError):
            pass
    if hotword_raw_index is None:
        return 1
    if not hotword_is_center_timeline_media(scene, item):
        return 1
    mk = _hotword_subtitle_match_norm_for_occurrence(item)
    return 1 + count_prior_center_timeline_media_same_subtitle_match(
        scene, hotword_raw_index, mk
    )


def _media_group_any_subitem_subtitle_match(item: dict) -> bool:
    """父级未写 ``subtitle_match`` 时，子项对象上可单独写 ``subtitle_match`` 以参与口播时间线。"""
    mg = item.get("media_group")
    if not isinstance(mg, list):
        return False
    for el in mg:
        if isinstance(el, dict) and str(el.get("subtitle_match", "")).strip():
            return True
    return False


def hotword_entry_participates_timeline(scene: dict, item: dict) -> bool:
    """是否有可参与时间轴的内容：有 text，或 media（及旧别名 image/video）+ subtitle_match；
    ``media_group`` 亦可在仅子项写 ``subtitle_match`` 时参与。"""
    if str(item.get("text", "")).strip():
        return True
    if not hotword_item_declares_media(item):
        return False
    if bool(str(item.get("subtitle_match", "")).strip()):
        return True
    return _media_group_any_subitem_subtitle_match(item)


def resolve_hotword_media_abs(scene: dict, merged: dict, *, scene_idx: int) -> tuple[Path, bool]:
    """
    解析热词素材路径（请优先写 `media`；`image` / `video` 三选一兼容旧稿），返回 (绝对路径, 是否视频)。
    未声明任何媒体则抛出；路径不存在或类型不支持则抛出。
    """
    root = _hotword_project_root(scene)
    img = str(merged.get("image", "")).strip()
    vid = str(merged.get("video", "")).strip()
    med = str(merged.get("media", "")).strip()
    n = int(bool(img)) + int(bool(vid)) + int(bool(med))
    if n == 0:
        raise SystemExit(f"场景 {scene_idx}: 热词未写 text 时须指定 media（图或视频路径）")
    if n > 1:
        raise SystemExit(f"场景 {scene_idx}: 热词 media / image / video 只能指定其一（请只使用 media）")
    rel = img or vid or med
    p = (root / rel).resolve()
    if not p.is_file():
        raise SystemExit(f"场景 {scene_idx}: 热词媒体文件不存在 {p}")
    validate_media_file(p, scene_idx)
    ext = p.suffix.lower()
    is_video = ext in _SUPPORTED_VIDEO_EXTS
    if img and is_video:
        raise SystemExit(
            f"场景 {scene_idx}: 热词 image= 应为图片文件（当前扩展名为视频）"
        )
    if vid and not is_video:
        raise SystemExit(f"场景 {scene_idx}: 热词 video= 应为视频文件")
    return (p, is_video)


def _hotword_merged_without_media_group_viewport(parent: dict) -> dict:
    """父级热词上的整组外框/描边键不作用于 ``media_group``；单格尺寸只来自 hotwords_defaults 或 ``media_group`` 子项。"""
    drop = {
        "center_media_max_w_px",
        "center_media_max_h_px",
        "media_debug_frame",
        "media_group",
    }
    return {k: v for k, v in parent.items() if k not in drop}


def _resolve_hotword_media_playback_speed(
    merged: dict, hd0: dict, raw_item: dict | None
) -> float:
    """热词叠层视频倍速：单条 / defaults 可写 ``media_playback_speed`` 或 ``playback_speed``（与 background 一致）。"""
    raw_item = raw_item if isinstance(raw_item, dict) else {}
    raw_sp = None
    for d in (raw_item, merged, hd0):
        if not isinstance(d, dict):
            continue
        if "media_playback_speed" in d:
            raw_sp = d.get("media_playback_speed")
            break
        if "playback_speed" in d:
            raw_sp = d.get("playback_speed")
            break
    if raw_sp is None:
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    try:
        spd = float(raw_sp)
    except (TypeError, ValueError):
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    if not math.isfinite(spd) or spd <= 0:
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    return max(0.05, min(20.0, spd))


def _resolve_hook_media_playback_speed(cfg_h: dict) -> float:
    """钩子叠层视频：``media_playback_speed`` / ``playback_speed``（仅 ``cfg_h`` 本条，无 defaults 合并）。"""
    if not isinstance(cfg_h, dict):
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    raw_sp = cfg_h.get("media_playback_speed", cfg_h.get("playback_speed"))
    if raw_sp is None:
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    try:
        spd = float(raw_sp)
    except (TypeError, ValueError):
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    if not math.isfinite(spd) or spd <= 0:
        return DEFAULT_MEDIA_PLAYBACK_SPEED
    return max(0.05, min(20.0, spd))


def _hotword_overlay_video_speed_prefix(
    media_path: Path,
    is_video: bool,
    media_playback_speed: float,
    canvas_fps: int,
) -> str:
    """插在 ``[i:v]`` 与 ``scale`` 之间；非视频或 1.0 倍速返回空串（与根级底视频 ``setpts`` 倍速思路一致）。"""
    if not is_video:
        return ""
    spd = float(media_playback_speed)
    if not math.isfinite(spd) or spd <= 0:
        spd = DEFAULT_MEDIA_PLAYBACK_SPEED
    spd = max(0.05, min(20.0, spd))
    if abs(spd - DEFAULT_MEDIA_PLAYBACK_SPEED) <= 1e-9:
        return ""
    parts: list[str] = []
    src_fr = ffprobe_video_r_frame_rate(media_path)
    fi_canvas = max(1, int(canvas_fps))
    if src_fr is not None and src_fr > 1e-3:
        norm_fps = min(float(fi_canvas), max(1.0, float(src_fr)))
        parts.append(f"fps={norm_fps:g}:round=near")
    parts.append(f"setpts=PTS/{spd}")
    return ",".join(parts) + ","


def resolve_hotword_media_group_entries(
    scene: dict,
    merged: dict,
    *,
    scene_idx: int,
    canvas_h: int,
    hd0: dict,
) -> list[dict]:
    """解析 ``media_group`` 为逐格配置。元素为字符串路径，或含 ``path``/``media`` 与可选 ``center_media_max_*``、``media_debug_frame`` 的对象。与 ``media`` / ``image`` / ``video`` 互斥。"""
    if any(str(merged.get(k, "") or "").strip() for k in ("media", "image", "video")):
        raise SystemExit(
            f"场景 {scene_idx}: 使用 media_group 时不要同时写 media / image / video"
        )
    raw = merged.get("media_group")
    if not isinstance(raw, list):
        raise SystemExit(f"场景 {scene_idx}: media_group 须为非空数组")
    root = _hotword_project_root(scene)
    base = _hotword_merged_without_media_group_viewport(merged)
    slots: list[tuple[str, dict]] = []
    for el in raw:
        if isinstance(el, str) and str(el).strip():
            slots.append(("str", {"rel": str(el).strip()}))
        elif isinstance(el, dict):
            rel = str(
                el.get("media")
                or el.get("path")
                or el.get("image")
                or el.get("video")
                or ""
            ).strip()
            if not rel:
                raise SystemExit(
                    f"场景 {scene_idx}: media_group 对象项须含 path / media / image / video 之一"
                )
            slots.append(("obj", {**el, "_rel": rel}))
        else:
            continue
    if not slots:
        raise SystemExit(f"场景 {scene_idx}: media_group 至少包含一个有效项")
    n = len(slots)
    bw, bh = _resolve_hotword_center_media_max_wh(scene, canvas_h, base)
    out: list[dict] = []
    for kind, data in slots:
        if kind == "str":
            cw, ch = (max(32, bw // n), bh) if n > 1 else (bw, bh)
            sub = dict(base)
            rel = data["rel"]
        else:
            rel = str(data.pop("_rel", "")).strip()
            sub = {**base, **data}
            cw, ch = _resolve_hotword_center_media_max_wh(scene, canvas_h, sub)
        p = (root / rel).resolve()
        if not p.is_file():
            raise SystemExit(f"场景 {scene_idx}: media_group 文件不存在 {p}")
        validate_media_file(p, scene_idx)
        ext = p.suffix.lower()
        is_video = ext in _SUPPORTED_VIDEO_EXTS
        dbg = _hotword_config_bool(sub, hd0, "media_debug_frame", False)
        sub_sm = (
            str(sub.get("subtitle_match", "")).strip() if kind == "obj" else ""
        )
        spd = _resolve_hotword_media_playback_speed(
            sub, hd0, data if kind == "obj" else None
        )
        out.append(
            {
                "path": p,
                "is_video": is_video,
                "cell_w": int(cw),
                "cell_h": int(ch),
                "debug_frame": dbg,
                "subtitle_match": sub_sm,
                "media_playback_speed": spd,
            }
        )
    return out


def _synthetic_timing_item_for_media_group_cell(merged: dict, ent: dict) -> dict:
    """子项口播对齐：伪热词项供 ``resolve_hotword_window`` / ``resolve_hotword_match_occurrence`` 使用。"""
    p = ent.get("path")
    rel = str(p) if p is not None else ""
    synthetic = {**merged}
    synthetic["media_group"] = None
    synthetic["text"] = ""
    synthetic["media"] = rel
    synthetic["subtitle_match"] = str(ent.get("subtitle_match", "")).strip()
    for k in (
        "subtitle_match_occurrence",
        "match_occurrence",
        "timing_mode",
        "offset_sec",
        "sync_to_subtitle",
        "t_in_sec",
        "t_sec",
        "t_out_sec",
        "end_sec",
        "duration_sec",
        "restrict_to_body_after_title",
        "allow_during_title_intro",
        "allow_during_intro",
    ):
        if k in ent:
            synthetic[k] = ent[k]
    return synthetic


def _match_occurrence_for_media_group_cell(
    scene: dict,
    merged: dict,
    group_entries: list[dict],
    cell_index: int,
    ent: dict,
    hotword_raw_index: int,
) -> int:
    """同组内更晚出现的相同 ``subtitle_match`` 计为下一次口播出现。"""
    ex = ent.get("subtitle_match_occurrence", ent.get("match_occurrence"))
    if ex is not None:
        try:
            return max(1, int(ex))
        except (TypeError, ValueError):
            pass
    ti = _synthetic_timing_item_for_media_group_cell(merged, ent)
    mk = _hotword_subtitle_match_norm_for_occurrence(ti)
    prior = count_prior_center_timeline_media_same_subtitle_match(
        scene, hotword_raw_index, mk
    )
    for k in range(cell_index):
        oth = _synthetic_timing_item_for_media_group_cell(merged, group_entries[k])
        if _hotword_subtitle_match_norm_for_occurrence(oth) == mk and str(
            group_entries[k].get("subtitle_match", "")
        ).strip():
            prior += 1
    return 1 + prior


def _resolve_media_group_cell_time_window(
    *,
    scene: dict,
    merged: dict,
    group_entries: list[dict],
    cell_index: int,
    ent: dict,
    duration: float,
    hotword_raw_index: int,
    body_fallback: tuple[float, float],
) -> tuple[float, float]:
    """单格时间窗；无 ``subtitle_match`` 时用正文口播窗兜底。"""
    sm = str(ent.get("subtitle_match", "")).strip()
    if sm:
        ti = _synthetic_timing_item_for_media_group_cell(merged, ent)
        mo = _match_occurrence_for_media_group_cell(
            scene, merged, group_entries, cell_index, ent, hotword_raw_index
        )
        ti["subtitle_match_occurrence"] = mo
        ti["match_occurrence"] = mo
        return resolve_hotword_window(
            ti, scene, duration, hotword_raw_index=hotword_raw_index
        )
    bf0, bf1 = body_fallback
    return float(bf0), float(bf1)


def hotword_paper_slip_enabled(item: dict) -> bool:
    """小纸条 / 便利贴风格：彩色底框 + 墨色字 + 字影（FFmpeg drawtext box + shadow）。

    注：不少发行版（含部分 Homebrew ffmpeg-full）的 drawtext **无** `angle` 选项，故不在滤镜链里写旋转；
    `paper_angle_deg` / `paper_rotation_deg_max` 仍写入配置供日后叠加方案或人工参考。
    """
    if bool(item.get("paper_slip", False)):
        return True
    st = str(item.get("box_style", "")).strip().lower()
    return st in ("paper_slip", "paper", "sticky")


def hotword_persist_until_scene_end(item: dict) -> bool:
    """热词是否从出现时刻一直显示到本分镜结束（FFmpeg drawtext enable 的 end = 分镜时长）。"""
    if "persist_until_scene_end" in item:
        return bool(item["persist_until_scene_end"])
    # 纸条「贴住」：未写 persist 时默认保留到镜尾；普通花字仍默认随口播窗结束
    return hotword_paper_slip_enabled(item)


def finalize_hotword_paper_fields(item: dict, scene_idx: int, ord_idx: int) -> dict:
    """
    未开 randomize_visual 时仍可为 paper_slip 补全 boxcolor、paper_angle_deg；
    与 apply_hotword_style_random 使用同一随机种子，便于与 randomize 行为一致。
    """
    import random

    if not hotword_paper_slip_enabled(item):
        return item
    out = dict(item)
    rng = random.Random(scene_idx * 10007 + ord_idx * 9973)
    palette = item.get("random_palette")
    if not isinstance(palette, list) or not palette:
        palette = [
            "#FFFFFF",
            "#FFE066",
            "#B8E0FF",
            "#FFD580",
            "#A8E6CF",
            "#FFB3BA",
            "#E0C8FF",
            "#C9F0FF",
            "#FFF1A6",
            "#FFCCBC",
        ]
    paper_palette = [
        str(p).strip()
        for p in palette
        if str(p).strip().upper() not in ("#FFFFFF", "#FFF", "WHITE")
    ]
    if not paper_palette:
        paper_palette = [str(p).strip() for p in palette if str(p).strip()]
    if not str(out.get("boxcolor", "")).strip():
        out["boxcolor"] = (rng.choice(paper_palette) if paper_palette else "#FFF1A6")
    if out.get("paper_angle_deg") is None:
        ro_max = float(item.get("paper_rotation_deg_max", 12))
        out["paper_angle_deg"] = rng.uniform(-ro_max, ro_max)
    return out


def hotword_spider_sep_scale(scene: dict) -> float:
    """纸条模式略增大 spider_web 中心距，减少叠字。"""
    hw_def = scene.get("hotwords_defaults")
    if not isinstance(hw_def, dict):
        hw_def = scene.get("hotword_defaults")
    if not isinstance(hw_def, dict):
        hw_def = {}
    base = float(hw_def.get("spider_min_sep_scale", 1.0))
    if hotword_paper_slip_enabled(hw_def):
        paper = float(hw_def.get("paper_spider_min_sep_scale", 1.32))
        return max(base, paper)
    return max(0.5, base)


def resolve_paper_boxborderw_str(item: dict, canvas_h: int) -> str:
    """
    纸条四边留白（drawtext boxborderw）：单值或 top|right|bottom|left，按画布相对 720p 缩放。
    """
    ch = max(360, min(int(canvas_h), 4320))
    scale = float(ch) / 720.0
    raw = item.get("paper_boxborderw")
    if isinstance(raw, str) and raw.strip():
        s = raw.strip()
        if "|" in s:
            parts = [p.strip() for p in s.split("|")]
            if len(parts) == 4:
                try:
                    vals = [max(0, int(round(float(p) * scale))) for p in parts]
                    return f"{vals[0]}|{vals[1]}|{vals[2]}|{vals[3]}"
                except ValueError:
                    pass
        try:
            u = max(1, int(round(float(s) * scale)))
            return f"{u}|{u}|{u}|{u}"
        except ValueError:
            pass
    if isinstance(raw, (int, float)) and float(raw) > 0:
        u = max(1, int(round(float(raw) * scale)))
        return f"{u}|{u}|{u}|{u}"
    pt = max(12, int(round(18 * scale)))
    pr = max(14, int(round(24 * scale)))
    pb = max(12, int(round(18 * scale)))
    pl = max(14, int(round(24 * scale)))
    return f"{pt}|{pr}|{pb}|{pl}"


def hotword_paper_corner_radius_px(item: dict, canvas_h: int) -> int:
    """圆角 PNG 半径（像素，相对 720p 高度缩放）；0 表示沿用 drawtext 直角底框。"""
    ch = max(360, min(int(canvas_h), 4320))
    scale = float(ch) / 720.0
    v = item.get("paper_corner_radius_px")
    if v is None:
        return max(6, int(round(14 * scale)))
    try:
        return max(0, int(round(float(v) * scale)))
    except (TypeError, ValueError):
        return max(6, int(round(14 * scale)))


def write_hotword_rounded_paper_png(
    path: Path,
    width: int,
    height: int,
    fill_hex: str,
    radius_px: int,
    fill_alpha: float = 1.0,
) -> bool:
    """RGBA 圆角矩形；失败返回 False（调用方回退直角 drawtext box）。

    fill_alpha: 底色不透明度 0~1（1 为完全不透明）。
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return False
    w = max(2, int(width))
    h = max(2, int(height))
    r = max(0, min(int(radius_px), min(w, h) // 2))
    fill_hex = str(fill_hex or "#FFF1A6").strip() or "#FFF1A6"
    try:
        fa = float(fill_alpha)
    except (TypeError, ValueError):
        fa = 1.0
    fa = min(1.0, max(0.0, fa))
    a_ch = int(round(255 * fa))
    if fill_hex.startswith("#") and len(fill_hex) == 7:
        rgba = (
            int(fill_hex[1:3], 16),
            int(fill_hex[3:5], 16),
            int(fill_hex[5:7], 16),
            a_ch,
        )
    else:
        rgba = (255, 241, 166, a_ch)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    if r <= 0:
        draw.rectangle((0, 0, w - 1, h - 1), fill=rgba)
    else:
        try:
            draw.rounded_rectangle((0, 0, w, h), radius=r, fill=rgba)
        except AttributeError:
            draw.rectangle((0, 0, w - 1, h - 1), fill=rgba)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        im.save(str(path), format="PNG")
        return path.is_file()
    except OSError:
        return False


def measure_hotword_text_bbox(
    font_path: Path | None, font_size: int, text: str
) -> tuple[int, int]:
    """用 Pillow 测字宽/字高，供圆角底图尺寸；失败则按字数估算。"""
    try:
        from PIL import ImageFont
    except ImportError:
        pass
    else:
        if font_path is not None and font_path.is_file():
            try:
                font = ImageFont.truetype(str(font_path), int(font_size))
                bbox = font.getbbox(text)
                tw = max(1, bbox[2] - bbox[0])
                th = max(1, bbox[3] - bbox[1])
                return tw, th
            except OSError:
                pass
    n = max(1, len(text.strip()))
    fs = max(1, int(font_size))
    return (max(1, int(n * fs * 0.96)), max(1, int(fs * 1.22)))


def hotword_layout_is_left_stack_center(item: dict) -> bool:
    return str(item.get("layout", "")).strip().lower() == "left_stack_center"


def resolve_hotword_paper_fill_alpha(item: dict) -> float:
    """
    纸条底色不透明度 0~1（与 FFmpeg color@alpha 一致）。

    默认 0.2：约 80% 透明（仅彩底变淡，文字仍由 drawtext 全不透明绘制）。
    可在 hotwords_defaults 中设 `paper_fill_alpha` 覆盖。
    """
    v = item.get("paper_fill_alpha")
    if v is None:
        v = item.get("paper_fill_opacity")
    if v is None:
        return 0.2
    try:
        return min(1.0, max(0.0, float(v)))
    except (TypeError, ValueError):
        return 0.2


def drawtext_expr_for_overlay(expr: str, tw: int, th: int) -> str:
    """
    Map drawtext x/y expressions to overlay filter eval.

    overlay(8) does not define text_w/text_h; drawtext uses w,h for the main
    video size while overlay uses main_w/main_h for the main and w,h for the
    overlay input — replace bare w/h accordingly.
    """
    s = str(expr)
    s = s.replace("text_h", str(int(th)))
    s = s.replace("text_w", str(int(tw)))
    s = re.sub(r"(?<![\w.])h(?![\w.])", "main_h", s)
    s = re.sub(r"(?<![\w.])w(?![\w.])", "main_w", s)
    return s


def parse_paper_pad_four(bbw_str: str) -> tuple[int, int, int, int]:
    parts = [p.strip() for p in str(bbw_str).split("|")]
    if len(parts) != 4:
        return (16, 20, 16, 20)
    out: list[int] = []
    for p in parts:
        try:
            out.append(max(0, int(p)))
        except ValueError:
            out.append(16)
    return (out[0], out[1], out[2], out[3])


def hotword_spider_offsets_no_overlap(
    n: int, scene_idx: int, canvas_h: int, min_sep_scale: float = 1.0,
) -> list[tuple[float, float]]:
    """
    热词「蜘蛛网 / 波纹」布局：以画面中心为锚，按口播顺序逐个外扩；
    用最小间距约束在二维上排点，减少花字框互相重叠（以词中心距离近似，不读取真实 text_w）。

    返回 n 个 (dx, dy) 像素偏移（相对画面中心），与 merge 后热词条数一致。
    """
    import math

    if n <= 0:
        return []
    ch = max(360, min(int(canvas_h), 4320))
    scale = float(ch) / 720.0
    # 标签约 3～5 个汉字 + 描边/底框时的安全中心距（随分辨率缩放）；纸条模式可再乘 min_sep_scale
    min_sep = 138.0 * scale * max(0.5, float(min_sep_scale))
    max_r = float(ch) * 0.40
    phi = 2.399963229728653322247231321
    seed = ((scene_idx % 13) * 0.513 + (scene_idx % 7) * 0.847 + (scene_idx % 5) * 0.31) % (
        2 * math.pi
    )

    def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    pts: list[tuple[float, float]] = []
    for i in range(n):
        if i == 0:
            pts.append((0.0, 0.0))
            continue
        r = max(min_sep * 0.82, 36.0 * scale)
        ang = seed + float(i - 1) * phi
        placed = False
        for _attempt in range(96):
            cx = r * math.cos(ang)
            cy = r * math.sin(ang)
            if r <= max_r and all(_dist((cx, cy), p) >= min_sep * 0.9 for p in pts):
                pts.append((cx, cy))
                placed = True
                break
            r += 12.5 * scale
            ang += phi * 0.26
        if not placed:
            r = min(max_r, min_sep * 0.95 + float(i) * 52.0 * scale)
            ang = seed + float(i) * (2.0 * math.pi / max(6, n))
            pts.append((r * math.cos(ang), r * math.sin(ang)))

    return pts


def apply_hotword_style_random(
    merged: dict,
    raw_item: dict,
    scene_idx: int,
    ord_idx: int,
    canvas_h: int,
) -> dict:
    """
    按 hotwords_defaults.randomize_visual 对字号/颜色做**确定性**伪随机（同 scene_idx + ord_idx 可复现）。
    默认会覆盖词级 font_size/font_color；词级设 style_locked: true 则保留原样。
    no_random_style: true（合并后）关闭本镜随机。
    """
    import random

    lay = str(merged.get("layout", "")).strip().lower()
    if lay in ("left_stack_center", "bottom_stack_center"):
        out = dict(merged)
        u = merged.get("uniform_font_size")
        if u is None:
            u = merged.get("font_size")
        if u is not None:
            try:
                out["font_size"] = int(u)
            except (TypeError, ValueError):
                out["font_size"] = max(42, min(96, int(canvas_h * 0.05)))
        elif bool(merged.get("randomize_visual", False)):
            mn = int(merged.get("random_font_size_min", max(38, int(canvas_h * 0.048))))
            mx = int(merged.get("random_font_size_max", min(56, int(canvas_h * 0.074))))
            if mn > mx:
                mn, mx = mx, mn
            out["font_size"] = (mn + mx) // 2
        else:
            out["font_size"] = int(
                merged.get("font_size", max(42, min(96, int(canvas_h * 0.05))))
            )
        if not bool(merged.get("randomize_visual", False)) or bool(
            merged.get("no_random_style", False)
        ):
            return out
        if bool(raw_item.get("style_locked", False)):
            return out
        rng = random.Random(scene_idx * 10007 + ord_idx * 9973)
        palette = merged.get("random_palette")
        if not isinstance(palette, list) or not palette:
            palette = [
                "#FFFFFF",
                "#FFE066",
                "#B8E0FF",
                "#FFD580",
                "#A8E6CF",
                "#FFB3BA",
                "#E0C8FF",
                "#C9F0FF",
                "#FFF1A6",
                "#FFCCBC",
            ]
        box_style = str(merged.get("box_style", "")).strip().lower()
        paper_slip = bool(merged.get("paper_slip", False)) or box_style in (
            "paper_slip",
            "paper",
            "sticky",
        )
        if paper_slip:
            paper_palette = [
                str(p).strip()
                for p in palette
                if str(p).strip().upper() not in ("#FFFFFF", "#FFF", "WHITE")
            ]
            if not paper_palette:
                paper_palette = list(palette)
            out["font_color"] = str(merged.get("ink_color", "#FFFFFF")).strip() or "#FFFFFF"
            out["boxcolor"] = str(rng.choice(paper_palette)).strip() or "#FFF1A6"
            ro_max = float(merged.get("paper_rotation_deg_max", 12))
            out["paper_angle_deg"] = rng.uniform(-ro_max, ro_max)
        else:
            out["font_color"] = str(rng.choice(palette)).strip() or "#FFFFFF"
        return out

    if not bool(merged.get("randomize_visual", False)):
        return merged
    if bool(merged.get("no_random_style", False)):
        return merged
    if bool(raw_item.get("style_locked", False)):
        return merged
    rng = random.Random(scene_idx * 10007 + ord_idx * 9973)
    palette = merged.get("random_palette")
    if not isinstance(palette, list) or not palette:
        palette = [
            "#FFFFFF",
            "#FFE066",
            "#B8E0FF",
            "#FFD580",
            "#A8E6CF",
            "#FFB3BA",
            "#E0C8FF",
            "#C9F0FF",
            "#FFF1A6",
            "#FFCCBC",
        ]
    mn = int(merged.get("random_font_size_min", max(38, int(canvas_h * 0.048))))
    mx = int(merged.get("random_font_size_max", min(56, int(canvas_h * 0.074))))
    if mn > mx:
        mn, mx = mx, mn
    out = dict(merged)
    out["font_size"] = rng.randint(mn, mx)
    box_style = str(merged.get("box_style", "")).strip().lower()
    paper_slip = bool(merged.get("paper_slip", False)) or box_style in ("paper_slip", "paper", "sticky")
    if paper_slip:
        paper_palette = [
            str(p).strip()
            for p in palette
            if str(p).strip().upper() not in ("#FFFFFF", "#FFF", "WHITE")
        ]
        if not paper_palette:
            paper_palette = list(palette)
        out["font_color"] = str(merged.get("ink_color", "#FFFFFF")).strip() or "#FFFFFF"
        out["boxcolor"] = str(rng.choice(paper_palette)).strip() or "#FFF1A6"
        ro_max = float(merged.get("paper_rotation_deg_max", 12))
        out["paper_angle_deg"] = rng.uniform(-ro_max, ro_max)
    else:
        out["font_color"] = str(rng.choice(palette)).strip() or "#FFFFFF"
    return out


def _find_hotword_span_in_normalized_text_once(
    norm_text: str, target_norm: str
) -> tuple[int, int] | None:
    """在一段规范化文本中定位热词的**首次**匹配（连续子串或左右两半）。"""
    if not norm_text or not target_norm:
        return None
    i = norm_text.find(target_norm)
    if i >= 0:
        return (i, i + len(target_norm))
    tn = len(target_norm)
    if tn < 2:
        return None
    for cut in range(1, tn):
        left = target_norm[:cut]
        right = target_norm[cut:]
        if not left or not right:
            continue
        i0 = norm_text.find(left)
        if i0 < 0:
            continue
        i1 = norm_text.find(right, i0 + len(left))
        if i1 >= 0:
            return (i0, i1 + len(right))
    return None


def find_hotword_span_in_normalized_text(
    norm_text: str, target_norm: str, occurrence: int = 1
) -> tuple[int, int] | None:
    """在规范化后的口播/字幕串中定位热词第 ``occurrence`` 次不重叠匹配（1 起）。"""
    if not norm_text or not target_norm:
        return None
    occ = max(1, int(occurrence))
    pos = 0
    last: tuple[int, int] | None = None
    for _ in range(occ):
        rest = norm_text[pos:]
        span_rel = _find_hotword_span_in_normalized_text_once(rest, target_norm)
        if span_rel is None:
            return None
        a = pos + span_rel[0]
        b = pos + span_rel[1]
        last = (a, b)
        pos = b
    return last


def hotword_body_timeline_window(scene: dict, duration: float) -> tuple[float, float]:
    """先读标题再读正文时：正文热词/比例回退应对齐到正文声部，而非从 t=0 起算整段分镜时长。"""
    intro_sec = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
    body_dur = float(scene.get("_body_narration_duration_sec", 0.0) or 0.0)
    if intro_sec > 1e-6:
        if body_dur > 1e-6:
            w = min(body_dur, max(0.0, float(duration) - intro_sec))
        else:
            w = max(0.12, float(duration) - intro_sec)
        return (intro_sec, max(w, 1e-6))
    return (0.0, max(float(duration), 1e-6))


def scene_hotwords_defaults_timing_mode(scene: dict) -> str:
    hd = scene.get("hotwords_defaults")
    if not isinstance(hd, dict):
        hd = scene.get("hotword_defaults")
    if not isinstance(hd, dict):
        hd = {}
    return str(hd.get("timing_mode", "spoken_text")).strip().lower() or "spoken_text"


def precompute_hotword_array_order_windows(scene: dict, duration: float) -> None:
    """
    当 hotwords_defaults.timing_mode 为 array_order / list_order / script_order 时，
    按 hotwords 数组顺序在正文时间窗内顺排各条显示区间（与口播中词出现顺序无关），
    写入 scene['_hotword_resolved_windows']：{ 数组下标 -> (start, end) }。
    各段目标时长为条目的 duration_sec；总和超过可用正文时长时按比例压缩。
    """
    base_tm = scene_hotwords_defaults_timing_mode(scene)
    if base_tm not in ("array_order", "list_order", "script_order"):
        scene.pop("_hotword_resolved_windows", None)
        return
    raw = scene.get("hotwords")
    if not isinstance(raw, list) or duration <= 1e-9:
        scene.pop("_hotword_resolved_windows", None)
        return
    entries: list[tuple[int, dict]] = []
    for idx, raw_item in enumerate(raw):
        if not isinstance(raw_item, dict):
            continue
        item = merge_hotword_item(scene, raw_item)
        if not hotword_entry_participates_timeline(scene, item):
            continue
        entries.append((idx, item))
    if not entries:
        scene.pop("_hotword_resolved_windows", None)
        return
    t_line, speech_w = hotword_body_timeline_window(scene, duration)
    span_end = min(float(duration), t_line + max(0.0, float(speech_w)))
    budget = max(0.0, span_end - t_line)
    ds = [max(0.12, float(it.get("duration_sec", 0.8))) for _, it in entries]
    ssum = float(sum(ds))
    if ssum <= 1e-12:
        scale = 1.0
    elif ssum > budget + 1e-9:
        scale = budget / ssum
    else:
        scale = 1.0
    resolved: dict[int, tuple[float, float]] = {}
    cursor = t_line
    for (idx, _item), d in zip(entries, ds):
        seg = max(0.08, float(d) * scale)
        start = max(0.0, min(float(duration), cursor))
        end = min(float(duration), start + seg)
        if end < start + 0.08:
            end = min(float(duration), start + 0.08)
        resolved[idx] = (float(start), float(end))
        cursor = end
    scene["_hotword_resolved_windows"] = resolved


def estimate_hotword_span_from_spoken(
    scene: dict,
    target: str,
    duration: float,
    *,
    match_occurrence: int = 1,
) -> tuple[float, float] | None:
    """与正文/字幕同一套时间基：在字幕行（或整段口播）内按「显示字」比例插值，得到短语起止时刻。

    ``match_occurrence``>1 时仅用整段口播串上的第 N 次匹配（画中仅 media、含全幅与小框，重复 subtitle_match 时），
    此时不走按行捷径，避免与第 1 次混窗。
    """
    target_norm = normalize_hotword_match_text(target)
    if not target_norm or duration <= 0:
        return None
    intro_sec = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
    mo = max(1, int(match_occurrence))
    # 已有按行切分的字幕时间轴时：热词应在「该行口播时间轴」内按词位置插值起止，与正文展示区间一致
    local_entries = scene.get("_subtitle_local_entries")
    if mo <= 1 and isinstance(local_entries, list) and local_entries:
        for entry in local_entries:
            et = normalize_hotword_match_text(str(entry.get("text", "")))
            if not et:
                continue
            span_et = find_hotword_span_in_normalized_text(et, target_norm, 1)
            if span_et is None:
                continue
            line_start = float(entry.get("start", 0.0))
            line_end = float(entry.get("end", line_start))
            # 标题先读时正文轴应整体平移；未平移的旧缓存会把正文行标在标题段内，跳过该行改用回退
            if intro_sec > 1e-6 and line_start < intro_sec - 1e-3:
                continue
            line_dur = max(0.0, line_end - line_start)
            idx, idx_end = span_et
            before_start = et[:idx]
            before_end = et[:idx_end]
            u_line = max(1e-6, subtitle_timing_units(et))
            u_start = subtitle_timing_units(before_start)
            u_end = subtitle_timing_units(before_end)
            t0 = line_start + line_dur * min(1.0, max(0.0, u_start / u_line))
            t1 = line_start + line_dur * min(1.0, max(0.0, u_end / u_line))
            if t1 < t0:
                t1 = t0 + 0.08
            return (t0, t1)
    spoken_text = str(scene.get("_spoken_text_for_timing", scene.get("text", ""))).strip()
    spoken_norm = normalize_hotword_match_text(spoken_text)
    if not spoken_norm:
        return None
    span_sp = find_hotword_span_in_normalized_text(spoken_norm, target_norm, mo)
    if span_sp is None:
        return None
    idx, idx_end = span_sp
    total_units = max(1.0, subtitle_timing_units(spoken_norm))
    u_start = subtitle_timing_units(spoken_norm[:idx])
    u_end = subtitle_timing_units(spoken_norm[:idx_end])
    t_line, speech_window = hotword_body_timeline_window(scene, duration)
    t0 = t_line + float(speech_window) * min(1.0, max(0.0, u_start / total_units))
    t1 = t_line + float(speech_window) * min(1.0, max(0.0, u_end / total_units))
    if t1 < t0:
        t1 = t0 + 0.08
    return (t0, t1)


def estimate_hotword_start_from_spoken(
    scene: dict,
    target: str,
    duration: float,
    *,
    match_occurrence: int = 1,
) -> float | None:
    span = estimate_hotword_span_from_spoken(
        scene, target, duration, match_occurrence=match_occurrence
    )
    return span[0] if span else None


def _hook_is_clear_before_hotwords_flag(cfg_h: dict) -> bool:
    """钩子 ``is_clear_before_hotwords``：叠入时截断此前时间线上仍在显示的热词窗。"""
    v = cfg_h.get("is_clear_before_hotwords")
    if v is True:
        return True
    if v is False or v is None:
        return False
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def cut_times_for_hook_clear_before_hotwords(scene: dict) -> list[float]:
    """来自 ``_hook_overlay_plan`` 的截断时刻（钩子叠层 ``start``，与口播时间轴一致）。"""
    plan = scene.get("_hook_overlay_plan")
    if not isinstance(plan, list):
        return []
    times: list[float] = []
    for w in plan:
        if not isinstance(w, dict):
            continue
        cfg = w.get("cfg")
        if not isinstance(cfg, dict):
            continue
        if not _hook_is_clear_before_hotwords_flag(cfg):
            continue
        try:
            t0 = float(w.get("start", 0.0))
        except (TypeError, ValueError):
            continue
        times.append(t0)
    return sorted(set(times))


def truncate_hotword_interval_at_hook_cuts(
    start: float,
    end: float,
    cut_times: list[float],
    duration: float,
) -> tuple[float, float]:
    """若 ``start`` 早于截断时刻 ``T``，将 ``end`` 压到不超过 ``T``（不在 T 之后再扩回最小窗）。"""
    if not cut_times:
        return start, end
    st = max(0.0, float(start))
    en = min(float(duration), float(end))
    for t in sorted(cut_times):
        if st < t - 1e-9:
            en = min(en, t)
    if en <= st + 1e-6:
        en = min(float(duration), st + 0.04)
    return st, min(en, float(duration))


def apply_hook_clear_before_to_hotword_window(
    scene: dict, duration: float, start: float, end: float
) -> tuple[float, float]:
    cuts = cut_times_for_hook_clear_before_hotwords(scene)
    if not cuts:
        return start, end
    return truncate_hotword_interval_at_hook_cuts(start, end, cuts, duration)


def apply_hook_clear_before_to_rows_and_center_specs(
    scene: dict, duration: float, rows: list[dict], center_specs: list[dict]
) -> None:
    """``media_group`` 逐格时间等不经过 ``resolve_hotword_window`` 的路径，在此统一截断。"""
    cuts = cut_times_for_hook_clear_before_hotwords(scene)
    if not cuts:
        return
    dur = float(duration)
    for r in rows:
        s, e = float(r["start"]), float(r["end"])
        ns, ne = truncate_hotword_interval_at_hook_cuts(s, e, cuts, dur)
        r["start"], r["end"] = ns, ne
    for spec in center_specs:
        s, e = float(spec["start"]), float(spec["end"])
        ns, ne = truncate_hotword_interval_at_hook_cuts(s, e, cuts, dur)
        spec["start"], spec["end"] = ns, ne
        mg = spec.get("media_group_entries") or []
        for ent in mg:
            if "cell_t0" not in ent or "cell_t1" not in ent:
                continue
            a, b = truncate_hotword_interval_at_hook_cuts(
                float(ent["cell_t0"]), float(ent["cell_t1"]), cuts, dur
            )
            ent["cell_t0"], ent["cell_t1"] = a, b
        if spec.get("media_group_per_cell_timeline") and mg:
            pairs = [
                (float(e["cell_t0"]), float(e["cell_t1"]))
                for e in mg
                if "cell_t0" in e and "cell_t1" in e
            ]
            if pairs:
                spec["start"] = min(a for a, _ in pairs)
                spec["end"] = max(b for _, b in pairs)


def resolve_hotword_window(
    item: dict,
    scene: dict,
    duration: float,
    *,
    hotword_raw_index: int | None = None,
) -> tuple[float, float]:
    rw = scene.get("_hotword_resolved_windows")
    if (
        isinstance(rw, dict)
        and hotword_raw_index is not None
        and int(hotword_raw_index) in rw
    ):
        start, end = rw[int(hotword_raw_index)]
        start = max(0.0, min(float(duration), float(start)))
        end = min(float(duration), max(start + 0.08, float(end)))
        intro_sec = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
        allow_intro = bool(
            item.get("allow_during_title_intro", item.get("allow_during_intro", False))
        )
        user_set_t_in = "t_in_sec" in item or "t_sec" in item
        restrict_body = bool(item.get("restrict_to_body_after_title", True))
        if (
            intro_sec > 1e-6
            and restrict_body
            and not allow_intro
            and not user_set_t_in
            and start < intro_sec - 1e-3
        ):
            start = intro_sec
            end = min(float(duration), max(end, start + 0.08))
        start, end = apply_hook_clear_before_to_hotword_window(scene, duration, start, end)
        return start, end
    fallback_start = float(item.get("t_in_sec", item.get("t_sec", 0.0)))
    start = fallback_start
    duration_hint = float(item.get("duration_sec", 0.8))
    end = float(item.get("t_out_sec", item.get("end_sec", start + duration_hint)))
    target = str(item.get("subtitle_match", item.get("text", ""))).strip()
    timing_mode = str(item.get("timing_mode", "spoken_text")).strip().lower() or "spoken_text"
    mo = resolve_hotword_match_occurrence(scene, item, hotword_raw_index)
    spoken_span = (
        estimate_hotword_span_from_spoken(
            scene, target, duration, match_occurrence=mo
        )
        if timing_mode in ("spoken_text", "spoken", "speech")
        else None
    )
    if timing_mode in ("spoken_text", "spoken", "speech") and spoken_span is not None:
        off = float(item.get("offset_sec", 0.0))
        t0, t1 = spoken_span
        start = max(0.0, min(float(duration), t0 + off))
        if "t_out_sec" not in item and "end_sec" not in item:
            end = max(start + 0.08, min(float(duration), t1 + off))
        else:
            end = float(item.get("t_out_sec", item.get("end_sec", start + duration_hint)))
    elif bool(item.get("sync_to_subtitle", True)):
        target_norm = normalize_hotword_match_text(target)
        local_entries = scene.get("_subtitle_local_entries", [])
        if isinstance(local_entries, list) and target_norm:
            for entry in local_entries:
                entry_text = str(entry.get("text", "")).strip()
                entry_norm = normalize_hotword_match_text(entry_text)
                if not entry_norm:
                    continue
                if target_norm in entry_norm or entry_norm in target_norm:
                    start = max(start, float(entry.get("start", start)))
                    if "t_out_sec" not in item and "end_sec" not in item:
                        end = min(
                            float(duration),
                            max(start + 0.12, float(entry.get("end", start + duration_hint))),
                        )
                    break
    else:
        start = fallback_start
    start = max(0.0, start)
    end = min(float(duration), max(start + 0.08, end))
    # 与 scene_title+speak_before_body 共用分镜时间轴：正文从 _scene_speech_intro_sec 起（= 标题口播 + pause 等），
    # 默认热词不得出现在该时刻之前；pause_after_title_sec 已体现在 intro 内，无需在稿里再手算。
    intro_sec = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
    allow_intro = bool(item.get("allow_during_title_intro", item.get("allow_during_intro", False)))
    user_set_t_in = "t_in_sec" in item or "t_sec" in item
    restrict_body = bool(item.get("restrict_to_body_after_title", True))
    if (
        intro_sec > 1e-6
        and restrict_body
        and not allow_intro
        and not user_set_t_in
        and start < intro_sec - 1e-3
    ):
        start = intro_sec
        end = min(float(duration), max(end, start + 0.08))
    start, end = apply_hook_clear_before_to_hotword_window(scene, duration, start, end)
    return start, end


def resolve_hotword_sfx_start(
    item: dict,
    scene: dict,
    duration: float,
    *,
    hotword_raw_index: int | None = None,
) -> float:
    start, _end = resolve_hotword_window(
        item, scene, duration, hotword_raw_index=hotword_raw_index
    )
    if "offset_sec" in item:
        return start
    raw_path = str(item.get("sfx", item.get("sfx_path", item.get("path", "")))).strip()
    if raw_path:
        return start + 0.12
    return start


def resolve_subtitle_hotword_emphasis_font_size(item: dict, base_fs: int) -> int:
    """烧录字幕内热词片段字号：``max(显式字号, 按 emphasis_scale 放大后的字幕基准)``。

    - 显式字号：``uniform_font_size`` 优先，否则 ``font_size``（与合并后条目一致）。
    - ``emphasis_scale``（同义 ``subtitle_emphasis_scale``）：相对本行字幕 ``base_fs`` 的倍数，默认 **1.1**；
      可写在根级 ``hotwords_defaults``。范围 clamp 到 ``[1.0, 2.0]``。
    - ``emphasis_boost_px``（同义 ``subtitle_emphasis_boost_px``）：在按比例放大后再加的像素，默认 0。
    """
    base_fs = max(8, int(base_fs))
    ev: int | None = None
    for key in ("uniform_font_size", "font_size"):
        raw = item.get(key)
        if raw is None or raw == "":
            continue
        try:
            ev = int(round(float(raw)))
        except (TypeError, ValueError):
            continue
        break
    scale_raw = item.get("emphasis_scale", item.get("subtitle_emphasis_scale"))
    boost_raw = item.get("emphasis_boost_px", item.get("subtitle_emphasis_boost_px"))
    default_scale = 1.1
    scale = default_scale
    if scale_raw is not None:
        try:
            scale = float(scale_raw)
        except (TypeError, ValueError):
            scale = default_scale
    scale = max(1.0, min(scale, 2.0))
    boost = 0
    if boost_raw is not None:
        try:
            boost = int(round(float(boost_raw)))
        except (TypeError, ValueError):
            boost = 0
        boost = max(0, boost)
    scaled = int(round(base_fs * scale)) + boost
    if ev is None:
        return max(8, scaled)
    return max(8, max(ev, scaled))


def _find_hotword_span_in_subtitle_text(hay: str, item: dict) -> tuple[int, int] | None:
    needle = str(item.get("subtitle_match") or item.get("text", "")).strip()
    if not needle:
        return None
    if needle in hay:
        i = hay.index(needle)
        return i, i + len(needle)
    n_compact = re.sub(r"\s+", "", needle)
    h_compact = re.sub(r"\s+", "", hay)
    if n_compact and n_compact in h_compact:
        ci = h_compact.index(n_compact)
        filled = 0
        for idx, ch in enumerate(hay):
            if not ch.isspace():
                if filled == ci:
                    start = idx
                    end = start
                    seen = 0
                    for j in range(idx, len(hay)):
                        if not hay[j].isspace():
                            seen += 1
                            end = j + 1
                            if seen >= len(n_compact):
                                break
                    return start, end
                filled += 1
    return None


def _subtitle_ink_sync_speech_enabled(item: dict) -> bool:
    """是否与「本行内口播进度」对齐染色窗；默认开，显式 false 则兼容旧模版。"""
    v = item.get("subtitle_ink_sync_speech")
    if v is False:
        return False
    if v is True:
        return True
    if v is None:
        return True
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("0", "false", "no", "off"):
            return False
    if isinstance(v, (int, float)) and v == 0:
        return False
    return True


def _subtitle_line_hotword_span_ms(
    plain: str, item: dict, line_ms: int
) -> tuple[int, int] | None:
    """本行字幕时间轴上热词起止（毫秒，相对本条 Dialogue 的 0ms）。

    与同镜 ``estimate_hotword_span_from_spoken`` 使用同一套规范化串与 ``subtitle_timing_units`` 比例；
    非音素级，细粒度依赖 ``subtitle_segments`` 等把行切短。
    """
    if line_ms <= 0:
        return None
    target = str(item.get("subtitle_match") or item.get("text", "")).strip()
    if not target:
        return None
    target_norm = normalize_hotword_match_text(target)
    et = normalize_hotword_match_text(plain)
    if not et or not target_norm:
        return None
    mo_raw = item.get("subtitle_match_occurrence", 0)
    try:
        mo = int(mo_raw)
    except (TypeError, ValueError):
        mo = 0
    occ = max(1, mo)
    span_et = find_hotword_span_in_normalized_text(et, target_norm, occ)
    if span_et is None:
        return None
    idx, idx_end = span_et
    before_start = et[:idx]
    before_end = et[:idx_end]
    u_line = max(1e-6, subtitle_timing_units(et))
    u_start = subtitle_timing_units(before_start)
    u_end = subtitle_timing_units(before_end)
    f0 = min(1.0, max(0.0, u_start / u_line))
    f1 = min(1.0, max(0.0, u_end / u_line))
    if f1 <= f0:
        f1 = min(1.0, f0 + 1e-6)
    hs = int(round(f0 * line_ms))
    he = int(round(f1 * line_ms))
    hs = max(0, min(max(0, line_ms - 1), hs))
    he = max(hs + 1, min(line_ms, he))
    return (hs, he)


def _hotword_ink_progress_kind(item: dict) -> str:
    """``instant`` | ``karaoke_step`` | ``karaoke_smooth``（纯文案烧录字幕染色）。"""
    raw = item.get("ink_progress")
    if raw is None:
        raw = item.get("subtitle_ink_progress")
    if raw is None or raw is False:
        return "instant"
    s = str(raw).strip().lower()
    if s in ("", "none", "off", "0", "false", "no", "instant", "solid"):
        return "instant"
    if s in ("1", "true", "yes", "karaoke", "step", "ktv"):
        return "karaoke_step"
    if s in ("smooth", "karaoke_smooth", "gradient"):
        return "karaoke_smooth"
    return "instant"


def _ink_sweep_ms_for_hotword(item: dict, line_ms: int) -> int:
    """KTV 染色从左到右扫过总时长（毫秒），不超过传入的上限（本行时长或热词口播窗时长）。"""
    line_ms = max(0, int(line_ms))
    raw = item.get("ink_progress_duration_sec")
    if raw is None:
        return line_ms
    try:
        cap = int(round(float(raw) * 1000.0))
    except (TypeError, ValueError):
        return line_ms
    if cap <= 0:
        return line_ms
    return min(line_ms, cap)


def _ass_ink_sweep_span(
    span_text: str,
    sweep_ms: int,
    hw_start_ms: int,
    *,
    mode: str,
    hi_fs: int,
    base_fs: int,
    base_bgr: str,
    hi_bgr: str,
    sync_speech: bool,
) -> str:
    """热词子串从左到右：每字从 ``base_bgr``（与 ``subtitles.font_color`` 一致）过渡到 ``hi_bgr``（``ink_color``）。

    ``karaoke_step``：每字在时间窗末尾跳变到目标色；``karaoke_smooth``：字内线性质变（``\\t`` 线性）。
    ``hw_start_ms``：扫色相对本条 Dialogue 起点偏移（毫秒）；与 ``sweep_ms`` 共同决定各字 ``\\t`` 时刻。
    ``sync_speech``：为真时口播窗前用 ``base_fs``，在 ``\\t`` 内与颜色同步过渡到 ``hi_fs``（强调字号）。
    """
    chars = list(span_text)
    n = len(chars)
    if n == 0:
        return ""
    sweep_ms = max(1, int(sweep_ms))
    t_off = max(0, int(hw_start_ms))
    bfs = max(8, int(base_fs))
    hfs = max(8, int(hi_fs))
    smooth = mode == "karaoke_smooth"
    parts: list[str] = []
    for i, ch in enumerate(chars):
        t0 = t_off + int(round(i * sweep_ms / n))
        t1 = t_off + int(round((i + 1) * sweep_ms / n))
        if t1 <= t0:
            t1 = t0 + 1
        esc = escape_ass_text(ch)
        if smooth:
            if sync_speech:
                parts.append(
                    f"{{\\1c{base_bgr}&\\fs{bfs}\\t({t0},{t1},1,\\1c{hi_bgr}&\\fs{hfs})}}{esc}"
                )
            else:
                parts.append(
                    f"{{\\1c{base_bgr}&\\fs{hfs}\\t({t0},{t1},1,\\1c{hi_bgr}&)}}{esc}"
                )
        elif sync_speech:
            parts.append(
                f"{{\\1c{base_bgr}&\\fs{bfs}\\t({t1},{t1},\\1c{hi_bgr}&\\fs{hfs})}}{esc}"
            )
        else:
            parts.append(
                f"{{\\1c{base_bgr}&\\fs{hfs}\\t({t1},{t1},\\1c{hi_bgr}&)}}{esc}"
            )
    return "".join(parts)


def apply_subtitle_text_hotword_highlights(
    text: str,
    line_start: float,
    line_end: float,
    scene: dict | None,
    hw_dur: float,
    scene_global_start: float,
    base_fs: int,
    base_bgr: str,
) -> str:
    """在 ASS 字幕行内为纯文案热词上色：默认 ``\\t`` 整段瞬时高亮，或 ``ink_progress`` KTV 逐字 ``\\k``/``\\kf``。

    默认 ``subtitle_ink_sync_speech``：热词 **字号（emphasis_scale）与染色** 仅在**本行内推断的口播窗**内逐步生效（与 ``subtitle_timing_units`` 比例一致，非音素 ASR）。
    高亮时间轴以**本行 Dialogue** 起止为准；``hw_dur`` / ``scene_global_start`` 保留签名兼容调用方。
    """
    _ = hw_dur
    _ = scene_global_start
    if not str(text or "").strip():
        return ""
    if not scene:
        return escape_ass_text(text)
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return escape_ass_text(text)
    line_ms = max(0, int(round((float(line_end) - float(line_start)) * 1000.0)))
    spans: list[dict[str, Any]] = []
    for raw_item in raw:
        if not isinstance(raw_item, dict):
            continue
        item = merge_hotword_item(scene, raw_item)
        if not hotword_entry_participates_timeline(scene, item):
            continue
        if not hotword_is_text_only_emphasis(item):
            continue
        found = _find_hotword_span_in_subtitle_text(text, item)
        if found is None:
            continue
        a, b = found
        hi_fs = resolve_subtitle_hotword_emphasis_font_size(item, base_fs)
        col = str(
            item.get("ink_color", item.get("font_color", "#FFFF00"))
        ).strip() or "#FFFF00"
        hi_bgr = _overlay_font_color_to_ass_primary(col)
        spans.append(
            {
                "a": a,
                "b": b,
                "hi_fs": hi_fs,
                "hi_bgr": hi_bgr,
                "kind": _hotword_ink_progress_kind(item),
                "item": item,
            }
        )
    if not spans:
        return escape_ass_text(text)
    spans.sort(key=lambda x: int(x["a"]))
    pieces: list[str] = []
    cursor = 0
    for sp in spans:
        a, b = int(sp["a"]), int(sp["b"])
        hi_fs = int(sp["hi_fs"])
        hi_bgr = str(sp["hi_bgr"])
        kind = str(sp["kind"])
        item = sp["item"]
        if b <= cursor:
            continue
        a = max(a, cursor)
        if a >= b:
            continue
        if cursor < a:
            pieces.append(escape_ass_text(text[cursor:a]))
        sync = _subtitle_ink_sync_speech_enabled(item)
        hw_span = (
            _subtitle_line_hotword_span_ms(text, item, line_ms) if sync else None
        )
        if sync and hw_span is None:
            sync = False
        if sync:
            hw_start_ms, hw_end_ms = hw_span
        else:
            hw_start_ms, hw_end_ms = 0, int(line_ms)
        if kind == "instant":
            if sync:
                hs, he = int(hw_start_ms), int(max(hw_start_ms + 1, hw_end_ms))
                he = min(int(line_ms), he)
                pieces.append(
                    f"{{\\c{base_bgr}&\\fs{base_fs}\\t({hs},{hs},\\fs{hi_fs}\\c{hi_bgr}&)}}"
                )
                pieces.append(escape_ass_text(text[a:b]))
                pieces.append(
                    f"{{\\t({he},{he},\\fs{base_fs}\\c{base_bgr}&)}}"
                )
            else:
                t_hs = 0
                t_he = int(line_ms)
                pieces.append(
                    f"{{\\t({t_hs},{t_hs},\\fs{hi_fs}\\c{hi_bgr}&)}}"
                )
                pieces.append(escape_ass_text(text[a:b]))
                pieces.append(
                    f"{{\\t({t_he},{t_he},\\fs{base_fs}\\c{base_bgr}&)}}"
                )
        else:
            span_budget = int(line_ms) if not sync else max(
                1, int(hw_end_ms) - int(hw_start_ms)
            )
            sweep_ms = _ink_sweep_ms_for_hotword(item, span_budget)
            pieces.append(
                _ass_ink_sweep_span(
                    text[a:b],
                    sweep_ms,
                    0 if not sync else int(hw_start_ms),
                    mode=kind,
                    hi_fs=hi_fs,
                    base_fs=base_fs,
                    base_bgr=base_bgr,
                    hi_bgr=hi_bgr,
                    sync_speech=sync,
                )
            )
            pieces.append(r"{\r}")
        cursor = b
    pieces.append(escape_ass_text(text[cursor:]))
    return "".join(pieces)


def build_karaoke_text(text: str, duration: float) -> str:
    _ = duration
    return escape_ass_text(text)


def _ass_style_line(
    name: str,
    font_name: str,
    font_size: int,
    margin_v: int,
    italic: bool,
    *,
    underline: bool = False,
    primary_bgr: str = "&H00FFFFFF",
    secondary_bgr: str | None = None,
) -> str:
    sec = secondary_bgr if secondary_bgr else primary_bgr
    return (
        f"Style: {name},"
        f"{font_name},{font_size},{primary_bgr},{sec},&H00101010,&H80000000,"
        f"0,{1 if italic else 0},{1 if underline else 0},0,100,100,0,0,1,2,0,2,60,60,"
        f"{margin_v},1"
    )


def write_ass(
    entries: list[dict],
    path: Path,
    width: int,
    height: int,
    font_name: str,
    font_size: int,
    margin_v: int,
    side_margin: int,
    italic: bool,
    *,
    bridge_font_name: str,
    bridge_font_size: int,
    bridge_margin_v: int,
    bridge_italic: bool,
    bridge_underline: bool = False,
    main_primary_bgr: str = "&H00FFFFFF",
    bridge_primary_bgr: str = "&H00FFFFFF",
    scenes: list[dict] | None = None,
) -> None:
    use_bridge_style = any(str(e.get("ass_style", "main")) == "bridge" for e in entries)
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 2",
        "ScaledBorderAndShadow: yes",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        _ass_style_line(
            "Main", font_name, font_size, margin_v, italic, primary_bgr=main_primary_bgr
        ),
    ]
    if use_bridge_style:
        lines.append(
            _ass_style_line(
                "Bridge",
                bridge_font_name,
                bridge_font_size,
                bridge_margin_v,
                bridge_italic,
                underline=bridge_underline,
                primary_bgr=bridge_primary_bgr,
            )
        )
    lines.extend(
        [
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
    )
    for entry in entries:
        plain = re.sub(r" +", " ", str(entry.get("text", "")).strip())
        ix = entry.get("_hw_scene_idx")
        hw_dur = float(entry.get("_hotword_resolve_duration_sec") or 0.0)
        sg = float(entry.get("_scene_global_start") or 0.0)
        scn = None
        if ix is not None and scenes is not None:
            ii = int(ix)
            if 0 <= ii < len(scenes):
                scn = scenes[ii]
        is_bridge = str(entry.get("ass_style", "main")) == "bridge"
        bfs = bridge_font_size if is_bridge else font_size
        line_base_bgr = bridge_primary_bgr if is_bridge else main_primary_bgr
        if scn is not None and hw_dur > 1e-6 and ix is not None:
            text = apply_subtitle_text_hotword_highlights(
                plain,
                float(entry["start"]),
                float(entry["end"]),
                scn,
                hw_dur,
                sg,
                bfs,
                line_base_bgr,
            )
        else:
            text = build_karaoke_text(plain, entry["end"] - entry["start"])
        # 底中对齐；不使用 \\fad，单行字幕切换为硬切无淡入淡出
        tag = r"{\an2}"
        style_name = "Bridge" if is_bridge else "Main"
        lines.append(
            "Dialogue: 0,"
            f"{seconds_to_ass_ts(entry['start'])},"
            f"{seconds_to_ass_ts(entry['end'])},"
            f"{style_name},,{side_margin},{side_margin},0,,{tag}{text}"
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def say_to_m4a(text: str, out_m4a: Path, voice: str) -> None:
    """macOS `say` 生成 m4a；其它系统可改为自备音频或接入云 TTS。"""
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False, mode="w", encoding="utf-8") as tf:
        tf.write(text)
        txt_path = tf.name
    try:
        with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as af:
            aiff_path = af.name
        run(["say", "-v", voice, "-f", txt_path, "-o", aiff_path])
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                aiff_path,
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )
    finally:
        try:
            os.unlink(txt_path)
        except OSError:
            pass
        try:
            os.unlink(aiff_path)
        except OSError:
            pass


def normalize_tts_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def transform_text_for_tts(text: str, tts: dict) -> str:
    mode = str(tts.get("rewrite_style", "none")).lower().strip()
    normalized = normalize_tts_text(text)
    if mode in ("", "none", "off", "disabled", "false"):
        return normalized
    if mode not in ("heuristic", "oral", "spoken", "spoken_heuristic"):
        print(f"警告: 未知 tts.rewrite_style {mode!r}，已保留原文", file=sys.stderr)
        return normalized
    rewritten = rewrite_formal_phrases(normalized)
    rewritten = strip_structural_labels(rewritten)
    rewritten = re.sub(r"[ \t]+", " ", rewritten).strip("，。；;、 ")
    return rewritten or normalized


def merge_tts_for_scene(base_tts: dict, scene: dict) -> dict:
    """根级 tts 与单场景 tts_overrides 浅合并；overrides 同名键覆盖 base。"""
    merged = dict(base_tts) if base_tts else {}
    ovr = scene.get("tts_overrides")
    if not isinstance(ovr, dict):
        return merged
    for key, value in ovr.items():
        merged[key] = value
    return merged


def edge_tts_to_m4a(text: str, out_m4a: Path, tts: dict) -> None:
    voice = str(tts.get("voice", "zh-CN-XiaoxiaoNeural")).strip() or "zh-CN-XiaoxiaoNeural"
    rate = str(tts.get("edge_rate", "+0%")).strip() or "+0%"
    volume = str(tts.get("edge_volume", "+0%")).strip() or "+0%"
    pitch = str(tts.get("edge_pitch", "+0Hz")).strip() or "+0Hz"
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
        tmp_audio = Path(tf.name)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "edge_tts",
                "--text",
                text,
                "--voice",
                voice,
                "--rate",
                rate,
                "--volume",
                volume,
                "--pitch",
                pitch,
                "--write-media",
                str(tmp_audio),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(err[:800] or f"edge-tts exit {proc.returncode}")
        if not tmp_audio.is_file() or tmp_audio.stat().st_size < 100:
            raise RuntimeError("edge-tts 未生成有效音频")
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(tmp_audio),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )
    finally:
        try:
            tmp_audio.unlink()
        except OSError:
            pass


def make_silence_m4a(duration: float, sample_rate: int, out_m4a: Path) -> None:
    if duration <= 1e-6:
        raise RuntimeError("静音片段时长必须大于 0")
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={sample_rate}:cl=stereo",
            "-t",
            f"{duration:.4f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def split_text_for_narration(
    text: str,
    max_units: int = 28,
    min_units_before_minor_split: int = 14,
    minor_pause_seconds: float = 0.10,
    major_pause_seconds: float = 0.24,
    comma_pause_seconds: float | None = None,
    colon_pause_seconds: float | None = None,
    semicolon_pause_seconds: float | None = None,
    period_pause_seconds: float | None = None,
    question_pause_seconds: float | None = None,
    exclamation_pause_seconds: float | None = None,
) -> list[dict]:
    """把长段口播切成更自然的小句，并为分段合成预留停顿。"""
    normalized = re.sub(r"\s+", " ", text.strip())
    if not normalized:
        return []

    tokens = [
        m.group(0).strip()
        for m in re.finditer(r"[^。！？!?；;，,:：]+[。！？!?；;，,:：]?", normalized)
        if m.group(0).strip()
    ]
    if not tokens:
        return [{"text": normalized, "pause_after": 0.0}]

    major_delims = "。！？!?；;"
    minor_delims = "，,:："
    comma_pause_seconds = minor_pause_seconds if comma_pause_seconds is None else comma_pause_seconds
    colon_pause_seconds = max(minor_pause_seconds, major_pause_seconds * 0.8) if colon_pause_seconds is None else colon_pause_seconds
    semicolon_pause_seconds = major_pause_seconds if semicolon_pause_seconds is None else semicolon_pause_seconds
    period_pause_seconds = max(major_pause_seconds, 0.28) if period_pause_seconds is None else period_pause_seconds
    question_pause_seconds = max(period_pause_seconds, 0.38) if question_pause_seconds is None else question_pause_seconds
    exclamation_pause_seconds = max(period_pause_seconds, 0.34) if exclamation_pause_seconds is None else exclamation_pause_seconds
    chunks: list[dict] = []
    current = ""

    for token in tokens:
        candidate = f"{current}{token}".strip()
        candidate_units = int(subtitle_timing_units(candidate))
        delim = token[-1] if token and token[-1] in (major_delims + minor_delims) else ""

        should_split = False
        pause_after = 0.0
        if delim in major_delims:
            should_split = True
            if delim in "？?":
                pause_after = question_pause_seconds
            elif delim in "！!":
                pause_after = exclamation_pause_seconds
            elif delim in "；;":
                pause_after = semicolon_pause_seconds
            else:
                pause_after = period_pause_seconds
        elif delim in minor_delims and candidate_units >= max(min_units_before_minor_split, max_units // 2):
            should_split = True
            if delim in "：:":
                pause_after = colon_pause_seconds
            else:
                pause_after = comma_pause_seconds
        elif candidate_units >= max_units:
            should_split = True
            pause_after = minor_pause_seconds

        current = candidate
        if should_split and current:
            chunks.append({"text": current, "pause_after": pause_after})
            current = ""

    if current:
        chunks.append({"text": current, "pause_after": 0.0})

    if chunks:
        chunks[-1]["pause_after"] = 0.0
    return chunks


def edge_tts_synthesize_segmented_to_m4a(
    text: str,
    out_m4a: Path,
    tts: dict,
) -> None:
    sample_rate = int(tts.get("sample_rate", 24000))
    segment_max_units = int(tts.get("edge_segment_max_units", 28))
    minor_pause_seconds = float(tts.get("edge_minor_pause_seconds", 0.10))
    major_pause_seconds = float(tts.get("edge_major_pause_seconds", 0.24))
    comma_pause_seconds = tts.get("edge_comma_pause_seconds")
    colon_pause_seconds = tts.get("edge_colon_pause_seconds")
    semicolon_pause_seconds = tts.get("edge_semicolon_pause_seconds")
    period_pause_seconds = tts.get("edge_period_pause_seconds")
    question_pause_seconds = tts.get("edge_question_pause_seconds")
    exclamation_pause_seconds = tts.get("edge_exclamation_pause_seconds")
    chunks = split_text_for_narration(
        text,
        max_units=segment_max_units,
        minor_pause_seconds=minor_pause_seconds,
        major_pause_seconds=major_pause_seconds,
        comma_pause_seconds=float(comma_pause_seconds) if comma_pause_seconds is not None else None,
        colon_pause_seconds=float(colon_pause_seconds) if colon_pause_seconds is not None else None,
        semicolon_pause_seconds=float(semicolon_pause_seconds) if semicolon_pause_seconds is not None else None,
        period_pause_seconds=float(period_pause_seconds) if period_pause_seconds is not None else None,
        question_pause_seconds=float(question_pause_seconds) if question_pause_seconds is not None else None,
        exclamation_pause_seconds=float(exclamation_pause_seconds) if exclamation_pause_seconds is not None else None,
    )
    if not chunks:
        raise RuntimeError("edge-tts 分段为空")
    if len(chunks) == 1:
        edge_tts_to_m4a(chunks[0]["text"], out_m4a, tts)
        return

    with tempfile.TemporaryDirectory(prefix="edge-tts-seg-") as td:
        tmp_dir = Path(td)
        parts: list[Path] = []
        for idx, chunk in enumerate(chunks):
            seg_path = tmp_dir / f"seg_{idx:03d}.m4a"
            edge_tts_to_m4a(chunk["text"], seg_path, tts)
            parts.append(seg_path)
            pause_after = float(chunk.get("pause_after", 0.0))
            if pause_after > 1e-6:
                sil_path = tmp_dir / f"seg_{idx:03d}_sil.m4a"
                make_silence_m4a(pause_after, sample_rate, sil_path)
                parts.append(sil_path)
        concat_audios(parts, out_m4a)


def _http_json_get(url: str) -> None:
    import ssl
    try:
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(url, timeout=30, context=ctx) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            if resp.status >= 400:
                raise RuntimeError(body[:500] or f"HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(detail[:500] or str(exc)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(str(exc)) from exc


def _resolve_path_like(root: Path, raw: str) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    return str((root / value).resolve())


def _guess_gpt_sovits_version(tts: dict) -> str:
    configured = str(tts.get("model_version", tts.get("version", ""))).strip()
    if configured:
        return configured
    joined = " ".join(
        str(tts.get(key, "")).strip().lower()
        for key in ("gpt_weights", "sovits_weights", "ref_audio_path")
    )
    candidates = [
        ("v2proplus", "v2ProPlus"),
        ("v2pro", "v2Pro"),
        ("v4", "v4"),
        ("v3", "v3"),
        ("v2", "v2"),
        ("v1", "v1"),
    ]
    for needle, version in candidates:
        if needle in joined:
            return version
    return "v2Pro"


def _gpt_sovits_direct_runner_script() -> str:
    return """\
import json
import os
import sys
from pathlib import Path

import soundfile as sf

repo_root = Path(sys.argv[1]).resolve()
payload_path = Path(sys.argv[2]).resolve()
os.chdir(repo_root)
sys.path.append(str(repo_root))
sys.path.append(str(repo_root / "GPT_SoVITS"))

from GPT_SoVITS.TTS_infer_pack.TTS import TTS, TTS_Config

payload = json.loads(payload_path.read_text(encoding="utf-8"))
config_path = payload.pop("_config_path")
out_wav = Path(payload.pop("_output_wav")).resolve()

tts = TTS(TTS_Config(config_path))
result = tts.run(payload)
sr, audio = next(result)
sf.write(str(out_wav), audio, sr)
print(str(out_wav))
"""


def _bool_to_yaml(flag: bool) -> str:
    return "true" if flag else "false"


def _gpt_sovits_config_yaml(config: dict) -> str:
    custom = config["custom"]
    lines = [
        "custom:",
        f"  device: {custom['device']}",
        f"  is_half: {_bool_to_yaml(bool(custom['is_half']))}",
        f"  version: {custom['version']}",
        f"  t2s_weights_path: {custom['t2s_weights_path']}",
        f"  vits_weights_path: {custom['vits_weights_path']}",
        f"  bert_base_path: {custom['bert_base_path']}",
        f"  cnhuhbert_base_path: {custom['cnhuhbert_base_path']}",
        "",
    ]
    return "\n".join(lines)


def gpt_sovits_local_to_m4a(text: str, out_m4a: Path, root: Path, tts: dict) -> None:
    gpt_path = _resolve_path_like(root, str(tts.get("gpt_weights", "")).strip())
    sovits_path = _resolve_path_like(root, str(tts.get("sovits_weights", "")).strip())
    if not gpt_path or not sovits_path:
        raise RuntimeError("gpt_sovits 缺少 gpt_weights 或 sovits_weights")
    if not Path(gpt_path).is_file():
        raise RuntimeError(f"GPT 权重不存在: {gpt_path}")
    if not Path(sovits_path).is_file():
        raise RuntimeError(f"SoVITS 权重不存在: {sovits_path}")

    ref_audio_path = _resolve_path_like(root, str(tts.get("ref_audio_path", "")).strip())
    if not ref_audio_path:
        raise RuntimeError("gpt_sovits 缺少 ref_audio_path")
    if not Path(ref_audio_path).is_file():
        raise RuntimeError(f"参考音频不存在: {ref_audio_path}")

    prompt_text = str(tts.get("prompt_text", "")).strip()
    if not prompt_text:
        raise RuntimeError("gpt_sovits 缺少 prompt_text")

    repo_root = _guess_gpt_sovits_repo_root(root, tts)
    api_script = repo_root / "api_v2.py"
    if not api_script.is_file():
        raise RuntimeError(f"找不到 GPT-SoVITS 安装目录: {repo_root}")

    python_bin = Path(str(tts.get("api_python_bin", "")).strip() or _default_gpt_sovits_python())
    if not python_bin.is_file():
        raise RuntimeError(f"找不到 GPT-SoVITS Python 环境: {python_bin}")

    bert_base_path = _resolve_path_like(
        repo_root,
        str(tts.get("bert_base_path", "GPT_SoVITS/pretrained_models/chinese-roberta-wwm-ext-large")).strip(),
    )
    cnhuhbert_base_path = _resolve_path_like(
        repo_root,
        str(tts.get("cnhuhbert_base_path", "GPT_SoVITS/pretrained_models/chinese-hubert-base")).strip(),
    )

    payload = {
        "text": text,
        "text_lang": str(tts.get("text_lang", "zh")).strip() or "zh",
        "ref_audio_path": ref_audio_path,
        "aux_ref_audio_paths": [
            _resolve_path_like(root, p) for p in tts.get("aux_ref_audio_paths", []) if str(p).strip()
        ],
        "prompt_text": prompt_text,
        "prompt_lang": str(tts.get("prompt_lang", "zh")).strip() or "zh",
        "top_k": int(tts.get("top_k", 15)),
        "top_p": float(tts.get("top_p", 1.0)),
        "temperature": float(tts.get("temperature", 1.0)),
        "text_split_method": str(tts.get("text_split_method", "cut5")).strip() or "cut5",
        "batch_size": int(tts.get("batch_size", 1)),
        "batch_threshold": float(tts.get("batch_threshold", 0.75)),
        "split_bucket": bool(tts.get("split_bucket", True)),
        "speed_factor": float(tts.get("speed_factor", 1.0)),
        "fragment_interval": float(tts.get("fragment_interval", 0.3)),
        "seed": int(tts.get("seed", -1)),
        "parallel_infer": bool(tts.get("parallel_infer", True)),
        "repetition_penalty": float(tts.get("repetition_penalty", 1.35)),
        "sample_steps": int(tts.get("sample_steps", 32)),
        "super_sampling": bool(tts.get("super_sampling", False)),
        "streaming_mode": False,
    }

    timeout_sec = float(tts.get("local_timeout_sec", 600))
    version = _guess_gpt_sovits_version(tts)
    config = {
        "custom": {
            "device": str(tts.get("device", "cpu")).strip() or "cpu",
            "is_half": bool(tts.get("is_half", False)),
            "version": version,
            "t2s_weights_path": gpt_path,
            "vits_weights_path": sovits_path,
            "bert_base_path": bert_base_path,
            "cnhuhbert_base_path": cnhuhbert_base_path,
        }
    }

    with tempfile.TemporaryDirectory(prefix="gpt-sovits-local-") as td:
        tmp_dir = Path(td)
        config_path = tmp_dir / "tts_infer.local.yaml"
        payload_path = tmp_dir / "payload.json"
        runner_path = tmp_dir / "run_gpt_sovits_local.py"
        out_wav = tmp_dir / "output.wav"

        config_path.write_text(_gpt_sovits_config_yaml(config), encoding="utf-8")
        payload["_config_path"] = str(config_path)
        payload["_output_wav"] = str(out_wav)
        payload_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        runner_path.write_text(_gpt_sovits_direct_runner_script(), encoding="utf-8")

        proc = subprocess.run(
            [str(python_bin), str(runner_path), str(repo_root), str(payload_path)],
            cwd=repo_root,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(detail[-2000:] if detail else f"GPT-SoVITS 本地推理失败 ({proc.returncode})")
        if not out_wav.is_file():
            detail = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(detail[-2000:] if detail else "GPT-SoVITS 未产出 wav 文件")

        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(out_wav),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )


def _http_service_ready(url: str) -> bool:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=2) as resp:
            resp.read(1)
            return resp.status < 500
    except urllib.error.HTTPError as exc:
        return exc.code < 500
    except Exception:
        return False


def _default_gpt_sovits_repo_root() -> Path:
    return Path.home() / ".local/share/gpt-sovits/GPT-SoVITS"


def _default_gpt_sovits_python() -> Path:
    return Path.home() / ".local/share/miniforge3/install/envs/GPTSoVits/bin/python"


def _guess_gpt_sovits_repo_root(root: Path, tts: dict) -> Path:
    configured = str(tts.get("api_repo_root", "")).strip()
    if configured:
        return (root / configured).resolve()

    candidates = [
        str(tts.get("gpt_weights", "")).strip(),
        str(tts.get("sovits_weights", "")).strip(),
        str(tts.get("ref_audio_path", "")).strip(),
    ]
    for raw in candidates:
        if not raw:
            continue
        resolved = (root / raw).resolve()
        for parent in (resolved, *resolved.parents):
            if parent.name == "GPT-SoVITS" and (parent / "api_v2.py").is_file():
                return parent
    return _default_gpt_sovits_repo_root()


def _gpt_sovits_log_path(root: Path, tts: dict) -> Path:
    configured = str(tts.get("api_log_path", "")).strip()
    if configured:
        return (root / configured).resolve()
    out_dir = root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / "_gpt_sovits_api.log"


def _start_gpt_sovits_api(root: Path, tts: dict, api_base: str) -> None:
    if not bool(tts.get("api_autostart", True)):
        raise RuntimeError(
            f"GPT-SoVITS API 未启动: {api_base}。可先手动启动，或将 tts.api_autostart 设为 true。"
        )

    parsed = urllib.parse.urlsplit(api_base)
    host = (parsed.hostname or "127.0.0.1").strip() or "127.0.0.1"
    if host not in {"127.0.0.1", "localhost", "0.0.0.0", "::1"}:
        raise RuntimeError(f"当前仅支持自动拉起本地 GPT-SoVITS 服务，api_url={api_base}")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    repo_root = _guess_gpt_sovits_repo_root(root, tts)
    api_script = repo_root / "api_v2.py"
    if not api_script.is_file():
        raise RuntimeError(f"找不到 GPT-SoVITS API 脚本: {api_script}")

    python_bin = Path(str(tts.get("api_python_bin", "")).strip() or _default_gpt_sovits_python())
    if not python_bin.is_file():
        raise RuntimeError(f"找不到 GPT-SoVITS Python 环境: {python_bin}")

    launch_command = str(tts.get("api_launch_command", "")).strip()
    if launch_command:
        cmd = shlex.split(launch_command)
    else:
        cmd = [str(python_bin), str(api_script), "-a", host, "-p", str(port)]

    log_path = _gpt_sovits_log_path(root, tts)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    _GPT_SOVITS_STATE["api_log_path"] = str(log_path)

    with log_path.open("a", encoding="utf-8") as log_fp:
        log_fp.write(f"\n=== auto start @ {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        log_fp.write(f"cwd: {repo_root}\n")
        log_fp.write(f"cmd: {' '.join(cmd)}\n")
        log_fp.flush()
        proc = subprocess.Popen(
            cmd,
            cwd=repo_root,
            stdin=subprocess.DEVNULL,
            stdout=log_fp,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )

        timeout_sec = float(tts.get("api_start_timeout_sec", 90))
        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if _http_service_ready(api_base):
                return
            code = proc.poll()
            if code is not None:
                tail = ""
                try:
                    tail = log_path.read_text(encoding="utf-8", errors="ignore")[-1200:]
                except OSError:
                    pass
                raise RuntimeError(
                    f"GPT-SoVITS API 启动失败 (exit {code})。"
                    + (f"\n日志:\n{tail}" if tail else "")
                )
            time.sleep(1.0)

    tail = ""
    try:
        tail = log_path.read_text(encoding="utf-8", errors="ignore")[-1200:]
    except OSError:
        pass
    raise RuntimeError(
        f"GPT-SoVITS API 启动超时，{float(tts.get('api_start_timeout_sec', 90)):.0f}s 内未就绪: {api_base}"
        + (f"\n日志:\n{tail}" if tail else "")
    )


def gpt_sovits_ensure_api(tts: dict, root: Path) -> str:
    api_base = str(tts.get("api_url", "http://127.0.0.1:9880")).strip().rstrip("/")
    if _http_service_ready(api_base):
        return api_base
    _start_gpt_sovits_api(root, tts, api_base)
    if _http_service_ready(api_base):
        return api_base
    raise RuntimeError(f"GPT-SoVITS API 未就绪: {api_base}")


def gpt_sovits_ensure_weights(tts: dict, root: Path) -> str:
    api_base = gpt_sovits_ensure_api(tts, root)
    gpt_weights = str(tts.get("gpt_weights", "")).strip()
    sovits_weights = str(tts.get("sovits_weights", "")).strip()
    if not gpt_weights or not sovits_weights:
        raise RuntimeError("gpt_sovits 缺少 gpt_weights 或 sovits_weights")
    gpt_path = str((root / gpt_weights).resolve())
    sovits_path = str((root / sovits_weights).resolve())
    if not Path(gpt_path).is_file():
        raise RuntimeError(f"GPT 权重不存在: {gpt_path}")
    if not Path(sovits_path).is_file():
        raise RuntimeError(f"SoVITS 权重不存在: {sovits_path}")

    if (
        _GPT_SOVITS_STATE["api_base"] == api_base
        and _GPT_SOVITS_STATE["gpt_weights"] == gpt_path
        and _GPT_SOVITS_STATE["sovits_weights"] == sovits_path
    ):
        return api_base

    _http_json_get(
        f"{api_base}/set_gpt_weights?weights_path={urllib.parse.quote(gpt_path, safe='/:._-')}"
    )
    _http_json_get(
        f"{api_base}/set_sovits_weights?weights_path={urllib.parse.quote(sovits_path, safe='/:._-')}"
    )
    _GPT_SOVITS_STATE["api_base"] = api_base
    _GPT_SOVITS_STATE["gpt_weights"] = gpt_path
    _GPT_SOVITS_STATE["sovits_weights"] = sovits_path
    return api_base


def gpt_sovits_to_m4a(text: str, out_m4a: Path, root: Path, tts: dict) -> None:
    api_base = gpt_sovits_ensure_weights(tts, root)
    ref_audio = str(tts.get("ref_audio_path", "")).strip()
    prompt_text = str(tts.get("prompt_text", "")).strip()
    prompt_lang = str(tts.get("prompt_lang", "zh")).strip() or "zh"
    text_lang = str(tts.get("text_lang", "zh")).strip() or "zh"
    split_method = str(tts.get("text_split_method", "cut5")).strip() or "cut5"
    media_type = str(tts.get("media_type", "wav")).strip() or "wav"
    speed_factor = float(tts.get("speed_factor", 1.0))
    fragment_interval = float(tts.get("fragment_interval", 0.3))
    top_k = int(tts.get("top_k", 15))
    top_p = float(tts.get("top_p", 1.0))
    temperature = float(tts.get("temperature", 1.0))
    parallel_infer = bool(tts.get("parallel_infer", True))

    if not ref_audio:
        raise RuntimeError("gpt_sovits 缺少 ref_audio_path")
    ref_audio_path = str((root / ref_audio).resolve())
    if not Path(ref_audio_path).is_file():
        raise RuntimeError(f"参考音频不存在: {ref_audio_path}")
    if not prompt_text:
        raise RuntimeError("gpt_sovits 缺少 prompt_text")

    payload = {
        "text": text,
        "text_lang": text_lang,
        "ref_audio_path": ref_audio_path,
        "prompt_text": prompt_text,
        "prompt_lang": prompt_lang,
        "text_split_method": split_method,
        "media_type": media_type,
        "speed_factor": speed_factor,
        "fragment_interval": fragment_interval,
        "top_k": top_k,
        "top_p": top_p,
        "temperature": temperature,
        "parallel_infer": parallel_infer,
        "batch_size": 1,
        "streaming_mode": False,
    }
    req = urllib.request.Request(
        f"{api_base}/tts",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            audio_bytes = resp.read()
            if resp.status >= 400 or len(audio_bytes) < 128:
                raise RuntimeError(audio_bytes.decode("utf-8", errors="ignore")[:500] or f"HTTP {resp.status}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(detail[:500] or str(exc)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(str(exc)) from exc

    suffix = ".wav" if media_type == "wav" else f".{media_type}"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
        tmp_audio = Path(tf.name)
        tf.write(audio_bytes)
    try:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(tmp_audio),
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(out_m4a),
            ]
        )
    finally:
        try:
            tmp_audio.unlink()
        except OSError:
            pass


def synthesize_scene_narration_to_m4a(
    text: str,
    out_m4a: Path,
    root: Path,
    tts: dict,
) -> None:
    """
    按 tts.engine 生成分镜旁白 m4a。
    - say: macOS say
    - edge_tts: Microsoft Edge 在线 TTS（失败则回退 say）
    - gpt_sovits: 本地 GPT-SoVITS 直调推理
    - gpt_sovits_api: 本地 GPT-SoVITS HTTP API
    """
    engine = str(tts.get("engine", "edge_tts")).lower().strip() or "edge_tts"
    raw_voice = str(tts.get("voice", "")).strip()
    say_voice = str(tts.get("say_voice", raw_voice or "Ting-Ting")).strip() or "Ting-Ting"

    if engine in ("say", "macos_say"):
        say_to_m4a(text, out_m4a, say_voice)
        return

    if engine in ("edge_tts", "edge", "microsoft_edge"):
        try:
            edge_tts_synthesize_segmented_to_m4a(text, out_m4a, tts)
        except Exception as exc:
            print(f"警告: edge-tts 合成失败 ({exc})，回退 say", file=sys.stderr)
            say_to_m4a(text, out_m4a, say_voice)
        return

    if engine in ("gpt_sovits", "gpt-sovits", "gpt_sovits_local"):
        gpt_sovits_local_to_m4a(text, out_m4a, root, tts)
        return

    if engine in ("gpt_sovits_api",):
        gpt_sovits_to_m4a(text, out_m4a, root, tts)
        return

    print(f"警告: 未知 tts.engine {engine!r}，回退 say", file=sys.stderr)
    say_to_m4a(text, out_m4a, say_voice)


def extend_audio_tail_silence(src: Path, pad_seconds: float, out: Path) -> None:
    """在音频末尾追加静音，用于分镜之间的通用停顿（与口播文案无关）。"""
    if pad_seconds <= 1e-6:
        shutil.copy2(src, out)
        return
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
            "-af",
            f"apad=pad_dur={pad_seconds:.4f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )


VALID_EMOTION_TAGS = frozenset(
    {
        "neutral_explainer",
        "important_signal",
        "urgent_alert",
        "warning_risk",
        "positive_bullish",
        "reassuring_calm",
        "suspense_transition",
    }
)


def infer_emotion_tag_from_text(text: str) -> str:
    """保守关键词回退：宁可中性，避免错配强情绪。"""
    t = (text or "").strip()[:800]
    if not t:
        return "neutral_explainer"
    if re.search(
        r"风险|警惕|暴雷|下行|亏损|恶化|隐忧|不容忽视|要注意|避雷|踩坑",
        t,
    ):
        return "warning_risk"
    if re.search(r"紧急|立刻|马上|突发|告急|第一时间", t):
        return "urgent_alert"
    if re.search(r"利好|突破|大涨|新高|乐观|惊喜|走强", t):
        return "positive_bullish"
    if re.search(r"定心丸|不必恐慌|别担心|稳定预期|纠偏|安抚|温和|适度", t):
        return "reassuring_calm"
    if re.search(r"但真正|关键在于|问题来了|转折|先看结论|更重要的是", t):
        return "suspense_transition"
    if re.search(
        r"宣布|央行|国务院|监管|政策|官方|释放信号|缩量|到期|中标",
        t,
    ):
        return "important_signal"
    return "neutral_explainer"


def parse_audio_fx_config(cfg: dict, root: Path) -> dict | None:
    raw = cfg.get("audio_fx")
    if not isinstance(raw, dict) or not raw.get("enabled"):
        return None
    library_rel = raw.get("library_dir", "audio")
    library_dir = (root / library_rel).resolve()
    tag_map = raw.get("tag_map")
    if not isinstance(tag_map, dict):
        tag_map = {}
    ig = raw.get("intensity_gain_db")
    if not isinstance(ig, dict):
        ig = {}
    default_g = float(raw.get("default_gain_db", -18.0))
    return {
        "library_dir": library_dir,
        "infer": bool(raw.get("infer_from_text", True)),
        "max_sfx_seconds": float(raw.get("max_sfx_seconds", 1.2)),
        "default_gain_db": default_g,
        "intensity_gain_db": {
            "low": float(ig.get("low", default_g - 4.0)),
            "mid": float(ig.get("mid", default_g)),
            "high": float(ig.get("high", default_g + 4.0)),
        },
        "tag_map": tag_map,
    }


def parse_bgm_config(cfg: dict, root: Path, scenes: list[dict]) -> dict | None:
    raw = cfg.get("bgm")
    if not isinstance(raw, dict) or not raw.get("enabled"):
        return None
    global_cfg = raw.get("global")
    if not isinstance(global_cfg, dict):
        global_cfg = {}
    path_str = str(global_cfg.get("path", "")).strip()
    bgm_file: Path | None = None
    if path_str:
        resolved = _resolve_path_like(root, path_str)
        cand = Path(resolved)
        if cand.is_file():
            bgm_file = cand
        else:
            print(f"警告: bgm.global.path 文件不存在 {cand}", file=sys.stderr)
    has_seg = scenes_have_bgm_segment_override(scenes, root)
    if bgm_file is None and not has_seg:
        if not path_str:
            print(
                "警告: bgm.enabled=true 但未提供 bgm.global.path，且无任何分镜 bgm_segment.path，已跳过 BGM",
                file=sys.stderr,
            )
        return None
    ducking_cfg = raw.get("ducking")
    if not isinstance(ducking_cfg, dict):
        ducking_cfg = {}
    segment_crossfade_sec = max(0.0, float(raw.get("segment_crossfade_sec", 0.0)))
    gain_base = float(global_cfg.get("gain_db", -20.0))
    boost = float(global_cfg.get("boost_db", global_cfg.get("gain_boost_db", 0.0)))
    gain_effective = gain_base + boost
    return {
        "path": bgm_file,
        "gain_db": gain_effective,
        "loop": bool(global_cfg.get("loop", True)),
        "fade_in_sec": max(0.0, float(global_cfg.get("fade_in_sec", 0.8))),
        "fade_out_sec": max(0.0, float(global_cfg.get("fade_out_sec", 1.0))),
        "segment_crossfade_sec": segment_crossfade_sec,
        "ducking": {
            "enabled": bool(ducking_cfg.get("enabled", False)),
            "threshold": float(ducking_cfg.get("threshold", 0.03)),
            "ratio": float(ducking_cfg.get("ratio", 8.0)),
            "attack_ms": max(0.1, float(ducking_cfg.get("attack_ms", 20.0))),
            "release_ms": max(1.0, float(ducking_cfg.get("release_ms", 280.0))),
            "makeup": float(ducking_cfg.get("makeup", 1.0)),
            "knee": float(ducking_cfg.get("knee", 2.828)),
        },
    }


def parse_background_config(cfg: dict, root: Path) -> dict | None:
    raw = cfg.get("background")
    if not isinstance(raw, dict) or not raw.get("enabled"):
        return None
    mv_raw = raw.get("media", raw.get("image", raw.get("image_path")))
    if mv_raw is None or mv_raw is False:
        media_value = ""
    else:
        media_value = str(mv_raw).strip()
    media_path: Path | None = None
    background_is_video = False
    if media_value:
        media_path = (root / media_value).resolve()
        if not media_path.is_file():
            raise SystemExit(f"background.media 不存在: {media_path}")
        ext = media_path.suffix.lower()
        if ext == ".svg":
            raise SystemExit(
                f"background: 不支持 SVG 素材 {media_path}，请先转成 PNG/JPG 后再执行"
            )
        if ext not in _SUPPORTED_IMAGE_EXTS and ext not in _SUPPORTED_VIDEO_EXTS:
            raise SystemExit(
                f"background.media 不支持的类型 {media_path.suffix}，"
                "请使用 PNG/JPG/JPEG/WEBP/GIF/BMP 或 MP4/MOV/M4V/AVI/MKV/WEBM"
            )
        background_is_video = ext in _SUPPORTED_VIDEO_EXTS
    raw_sp = raw.get("media_playback_speed")
    if raw_sp is None:
        raw_sp = raw.get("playback_speed")
    if raw_sp is None:
        raw_sp = DEFAULT_MEDIA_PLAYBACK_SPEED
    try:
        media_playback_speed = float(raw_sp)
    except (TypeError, ValueError):
        raise SystemExit(f"background.media_playback_speed 无效: {raw_sp!r}")
    if not math.isfinite(media_playback_speed):
        raise SystemExit(
            f"background.media_playback_speed 须为有限数字，当前: {media_playback_speed!r}"
        )
    # 与热词 / _append_background_visual_input 一致：≤0 视为未指定，按默认值（含写 0 占位）
    if media_playback_speed <= 0:
        media_playback_speed = DEFAULT_MEDIA_PLAYBACK_SPEED
    media_playback_speed = max(0.05, min(20.0, media_playback_speed))
    fit_mode = _normalize_background_fit_mode(str(raw.get("fit_mode", "cover")))
    crop_ox = _parse_background_crop_offset(raw.get("crop_offset_x"), "crop_offset_x")
    crop_oy = _parse_background_crop_offset(raw.get("crop_offset_y"), "crop_offset_y")
    return {
        "enabled": True,
        "color": str(raw.get("color", "#101010")).strip() or "#101010",
        "media_path": media_path,
        "image_path": media_path,
        "background_is_video": background_is_video,
        "foreground_fit": str(raw.get("foreground_fit", "cover")).strip().lower() or "cover",
        "foreground_scale": float(raw.get("foreground_scale", 1.0)),
        "media_playback_speed": media_playback_speed,
        "fit_mode": fit_mode,
        "crop_offset_x": crop_ox,
        "crop_offset_y": crop_oy,
    }


def resolve_scene_emotion_tag(scene: dict, fx: dict) -> str:
    et = scene.get("emotion_tag")
    if et is not None and str(et).strip() != "":
        tag = str(et).strip()
        if tag.lower() == "none":
            return "none"
        if tag in VALID_EMOTION_TAGS:
            return tag
        print(f"警告: 场景 emotion_tag 无效 {tag!r}，改用 neutral_explainer", file=sys.stderr)
        return "neutral_explainer"
    if fx["infer"]:
        return infer_emotion_tag_from_text(scene.get("text", ""))
    return "none"


def sfx_gain_for_scene(scene: dict, fx: dict) -> float:
    level = str(scene.get("emotion_intensity", "mid")).lower()
    if level not in ("low", "mid", "high"):
        level = "mid"
    return float(fx["intensity_gain_db"].get(level, fx["default_gain_db"]))


def resolve_sfx_path(
    root: Path,
    library_dir: Path,
    tag_map: dict,
    tag: str,
    override: str | None,
) -> Path | None:
    if override:
        p = (root / override).resolve()
        if p.is_file():
            return p
        print(f"警告: sfx_override 不存在 {p}", file=sys.stderr)
        return None
    entry = tag_map.get(tag)
    if entry is None:
        print(f"警告: tag_map 缺少标签 {tag!r}，已跳过 SFX", file=sys.stderr)
        return None
    candidates = [entry] if isinstance(entry, str) else list(entry)
    for rel in candidates:
        if not rel or not isinstance(rel, str):
            continue
        lib_p = (library_dir / rel).resolve()
        if lib_p.is_file():
            return lib_p
        root_p = (root / rel).resolve()
        if root_p.is_file():
            return root_p
    print(f"警告: 标签 {tag!r} 的音效候选文件均不存在，已跳过 SFX", file=sys.stderr)
    return None


def parse_scene_sfx_events(scene: dict, root: Path, library_dir: Path) -> list[dict]:
    raw = scene.get("sfx_events")
    if not isinstance(raw, list):
        return []
    events: list[dict] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path", item.get("file", ""))).strip()
        if not raw_path:
            continue
        abs_path = (root / raw_path).resolve()
        if not abs_path.is_file():
            lib_path = (library_dir / raw_path).resolve()
            if lib_path.is_file():
                abs_path = lib_path
            else:
                print(f"警告: sfx_events[{idx}] 文件不存在 {raw_path}，已跳过", file=sys.stderr)
                continue
        t_sec = float(item.get("t_sec", item.get("t_rel", item.get("start", 0.0))))
        if t_sec < 0:
            t_sec = 0.0
        events.append(
            {
                "path": abs_path,
                "t_sec": t_sec,
                "gain_db": float(item.get("gain_db", -12.0)),
                "max_duration_sec": max(0.05, float(item.get("max_duration_sec", item.get("duration_sec", 1.0)))),
                "label": str(item.get("label", item.get("keyword", ""))).strip(),
            }
        )
    return events


def resolve_scene_title_tts_duration_sec(scene: dict, root: Path) -> float | None:
    """
    若存在与 `scenes[].audio` 同目录的标题单独轨（MiniMax 流程：`{stem}_title.mp3`），
    用 ffprobe 时长作为标题口播真实长度，避免 JSON 元数据与合并后音频不一致导致循环 SFX 拖尾。
    """
    ak = str(scene.get("audio") or "").strip()
    if not ak:
        return None
    merged = (root / ak).resolve()
    if not merged.is_file():
        return None
    stem = merged.stem
    parent = merged.parent
    for name in (
        f"{stem}_title{merged.suffix}",
        f"{stem}_title.mp3",
        f"{stem}_title.m4a",
        f"{stem}_title.wav",
    ):
        p = parent / name
        if p.is_file():
            d = ffprobe_duration(p)
            if d > 0.08:
                return float(d)
    return None


def parse_scene_title_sfx_events(
    scene: dict,
    root: Path,
    library_dir: Path,
    scene_duration: float,
    scene_idx: int = 0,
) -> list[dict]:
    """
    分镜标题（`scene_title`）可选短音效：默认在标题出现时刻（与 drawtext enable 的 start 对齐）叠入。
    字段：sfx（或 sfx_path / audio，相对项目根或 audio 库目录）、sfx_gain_db、sfx_max_duration_sec；
    可选 sfx_start_sec（或 t_sec / sfx_at）覆盖触发时刻（秒，相对本分镜时间线起点）。
    可选 sfx_loop（或 loop_sfx）为 true：短音效循环叠在**标题 TTS**时段（**非打字机**时）；
    若存在与 `scenes[].audio` 同目录的 `*_title.mp3`（MiniMax 标题轨），优先以其 ffprobe 时长为准（与真实朗读对齐）。
    默认从本分镜 t=0 起播、总时长等于标题口播时长（与 `scene_title.text` 朗读对齐），读完即停；未写 `sfx_start_sec`/`t_sec`/`sfx_at` 时不沿用画面 `start`。
    非打字机时可选 sfx_atempo（或 atempo / sfx_speed）：播放速度倍数，>1 更快；叠在 `sfx_gain_db` 之前经 atempo 处理。
    **打字机**（`typewriter` / `animate_typewriter`）：忽略 `sfx_loop` 与 `sfx_atempo`，在 `compute_scene_title_typewriter_timing` 与 ASS 一致的每个「字出现」时刻各触发一次 `sfx`（共 N 次）。
    触发时刻为 `appear_times[j]`；单次播放时长取 `min(素材时长, 相邻两字间隔×0.88)`（最后一字用倒数第二间隔），与快慢不一的逐字节奏一致。`typewriter_rhythm` 默认 `natural`（快慢+停顿），`uniform` 等为等间隔。
    """
    raw = resolve_scene_overlay_text_dict(scene)
    if not isinstance(raw, dict):
        return []
    raw_path = str(raw.get("sfx", raw.get("sfx_path", raw.get("audio", "")))).strip()
    if not raw_path:
        return []
    abs_path = (root / raw_path).resolve()
    if not abs_path.is_file():
        lib_path = (library_dir / raw_path).resolve()
        if lib_path.is_file():
            abs_path = lib_path
        else:
            print(f"警告: scene_title 音效不存在 {raw_path}，已跳过", file=sys.stderr)
            return []
    tw = compute_scene_title_typewriter_timing(raw, scene, scene_duration, scene_idx=scene_idx)
    if tw is not None:
        tw_start, tw_end, n, appear_times = tw
        raw_gain = float(raw.get("sfx_gain_db", raw.get("gain_db", -10.0)))
        # 点声极短，易被口播/配乐掩蔽：在配置电平上再抬升（默认 +14dB，可用 sfx_typewriter_boost_db 覆盖）
        _b = raw.get("sfx_typewriter_boost_db")
        boost = float(_b) if _b is not None else 12.0
        gain_db = raw_gain + boost
        # 多拍叠加易顶满：单路叠入增益有上限（仍听不见可略降口播或改素材；勿盲目加大以免爆音）
        gain_db = max(-24.0, min(10.0, gain_db))
        src_dur = ffprobe_duration(abs_path)
        if src_dur <= 0.02:
            src_dur = 0.15
        rhythm = str(raw.get("typewriter_rhythm", "natural")).strip().lower()
        out: list[dict] = []
        for j in range(n):
            if j < n - 1:
                gap = float(appear_times[j + 1]) - float(appear_times[j])
            elif n > 1:
                gap = float(appear_times[-1]) - float(appear_times[-2])
            else:
                gap = float(tw_end) - float(tw_start)
            gap = max(1e-4, gap)
            tick_dur = min(src_dur, max(0.03, gap * 0.88))
            out.append(
                {
                    "path": abs_path,
                    "t_sec": float(appear_times[j]),
                    "gain_db": gain_db,
                    "max_duration_sec": tick_dur,
                    "label": "scene_title_typewriter",
                    "sfx_atempo": 1.0,
                }
            )
        n_title_chars = len(_scene_title_chars_for_typewriter(str(raw.get("text", "")).strip()))
        print(
            style_tag(
                f"[scene_title] 打字音效  {n} 拍 · 标题约 {n_title_chars} 字 · "
                f"rhythm={rhythm} · 叠入增益 ≈ {gain_db:.1f} dB"
            ),
            file=sys.stderr,
        )
        return out
    vis_start = float(raw.get("start", raw.get("start_sec", 0.0)))
    vis_start = max(0.0, min(vis_start, float(scene_duration)))
    want_loop = bool(raw.get("sfx_loop") or raw.get("loop_sfx"))
    t_raw = raw.get("sfx_start_sec", raw.get("t_sec", raw.get("sfx_at")))
    if t_raw is None:
        # 循环叠标题口播时默认 t=0，与标题 TTS 起点一致；非循环仍与画面 start 对齐
        t_sec = 0.0 if want_loop else vis_start
    else:
        t_sec = float(t_raw)
    t_sec = max(0.0, min(float(t_sec), float(scene_duration)))
    gain_db = float(raw.get("sfx_gain_db", raw.get("gain_db", -10.0)))
    title_dur = float(scene.get("_scene_title_audio_duration_sec", 0.0) or 0.0)
    probed_title = resolve_scene_title_tts_duration_sec(scene, root)
    if probed_title is not None:
        title_dur = probed_title
        scene["_scene_title_audio_duration_sec"] = float(probed_title)
    if want_loop and title_dur > 1e-6:
        span = max(0.0, title_dur - t_sec)
        max_duration_sec = max(0.05, min(span, max(0.0, float(scene_duration) - t_sec)))
    else:
        max_duration_sec = max(
            0.05,
            float(raw.get("sfx_max_duration_sec", raw.get("max_duration_sec", 0.8))),
        )
    atempo_raw = raw.get("sfx_atempo", raw.get("atempo", raw.get("sfx_speed")))
    sfx_atempo = float(atempo_raw) if atempo_raw is not None else 1.0
    ev: dict = {
        "path": abs_path,
        "t_sec": t_sec,
        "gain_db": gain_db,
        "max_duration_sec": max_duration_sec,
        "label": "scene_title",
        "sfx_atempo": sfx_atempo,
    }
    if want_loop and title_dur > 1e-6:
        ev["loop"] = True
    return [ev]


def _scene_canvas_height_from_cfg(scene: dict) -> int:
    c = scene.get("canvas")
    if isinstance(c, dict):
        try:
            return max(64, int(c.get("height", 720)))
        except (TypeError, ValueError):
            pass
    return 720


def _hook_sfx_flat_side_explicitly_off(cfg_h: dict[str, Any], side: str) -> bool:
    """分镜钩配置里该侧音效是否显式关闭（须优先于 ``hook_sfx`` 嵌套与根级默认合并结果）。

    约定：键存在且值为 ``None``、``False``、或空字符串时，视为「不要该侧音效」，不再读其它同侧路径键。
    """
    assert side in ("enter", "exit")
    key = "sfx_enter" if side == "enter" else "sfx_exit"
    if key not in cfg_h:
        return False
    v = cfg_h[key]
    if v is False:
        return True
    if v is None:
        return True
    if isinstance(v, str) and not str(v).strip():
        return True
    return False


def _hotword_merged_sfx_explicitly_off(merged: dict[str, Any]) -> bool:
    """热词条与 ``hotwords_defaults`` 合并后，词级 ``sfx`` / ``sfx_path`` 是否显式关闭（不再叠音效、也不回落默认）。"""
    for key in ("sfx", "sfx_path"):
        if key not in merged:
            continue
        v = merged[key]
        if v is False:
            return True
        if v is None:
            return True
        if isinstance(v, str) and not str(v).strip():
            return True
    return False


def parse_hotword_sfx_events(scene: dict, root: Path, library_dir: Path) -> list[dict]:
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return []
    hd_defs = scene.get("hotwords_defaults")
    if not isinstance(hd_defs, dict):
        hd_defs = scene.get("hotword_defaults")
    if not isinstance(hd_defs, dict):
        hd_defs = {}
    d_hw = scene.get("_hotword_resolve_duration_sec")
    if d_hw is None:
        d_hw = float(scene.get("_subtitle_speech_duration", 0.0) or 0.0)
    else:
        d_hw = float(d_hw)
    precompute_hotword_array_order_windows(scene, d_hw)
    canvas_h = _scene_canvas_height_from_cfg(scene)
    scene_idx_mg = int(scene.get("_hotword_sfx_scene_idx", 0))
    events: list[dict] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        merged = merge_hotword_item(scene, item)
        # 画中全幅 media（默认或显式 media_fill_canvas=true）不叠热词音效，避免与全屏画面抢听感；小框 media 与纯文案热词仍可走 sfx
        if (
            not str(merged.get("text", "")).strip()
            and hotword_item_declares_media(merged)
            and hotword_media_row_is_center(merged)
            and hotword_center_media_fill_canvas(merged, hd_defs)
        ):
            continue

        parent_sm = str(merged.get("subtitle_match", "")).strip()
        has_group = isinstance(merged.get("media_group"), list) and any(
            str(x or "").strip() for x in (merged.get("media_group") or [])
        )
        # 父级无 subtitle_match、仅子项写：按格用子项口播窗叠 sfx；勿再用父级（空 match）解窗，否则会落在正文起点误触发
        if has_group and not hotword_center_media_fill_canvas(merged, hd_defs) and not parent_sm:
            group_entries = resolve_hotword_media_group_entries(
                scene, merged, scene_idx=scene_idx_mg, canvas_h=canvas_h, hd0=hd_defs
            )
            use_per_cell = any(str(e.get("subtitle_match", "")).strip() for e in group_entries)
            if use_per_cell:
                body_fb = hotword_body_timeline_window(scene, d_hw)
                for ci, ent in enumerate(group_entries):
                    synth = {**merged, **_synthetic_timing_item_for_media_group_cell(merged, ent)}
                    mo = _match_occurrence_for_media_group_cell(
                        scene, merged, group_entries, ci, ent, idx
                    )
                    synth["subtitle_match_occurrence"] = mo
                    synth["match_occurrence"] = mo
                    for k in (
                        "sfx",
                        "sfx_path",
                        "sfx_gain_db",
                        "sfx_max_duration_sec",
                        "gain_db",
                        "max_duration_sec",
                    ):
                        if k not in ent:
                            continue
                        if k in ("sfx", "sfx_path") and not str(ent.get(k, "") or "").strip():
                            continue
                        synth[k] = ent[k]
                    if _hotword_merged_sfx_explicitly_off(synth):
                        continue
                    _sfx_raw = synth.get(
                        "sfx", synth.get("sfx_path", synth.get("path", ""))
                    )
                    if _sfx_raw is None or _sfx_raw is False:
                        continue
                    raw_path = str(_sfx_raw).strip()
                    if not raw_path:
                        continue
                    abs_path = (root / raw_path).resolve()
                    if not abs_path.is_file():
                        lib_path = (library_dir / raw_path).resolve()
                        if lib_path.is_file():
                            abs_path = lib_path
                        else:
                            print(
                                f"警告: hotwords[{idx}] media_group[{ci}] 音效不存在 {raw_path}，已跳过",
                                file=sys.stderr,
                            )
                            continue
                    start = resolve_hotword_sfx_start(synth, scene, d_hw, hotword_raw_index=idx)
                    events.append(
                        {
                            "path": abs_path,
                            "t_sec": start,
                            "gain_db": float(
                                synth.get("sfx_gain_db", synth.get("gain_db", -10.0))
                            ),
                            "max_duration_sec": max(
                                0.05,
                                float(
                                    synth.get(
                                        "sfx_max_duration_sec",
                                        synth.get("max_duration_sec", 0.8),
                                    )
                                ),
                            ),
                            "label": str(ent.get("subtitle_match", "")).strip()
                            or f"media_group[{idx}][{ci}]",
                        }
                    )
                continue

        if _hotword_merged_sfx_explicitly_off(merged):
            continue
        _hw_sfx_raw = merged.get(
            "sfx", merged.get("sfx_path", merged.get("path", ""))
        )
        if _hw_sfx_raw is None or _hw_sfx_raw is False:
            continue
        raw_path = str(_hw_sfx_raw).strip()
        if not raw_path:
            continue
        abs_path = (root / raw_path).resolve()
        if not abs_path.is_file():
            lib_path = (library_dir / raw_path).resolve()
            if lib_path.is_file():
                abs_path = lib_path
            else:
                print(f"警告: hotwords[{idx}] 音效不存在 {raw_path}，已跳过", file=sys.stderr)
                continue
        start = resolve_hotword_sfx_start(merged, scene, d_hw, hotword_raw_index=idx)
        events.append(
            {
                "path": abs_path,
                "t_sec": start,
                "gain_db": float(merged.get("sfx_gain_db", merged.get("gain_db", -10.0))),
                "max_duration_sec": max(
                    0.05,
                    float(merged.get("sfx_max_duration_sec", merged.get("max_duration_sec", 0.8))),
                ),
                "label": str(merged.get("text", merged.get("label", ""))).strip(),
            }
        )
    return events


def _resolve_hook_sfx_audio_path(
    raw_path: str, root: Path, library_dir: Path, warn_label: str
) -> Path | None:
    raw_path = str(raw_path).strip()
    if not raw_path:
        return None
    abs_path = (root / raw_path).resolve()
    if abs_path.is_file():
        return abs_path
    lib_path = (library_dir / raw_path).resolve()
    if lib_path.is_file():
        return lib_path
    print(f"警告: {warn_label} 音效不存在 {raw_path}，已跳过", file=sys.stderr)
    return None


def _hook_sfx_one_side_from_cfg(
    cfg_h: dict[str, Any], side: str
) -> tuple[str | None, float, float, float]:
    """解析单侧：path, gain_db, max_duration_sec, offset_sec。"""
    assert side in ("enter", "exit")
    gain_def = -10.0
    dur_def = 0.8
    if _hook_sfx_flat_side_explicitly_off(cfg_h, side):
        return None, gain_def, dur_def, 0.0
    hs = cfg_h.get("hook_sfx")
    if isinstance(hs, dict):
        blk = hs.get(side)
        if isinstance(blk, dict):
            p = str(blk.get("path", blk.get("sfx", blk.get("audio", "")))).strip()
            if p:
                try:
                    g = float(blk.get("gain_db", blk.get("sfx_gain_db", gain_def)))
                except (TypeError, ValueError):
                    g = gain_def
                try:
                    mx = float(
                        blk.get(
                            "max_duration_sec",
                            blk.get("sfx_max_duration_sec", dur_def),
                        )
                    )
                except (TypeError, ValueError):
                    mx = dur_def
                try:
                    off = float(blk.get("offset_sec", blk.get("sfx_offset_sec", 0.0)))
                except (TypeError, ValueError):
                    off = 0.0
                return p, g, max(0.05, mx), off
        if isinstance(blk, str) and blk.strip():
            return blk.strip(), gain_def, dur_def, 0.0

    if side == "enter":
        keys_path = ("sfx_enter", "hook_sfx_enter", "sfx_on_enter")
        keys_gain = ("sfx_enter_gain_db", "hook_sfx_enter_gain_db")
        keys_dur = ("sfx_enter_max_duration_sec", "hook_sfx_enter_max_duration_sec")
        keys_off = ("sfx_enter_offset_sec", "hook_sfx_enter_offset_sec")
    else:
        keys_path = ("sfx_exit", "hook_sfx_exit", "sfx_on_exit")
        keys_gain = ("sfx_exit_gain_db", "hook_sfx_exit_gain_db")
        keys_dur = ("sfx_exit_max_duration_sec", "hook_sfx_exit_max_duration_sec")
        keys_off = ("sfx_exit_offset_sec", "hook_sfx_exit_offset_sec")

    raw_p: str | None = None
    for k in keys_path:
        v = cfg_h.get(k)
        if v is None:
            continue
        if v is False:
            return None, gain_def, dur_def, 0.0
        if isinstance(v, dict):
            s = str(v.get("path", v.get("sfx", v.get("audio", "")))).strip()
        else:
            s = str(v).strip()
        if s:
            raw_p = s
            break
    if not raw_p:
        return None, gain_def, dur_def, 0.0

    g = gain_def
    for k in keys_gain:
        if cfg_h.get(k) is not None:
            try:
                g = float(cfg_h[k])
            except (TypeError, ValueError):
                pass
            break
    mx = dur_def
    for k in keys_dur:
        if cfg_h.get(k) is not None:
            try:
                mx = max(0.05, float(cfg_h[k]))
            except (TypeError, ValueError):
                pass
            break
    off = 0.0
    for k in keys_off:
        if cfg_h.get(k) is not None:
            try:
                off = float(cfg_h[k])
            except (TypeError, ValueError):
                pass
            break
    return raw_p, g, mx, off


def parse_hook_overlay_sfx_events(
    scene: dict,
    root: Path,
    library_dir: Path,
    scene_duration: float,
) -> list[dict]:
    """按 ``_hook_overlay_plan`` 在叠层开始/结束时刻各叠一条短音效（与 ``mix_audio_with_sfx_events`` 一致）。"""
    plan = scene.get("_hook_overlay_plan")
    if not isinstance(plan, list) or not plan:
        return []
    d = max(0.02, float(scene_duration))
    events: list[dict] = []
    for idx, hk in enumerate(plan):
        if not isinstance(hk, dict):
            continue
        cfg_h = hk.get("cfg") if isinstance(hk.get("cfg"), dict) else {}
        try:
            st = float(hk.get("start", 0.0))
            en = float(hk.get("end", 0.0))
        except (TypeError, ValueError):
            continue
        en = min(d, en)
        if en <= st + 1e-4:
            continue
        hid = str(hk.get("id", "") or f"hook_{idx}").strip() or f"hook_{idx}"

        rp, gg, mx, off = _hook_sfx_one_side_from_cfg(cfg_h, "enter")
        if rp and not hk.get("_suppress_hook_enter_sfx"):
            ap = _resolve_hook_sfx_audio_path(rp, root, library_dir, f"钩子 {hid} 入场")
            if ap is not None:
                t_sec = st + off
                t_sec = max(0.0, min(d - 0.02, t_sec))
                events.append(
                    {
                        "path": ap,
                        "t_sec": t_sec,
                        "gain_db": float(gg),
                        "max_duration_sec": float(mx),
                        "label": f"hook:{hid}:enter",
                    }
                )

        rp, gg, mx, off = _hook_sfx_one_side_from_cfg(cfg_h, "exit")
        if rp and not hk.get("_suppress_hook_exit_sfx"):
            ap = _resolve_hook_sfx_audio_path(rp, root, library_dir, f"钩子 {hid} 离场")
            if ap is not None:
                t_sec = en + off
                t_sec = max(0.0, min(d - 0.02, t_sec))
                events.append(
                    {
                        "path": ap,
                        "t_sec": t_sec,
                        "gain_db": float(gg),
                        "max_duration_sec": float(mx),
                        "label": f"hook:{hid}:exit",
                    }
                )
    return events


def _sfx_atempo_filter_fragment(tempo: float) -> str:
    """ffmpeg atempo 链；单段 0.5～2.0，更大倍数用多段串联。>1 表示更快、更急促。"""
    t = float(tempo)
    if t <= 0 or abs(t - 1.0) < 1e-5:
        return ""
    t = max(0.25, min(8.0, t))
    parts: list[str] = []
    x = t
    while x > 2.0 + 1e-9:
        parts.append("atempo=2.0")
        x /= 2.0
    while x < 0.5 - 1e-9:
        parts.append("atempo=0.5")
        x /= 0.5
    if abs(x - 1.0) > 1e-5:
        parts.append(f"atempo={x:.6f}".rstrip("0").rstrip("."))
    return ",".join(parts)


def mix_narration_with_sfx(
    narr_path: Path,
    sfx_path: Path,
    out_path: Path,
    sfx_gain_db: float,
    max_sfx_seconds: float,
) -> None:
    """旁白全长保留，SFX 仅取开头一段以较低电平叠在起镜处。"""
    dur = min(float(max_sfx_seconds), 4.0)
    fc = (
        f"[1:a]atrim=start=0:duration={dur:.4f},asetpts=PTS-STARTPTS,"
        f"volume={sfx_gain_db:.2f}dB[sfx];"
        "[0:a][sfx]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
    )
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(narr_path),
            "-i",
            str(sfx_path),
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_path),
        ],
    )


def mix_audio_with_sfx_events(base_audio_path: Path, events: list[dict], out_path: Path) -> None:
    """在一条场景时间线上叠多个定时短音效事件。支持 `loop`：对输入 `-stream_loop -1` 后按 `max_duration_sec` 截断。
    支持 `sfx_atempo`：在截断前变速（>1 更快）。"""
    if not events:
        shutil.copy2(base_audio_path, out_path)
        return
    inputs = ["-i", str(base_audio_path)]
    event_filters: list[str] = []
    mix_inputs = ["[0:a]"]
    for idx, ev in enumerate(events, start=1):
        max_duration = max(0.05, float(ev["max_duration_sec"]))
        tempo = float(ev.get("sfx_atempo", ev.get("atempo", 1.0)) or 1.0)
        tempo = max(0.25, min(8.0, tempo))
        loop_flag = bool(ev.get("loop") or ev.get("sfx_loop"))
        if loop_flag:
            sfx_p = Path(ev["path"])
            slen = max(0.04, ffprobe_duration(sfx_p))
            # 有限次循环 + atrim，避免 -stream_loop -1 与部分 ffmpeg 组合下 atrim 拖尾
            need_src_sec = max_duration * tempo * 1.35 + slen
            loop_times = int(math.ceil(need_src_sec / slen)) + 3
            loop_times = max(1, min(1_000_000, loop_times))
            inputs.extend(["-stream_loop", str(loop_times)])
        inputs.extend(["-i", str(ev["path"])])
        delay_ms = max(0, int(round(float(ev["t_sec"]) * 1000.0)))
        atf = _sfx_atempo_filter_fragment(tempo)
        pre = f"{atf}," if atf else ""
        fade_d = 0.028
        fd = max(0.0, max_duration - fade_d)
        fade_part = f",afade=t=out:st={fd:.4f}:d={fade_d:.4f}" if loop_flag else ""
        event_filters.append(
            f"[{idx}:a]{pre}atrim=start=0:duration={max_duration:.4f},asetpts=PTS-STARTPTS{fade_part},"
            f"volume={float(ev['gain_db']):.2f}dB,adelay={delay_ms}:all=1[sfx{idx}]"
        )
        mix_inputs.append(f"[sfx{idx}]")
    fc = ";".join(event_filters + [f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=first:dropout_transition=0:normalize=0[outa]"])
    run(
        [
            ffmpeg_bin(),
            "-y",
            *inputs,
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_path),
        ]
    )


def _merge_time_intervals(
    intervals: list[tuple[float, float]],
    total_dur: float,
) -> list[tuple[float, float]]:
    """合并重叠区间并夹到 [0, total_dur]。"""
    iv = []
    for a, b in intervals:
        try:
            a, b = float(a), float(b)
        except (TypeError, ValueError):
            continue
        a = max(0.0, a)
        b = min(float(total_dur), b)
        if b > a + 1e-5:
            iv.append((a, b))
    if not iv:
        return []
    iv.sort(key=lambda x: x[0])
    out: list[tuple[float, float]] = []
    for a, b in iv:
        if out and a <= out[-1][1] + 1e-4:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _bgm_linear_gain_expr_for_mute_zones(
    merged_iv: list[tuple[float, float]],
) -> str:
    """FFmpeg volume 线性增益表达式：区间内≈静音，区间外 1.0。"""
    if not merged_iv:
        return "1"
    expr = "1"
    for a, b in reversed(merged_iv):
        expr = f"if(between(t\\,{a:.6f}\\,{b:.6f}),0.001,{expr})"
    return expr


def _bridge_after_bgm_mute_interval_sec(
    scene: dict,
    root: Path,
    bridge_timeline_start: float,
) -> tuple[float, float] | None:
    """
    过渡素材播放时段内在总时间轴上压低全局 BGM 的区间（仅 **core** 编码时长，不含 pause_after 尾段）。

    默认 ``mute_bgm`` 为 true（或未写）；``mute_bgm: false`` 时不返回区间。
    """
    br = scene.get("bridge_after")
    if not isinstance(br, dict):
        return None
    if br.get("mute_bgm") is False:
        return None
    rel = _bridge_after_video_rel(br)
    if not rel:
        return None
    src = (root / rel).resolve()
    if not src.is_file():
        return None
    core = compute_bridge_core_duration_sec(br, src, root)
    if core <= 1e-6:
        return None
    return (bridge_timeline_start, bridge_timeline_start + core)


def collect_global_bgm_mute_intervals(
    jobs_ordered: list[dict],
    scenes: list[dict],
    bridge_by_scene: dict[int, tuple[Any, Any, float]],
    narr_dur: float,
    root: Path,
) -> list[tuple[float, float]]:
    """按成片拼接顺序，把各镜 ``_hook_overlay_plan`` 内需压低 BGM 的窗、以及 ``bridge_after`` 默认静音窗映射到总时间轴。"""
    raw: list[tuple[float, float]] = []
    t_off = 0.0
    for job in jobs_ordered:
        idx = int(job["scene_idx"])
        if idx < 0 or idx >= len(scenes):
            t_off += float(job.get("duration", 0.0))
            continue
        sc = scenes[idx]
        dur = float(job["duration"])
        plan = sc.get("_hook_overlay_plan")
        if isinstance(plan, list):
            for w in plan:
                if not isinstance(w, dict):
                    continue
                cfg_h = w.get("cfg") if isinstance(w.get("cfg"), dict) else {}
                if not _hook_should_mute_bgm(cfg_h):
                    continue
                try:
                    ws = float(w.get("start", 0.0))
                    we = float(w.get("end", 0.0))
                except (TypeError, ValueError):
                    continue
                if we <= ws + 1e-4:
                    continue
                raw.append((t_off + ws, t_off + we))
        t_off += dur
        if idx in bridge_by_scene:
            biv = _bridge_after_bgm_mute_interval_sec(sc, root, t_off)
            if biv is not None:
                raw.append(biv)
            t_off += float(bridge_by_scene[idx][2])
    return _merge_time_intervals(raw, narr_dur)


def mix_audio_with_bgm(
    narr_path: Path,
    bgm_path: Path,
    out_path: Path,
    bgm_gain_db: float,
    loop_bgm: bool,
    fade_in_sec: float,
    fade_out_sec: float,
    ducking_cfg: dict | None = None,
    *,
    bgm_mute_intervals: list[tuple[float, float]] | None = None,
) -> None:
    """全局背景音乐 bed；可选 sidechain ducking；可选在总时间轴若干段将 BGM 压低（钩素材与口播同轨时）。"""
    narr_dur = ffprobe_duration(narr_path)
    if narr_dur <= 0:
        raise RuntimeError("旁白总时长无效，无法混入 BGM")
    fade_out_start = max(0.0, narr_dur - max(0.0, fade_out_sec))
    bgm_chain = (
        f"[1:a]atrim=start=0:duration={narr_dur:.4f},asetpts=PTS-STARTPTS,"
        f"volume={bgm_gain_db:.2f}dB"
    )
    if fade_in_sec > 1e-6:
        bgm_chain += f",afade=t=in:st=0:d={fade_in_sec:.4f}"
    if fade_out_sec > 1e-6:
        bgm_chain += f",afade=t=out:st={fade_out_start:.4f}:d={fade_out_sec:.4f}"
    mute_iv = _merge_time_intervals(bgm_mute_intervals or [], narr_dur)
    if mute_iv:
        gain_expr = _bgm_linear_gain_expr_for_mute_zones(mute_iv)
        bgm_chain += f",volume=volume='{gain_expr}':eval=frame"
    bgm_chain += "[bgmbase]"
    if ducking_cfg and ducking_cfg.get("enabled"):
        threshold = float(ducking_cfg.get("threshold", 0.03))
        ratio = float(ducking_cfg.get("ratio", 8.0))
        attack_ms = float(ducking_cfg.get("attack_ms", 20.0))
        release_ms = float(ducking_cfg.get("release_ms", 280.0))
        makeup = float(ducking_cfg.get("makeup", 1.0))
        knee = float(ducking_cfg.get("knee", 2.828))
        fc = (
            f"{bgm_chain};"
            f"[bgmbase][0:a]sidechaincompress="
            f"threshold={threshold:.4f}:ratio={ratio:.2f}:attack={attack_ms:.1f}:release={release_ms:.1f}:makeup={makeup:.2f}:knee={knee:.3f}"
            f"[bgmduck];"
            "[0:a][bgmduck]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
        )
    else:
        fc = (
            f"{bgm_chain};"
            "[0:a][bgmbase]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
        )
    cmd = [ffmpeg_bin(), "-y", "-i", str(narr_path)]
    if loop_bgm:
        cmd.extend(["-stream_loop", "-1"])
    cmd.extend(
        [
            "-i",
            str(bgm_path),
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_path),
        ]
    )
    run(cmd)


def subtract_narration_from_mix(
    mixed_path: Path,
    narration_path: Path,
    out_path: Path,
) -> None:
    """从最终混音中减去口播，得到「其他声音」轨（BGM/SFX/素材原声等）。"""
    fc = (
        "[0:a]aresample=48000,aformat=channel_layouts=stereo[mx];"
        "[1:a]aresample=48000,aformat=channel_layouts=stereo[nr];"
        "[mx][nr]amix=inputs=2:weights='1 -1':duration=first:normalize=0:dropout_transition=0[outa]"
    )
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(mixed_path),
            "-i",
            str(narration_path),
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_path),
        ]
    )


def export_audio_sidecar(src_path: Path, out_path: Path, fmt: str) -> None:
    """导出音频 sidecar：m4a 直接复制；wav 转 PCM。"""
    f = str(fmt or "m4a").strip().lower() or "m4a"
    if f == "m4a":
        shutil.copy2(src_path, out_path)
        return
    if f == "wav":
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(src_path),
                "-vn",
                "-c:a",
                "pcm_s16le",
                str(out_path),
            ]
        )
        return
    raise SystemExit(f"render.audio_tracks.sidecar_format 仅支持 m4a/wav，当前为: {fmt}")


def cleanup_non_narration_sidecars(out_dir: Path, stem: str) -> None:
    """删除历史遗留 sidecar，避免 narration_only 模式下误判为新导出。"""
    for ext in ("m4a", "wav"):
        for suffix in ("full_mix", "other", "narration"):
            p = out_dir / f"{stem}_{suffix}.{ext}"
            try:
                p.unlink(missing_ok=True)
            except OSError:
                pass


def parse_scene_bgm_segment(scene: dict, root: Path) -> dict | None:
    """
    分镜级 BGM：bgm_segment.path 有效时，该镜时间轴内使用此文件替代全局 bed。
    gain_db 缺省沿用全局；loop 默认 true。
    显式 ``path: null`` / ``false`` 时该镜 bed 为静音（不回落根级全局曲）。
    """
    raw = scene.get("bgm_segment")
    if not isinstance(raw, dict):
        return None
    if "path" in raw:
        pv = raw.get("path")
        if pv is None or pv is False:
            gain_key = raw.get("gain_db")
            return {
                "path": None,
                "gain_db": None if gain_key is None else float(gain_key),
                "loop": bool(raw.get("loop", True)),
                "_silence_only": True,
            }
    path_raw = raw.get("path")
    path_s = _norm_cfg_rel_str(path_raw)
    if not path_s:
        return None
    p = Path(_resolve_path_like(root, path_s))
    if not p.is_file():
        print(
            f"警告: 场景 bgm_segment 文件不存在 {p}，该镜将回退全局 bed；若无全局曲则为静音",
            file=sys.stderr,
        )
        return None
    gain_key = raw.get("gain_db")
    return {
        "path": p,
        "gain_db": None if gain_key is None else float(gain_key),
        "loop": bool(raw.get("loop", True)),
    }


def scenes_have_bgm_segment_override(scenes: list[dict], root: Path) -> bool:
    return any(parse_scene_bgm_segment(sc, root) is not None for sc in scenes)


def render_bgm_stem_clip(
    bgm_path: Path,
    duration: float,
    out: Path,
    gain_db: float,
    loop: bool,
) -> None:
    """截取或循环铺满 duration 秒，并施加 volume（dB）。"""
    dur = max(0.05, float(duration))
    cmd = [ffmpeg_bin(), "-y"]
    if loop:
        cmd.extend(["-stream_loop", "-1"])
    cmd.extend(
        [
            "-i",
            str(bgm_path),
            # 部分 WAV 带嵌入封面（mjpeg 子流）；不映射则 ffmpeg 会尝试把视频写进 m4a 导致失败
            "-map",
            "0:a:0",
            "-t",
            str(dur),
            "-af",
            f"volume={gain_db:.2f}dB",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )
    run(cmd)


def render_silence_bgm_stem(duration: float, out: Path) -> None:
    dur = max(0.05, float(duration))
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=stereo",
            "-t",
            str(dur),
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )


def merge_two_audio_acrossfade(left: Path, right: Path, crossfade_sec: float, out: Path) -> None:
    d0 = ffprobe_duration(left)
    d1 = ffprobe_duration(right)
    t = max(0.0, float(crossfade_sec))
    t = min(t, d0 * 0.45, d1 * 0.45)
    if t < 0.03:
        concat_audios([left, right], out)
        return
    fc = f"[0:a][1:a]acrossfade=d={t:.4f}:c1=tri:c2=tri[aout]"
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(left),
            "-i",
            str(right),
            "-filter_complex",
            fc,
            "-map",
            "[aout]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )


def segment_boundary_crossfade_sec(
    scenes: list[dict],
    boundary_idx: int,
    global_default: float,
    dur_left: float,
    dur_right: float,
) -> float:
    """boundary_idx 与 boundary_idx+1 之间的 crossfade 秒数；0 表示硬切。"""
    ra = scenes[boundary_idx].get("bgm_segment")
    rb = scenes[boundary_idx + 1].get("bgm_segment")
    ra = ra if isinstance(ra, dict) else {}
    rb = rb if isinstance(rb, dict) else {}
    cand: list[float] = []
    if global_default > 1e-6:
        cand.append(global_default)
    for key in ("crossfade_out_sec", "crossfade_sec"):
        if key in ra and ra[key] is not None:
            v = float(ra[key])
            if v > 1e-6:
                cand.append(v)
    for key in ("crossfade_in_sec", "crossfade_sec"):
        if key in rb and rb[key] is not None:
            v = float(rb[key])
            if v > 1e-6:
                cand.append(v)
    if not cand:
        return 0.0
    t = min(cand)
    t = min(t, float(dur_left) * 0.45, float(dur_right) * 0.45)
    return max(0.0, t)


def append_silence_to_audio_end(src: Path, pad_sec: float, out: Path) -> None:
    ps = max(0.0, float(pad_sec))
    if ps < 0.008:
        shutil.copy2(src, out)
        return
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
            "-af",
            f"apad=pad_dur={ps:.4f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )


def trim_audio_to_max_duration(src: Path, max_dur: float, out: Path) -> None:
    md = max(0.05, float(max_dur))
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
            "-af",
            f"atrim=start=0:duration={md:.4f},asetpts=PTS-STARTPTS",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out),
        ]
    )


def merge_bgm_stems_with_crossfade(
    stems: list[Path],
    scenes: list[dict],
    scene_durations: list[float],
    global_crossfade_sec: float,
    work: Path,
    tag: str,
) -> Path:
    """拼接分镜 BGM stem；可选镜间 acrossfade，并用静音补齐/截断到总时长。"""
    n = len(stems)
    d_total = float(sum(scene_durations))
    if n == 0:
        raise SystemExit("内部错误: BGM stem 为空")
    if n == 1:
        acc = stems[0]
    else:
        stem_set = set(stems)
        boundary_ts = [
            segment_boundary_crossfade_sec(
                scenes,
                b,
                global_crossfade_sec,
                scene_durations[b],
                scene_durations[b + 1],
            )
            for b in range(n - 1)
        ]
        use_cf = sum(boundary_ts) > 1e-6
        acc = stems[0]
        for i in range(1, n):
            out_m = work / f"{tag}_cf_{i:03d}.m4a"
            ti = boundary_ts[i - 1]
            if use_cf and ti > 0.02:
                merge_two_audio_acrossfade(acc, stems[i], ti, out_m)
            else:
                concat_audios([acc, stems[i]], out_m)
            if acc not in stem_set and acc.is_file():
                try:
                    acc.unlink()
                except OSError:
                    pass
            acc = out_m
    length = ffprobe_duration(acc)
    if d_total - length > 0.06:
        padded = work / f"{tag}_pad.m4a"
        append_silence_to_audio_end(acc, d_total - length, padded)
        if acc not in set(stems) and acc.is_file():
            try:
                acc.unlink()
            except OSError:
                pass
        acc = padded
    elif length - d_total > 0.08:
        trimmed = work / f"{tag}_trim.m4a"
        trim_audio_to_max_duration(acc, d_total, trimmed)
        if acc not in set(stems) and acc.is_file():
            try:
                acc.unlink()
            except OSError:
                pass
        acc = trimmed
    return acc


def apply_bgm_bed_terminal_fades(
    bed_in: Path,
    bed_out: Path,
    total_duration: float,
    fade_in_sec: float,
    fade_out_sec: float,
) -> None:
    """整条 BGM 时间轴的首尾淡入淡出（拼接分镜 bed 之后）。"""
    fin = max(0.0, float(fade_in_sec))
    fout = max(0.0, float(fade_out_sec))
    td = max(0.05, float(total_duration))
    if fin <= 1e-6 and fout <= 1e-6:
        shutil.copy2(bed_in, bed_out)
        return
    fade_out_start = max(0.0, td - fout)
    filt_parts = [f"atrim=start=0:duration={td:.4f},asetpts=PTS-STARTPTS"]
    if fin > 1e-6:
        filt_parts.append(f"afade=t=in:st=0:d={fin:.4f}")
    if fout > 1e-6:
        filt_parts.append(f"afade=t=out:st={fade_out_start:.4f}:d={fout:.4f}")
    fc = "[0:a]" + ",".join(filt_parts) + "[aout]"
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(bed_in),
            "-filter_complex",
            fc,
            "-map",
            "[aout]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(bed_out),
        ]
    )


def build_stitched_scene_bgm_bed(
    scenes: list[dict],
    scene_durations: list[float],
    bgm_parsed: dict,
    root: Path,
    work: Path,
) -> Path:
    """
    按分镜时长顺序拼接 BGM：有 bgm_segment 的镜用分镜轨；否则用全局曲；无全局曲则为静音 stem。
    镜间可用 bgm.segment_crossfade_sec 与分镜内 crossfade_in/out_sec 做短 acrossfade。
    """
    if len(scenes) != len(scene_durations):
        raise SystemExit("内部错误: scenes 与 scene_durations 长度不一致")
    global_path: Path | None = bgm_parsed.get("path")
    default_gain = float(bgm_parsed["gain_db"])
    default_loop = bool(bgm_parsed["loop"])
    xf = float(bgm_parsed.get("segment_crossfade_sec", 0.0))
    stems: list[Path] = []
    for i, (sc, dur) in enumerate(zip(scenes, scene_durations)):
        stem = work / f"_bgm_scene_{i:03d}.m4a"
        stems.append(stem)
        seg = parse_scene_bgm_segment(sc, root)
        if seg is not None:
            if seg.get("_silence_only"):
                render_silence_bgm_stem(dur, stem)
            else:
                gain = default_gain if seg["gain_db"] is None else float(seg["gain_db"])
                render_bgm_stem_clip(seg["path"], dur, stem, gain, seg["loop"])
        elif global_path is not None:
            render_bgm_stem_clip(global_path, dur, stem, default_gain, default_loop)
        else:
            render_silence_bgm_stem(dur, stem)
    raw_stitched = merge_bgm_stems_with_crossfade(
        stems,
        scenes,
        scene_durations,
        xf,
        work,
        "_bgm_merge",
    )
    faded = work / "_bgm_stitched_faded.m4a"
    apply_bgm_bed_terminal_fades(
        raw_stitched,
        faded,
        sum(float(d) for d in scene_durations),
        float(bgm_parsed["fade_in_sec"]),
        float(bgm_parsed["fade_out_sec"]),
    )
    stem_set = set(stems)
    if raw_stitched not in stem_set and raw_stitched.is_file():
        try:
            raw_stitched.unlink()
        except OSError:
            pass
    return faded


def static_crop_filter(
    width: int,
    height: int,
    fps: int,
    scale_factor: float,
) -> str:
    """封面式裁切：无时间变量，画面不漂移（与 motion_crop_filter 相对）。"""
    sw = int(width * scale_factor)
    sh = int(height * scale_factor)
    return (
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:(in_w-out_w)/2:(in_h-out_h)/2,"
        f"setsar=1,fps={fps}"
    )


def motion_crop_filter(
    width: int,
    height: int,
    fps: int,
    duration: float,
    scene_idx: int,
    scale_factor: float,
) -> str:
    sw = int(width * scale_factor)
    sh = int(height * scale_factor)
    progress = f"min(max(t/{max(duration, 0.001):.3f},0),1)"
    mode = scene_idx % 4
    if mode == 0:
        x_expr = f"(in_w-out_w)*{progress}"
        y_expr = "(in_h-out_h)/2"
    elif mode == 1:
        x_expr = f"(in_w-out_w)*(1-{progress})"
        y_expr = "(in_h-out_h)/2"
    elif mode == 2:
        x_expr = "(in_w-out_w)/2"
        y_expr = f"(in_h-out_h)*{progress}"
    else:
        x_expr = "(in_w-out_w)/2"
        y_expr = f"(in_h-out_h)*(1-{progress})"
    return (
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height}:'{x_expr}':'{y_expr}',"
        f"setsar=1,fps={fps}"
    )


def even_int(value: float) -> int:
    num = max(2, int(round(value)))
    return num if num % 2 == 0 else num - 1


def build_foreground_visual_filter(
    width: int,
    height: int,
    fps: int,
    duration: float,
    scene_idx: int,
    scale_factor: float,
    fit_mode: str = "cover",
    foreground_scale: float = 1.0,
    motion_mode: str = "pan",
) -> str:
    mode = str(fit_mode or "cover").strip().lower()
    if mode in ("stretch", "fill", "force_fill", "full"):
        # 拉伸至精确画布 WxH，不保留宽高比；无黑边、无 cover 式放大裁切
        return f"scale={width}:{height}:flags=bilinear,setsar=1,fps={fps}"
    if mode == "contain":
        scale = max(0.2, min(1.0, float(foreground_scale)))
        target_w = even_int(width * scale)
        target_h = even_int(height * scale)
        return (
            f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
            f"setsar=1,fps={fps}"
        )
    m = str(motion_mode or "pan").strip().lower()
    if m in ("static", "none", "still", "off", "false", "no"):
        return static_crop_filter(width, height, fps, scale_factor)
    return motion_crop_filter(width, height, fps, duration, scene_idx, scale_factor)


def resolve_assets_motion_mode(scene: dict) -> str:
    """主轨 `assets.motion`：`pan` 为默认平移动效，`static` 等为静止画面。"""
    assets = scene.get("assets")
    raw = ""
    if isinstance(assets, dict):
        raw = str(assets.get("motion") or assets.get("image_motion") or "").strip().lower()
    if not raw:
        raw = str(scene.get("motion") or "").strip().lower()
    if raw in ("static", "none", "still", "off", "false", "no"):
        return "static"
    return "pan"


def build_transition_vf(
    base_vf: str,
    duration: float,
    fade_seconds: float,
    *,
    clip_fade_in: bool = True,
) -> str:
    """在滤镜链上叠加淡入淡出。`fade=t=in` 从黑场起算，会弄脏 t=0 首帧（压暗底图/背景色）。

    **首镜（scene_idx==0）**应传 ``clip_fade_in=False``：成片从第一帧直接进入，无片头淡入。
    **第二镜及以后**传 ``clip_fade_in=True``：片头淡入 + 片尾淡出，与上一镜片尾衔接成镜间过渡。

    用于「整段已合成画面」的最后一遍（叠字幕/热词）时，首镜同样只保留片尾 `fade=t=out`，避免片头从黑淡入盖住 background。
    """
    if fade_seconds <= 0:
        return base_vf
    span = max(0.0, min(fade_seconds, duration / 2))
    fade_out_start = max(0.0, duration - span)
    if not clip_fade_in:
        return f"{base_vf},fade=t=out:st={fade_out_start:.3f}:d={span:.3f}"
    return (
        f"{base_vf},"
        f"fade=t=in:st=0:d={span:.3f},"
        f"fade=t=out:st={fade_out_start:.3f}:d={span:.3f}"
    )


def resolve_scene_overlay_text_dict(scene: dict) -> dict | None:
    """分镜叠字：以 `scene_title` 为准；仅当未写 `scene_title` 时回退读取旧键 `overlay_text`。"""
    st = scene.get("scene_title")
    if isinstance(st, dict):
        return st
    ot = scene.get("overlay_text")
    if isinstance(ot, dict):
        return ot
    return None


def scene_title_sfx_cache_token(scene: dict) -> str:
    """写入音频缓存指纹：区分打字机逐字音效与循环叠音等策略，避免改混音逻辑后仍命中旧 timeline。"""
    ov = resolve_scene_overlay_text_dict(scene)
    if not isinstance(ov, dict):
        return ""
    sfx = str(ov.get("sfx", ov.get("sfx_path", ov.get("audio", "")))).strip()
    if not sfx:
        return ""
    text = str(ov.get("text", "")).strip()
    tw = bool(ov.get("typewriter") or ov.get("animate_typewriter"))
    loop = bool(ov.get("sfx_loop") or ov.get("loop_sfx"))
    step = ov.get("typewriter_step_sec", ov.get("typewriter_char_sec"))
    atp = ov.get("sfx_atempo", ov.get("atempo", ov.get("sfx_speed")))
    _boost = ov.get("sfx_typewriter_boost_db")
    rhythm = str(ov.get("typewriter_rhythm", "natural")).strip().lower()
    return (
        f"title_sfx_v4|tw={int(tw)}|loop={int(loop)}|nchar={len(text)}|"
        f"step={step!s}|atempo={atp!s}|boost={_boost!s}|rhythm={rhythm}|sfx={sfx}"
    )


def shift_subtitle_local_entries(entries: list[dict], offset_sec: float) -> list[dict]:
    """将本镜字幕行整体平移（用于标题先读后正文）。"""
    o = max(0.0, float(offset_sec))
    out: list[dict] = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        out.append(
            {
                **e,
                "start": float(e.get("start", 0.0)) + o,
                "end": float(e.get("end", 0.0)) + o,
            }
        )
    return out


def scene_title_speak_before_intro_sec(scene: dict) -> float:
    """标题先读 + 停顿占用的时间（秒），无则为 0。"""
    v = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
    return max(0.0, v)


def pause_before_body_extra_sec(overlay: dict | None) -> float:
    """标题口播结束至正文口播之间的**额外**静音秒数（与 ``pause_after_title_sec`` 相加）。

    用于「读完后再停一会」；写入 ``_scene_speech_intro_sec`` 与音轨静音，正文热词相对时间轴后移。
    """
    if not isinstance(overlay, dict):
        return 0.0
    raw = overlay.get("pause_before_body_extra_sec")
    if raw is None:
        raw = overlay.get("extra_pause_before_body_sec")
    try:
        v = float(raw if raw is not None else 0.0)
    except (TypeError, ValueError):
        v = 0.0
    return max(0.0, min(15.0, v))


def _scene_title_chars_for_typewriter(text: str) -> list[str]:
    """按 Unicode 码位拆字（中日文标题逐字显隐）。"""
    return list(text)


def _typewriter_rhythm_seed(scene_idx: int, text: str, raw: dict) -> int:
    """确定性种子：同分镜同文案可复现；可选 `typewriter_rhythm_seed` 整数覆盖。"""
    ex = raw.get("typewriter_rhythm_seed")
    if ex is not None and str(ex).strip() != "":
        try:
            return int(ex) % (2**31)
        except (TypeError, ValueError):
            pass
    h = hashlib.sha256(
        f"typewriter_rhythm|{scene_idx}|{text}".encode("utf-8")
    ).hexdigest()
    return int(h[:16], 16) % (2**31)


def _build_typewriter_appear_times(
    chars: list[str],
    tw_start: float,
    tw_end: float,
    step_base: float,
    raw: dict,
    scene_idx: int,
) -> list[float]:
    """每个字「出现」的绝对时刻（长度 n）。字间总时长填满 [tw_start, tw_end]。"""
    n = len(chars)
    win = max(1e-6, float(tw_end) - float(tw_start))
    if n == 1:
        return [float(tw_start)]
    rhythm = str(raw.get("typewriter_rhythm", "natural")).strip().lower()
    if rhythm in ("uniform", "flat", "even", "constant"):
        max_step = win / float(n - 1)
        step = min(float(step_base), max_step)
        return [float(tw_start) + float(j) * step for j in range(n)]

    rng = random.Random(_typewriter_rhythm_seed(scene_idx, "".join(chars), raw))
    punct = set("，。、；：！？,.!?;:")
    weights: list[float] = []
    for i in range(n - 1):
        w = rng.uniform(0.42, 1.22)
        nxt = chars[i + 1]
        prv = chars[i]
        if nxt in punct:
            w += rng.uniform(0.85, 2.5)
        if prv in punct and nxt not in punct:
            w += rng.uniform(0.12, 0.45)
        if prv == " " or nxt == " ":
            w += rng.uniform(0.18, 0.65)
        if rng.random() < 0.085:
            w += rng.uniform(1.1, 3.0)
        if rng.random() < 0.14:
            w *= rng.uniform(0.22, 0.5)
        weights.append(max(0.06, w))
    s = float(sum(weights))
    delays = [win * (w / s) for w in weights]
    appear: list[float] = [float(tw_start)]
    acc = float(tw_start)
    for d in delays:
        acc += d
        appear.append(acc)
    appear[-1] = float(tw_end)
    return appear


def compute_scene_title_typewriter_timing(
    raw: dict,
    scene: dict,
    scene_duration: float,
    *,
    scene_idx: int = 0,
) -> tuple[float, float, int, list[float]] | None:
    """打字机时间窗 + 每个字出现的绝对时刻 `appear_times`（长度 n）。

    `typewriter_rhythm` 默认 `natural`：字间快慢与停顿（标点前略顿、偶发长停、连击加速）；
    设为 `uniform` 时与旧版等步长一致。

    `speak_before_body` 时打字时间窗与 ``_scene_speech_intro_sec``（标题口播 + 停顿 + 可选
    ``pause_before_body_extra_sec``）对齐，不再仅按 ``_scene_title_audio_duration_sec`` 截断。

    ``typewriter_anim_fraction``（默认 0.5）：逐字动画只占用时间窗的前若干比例，整体加快；
    余下时间由最后一屏停留与 tail 消化，减轻「打得慢」。
    """
    if not isinstance(raw, dict):
        return None
    if not (raw.get("typewriter") or raw.get("animate_typewriter")):
        return None
    text = str(raw.get("text", "")).strip()
    if not text:
        return None
    chars = _scene_title_chars_for_typewriter(text)
    n = len(chars)
    if n > 120:
        raise SystemExit(
            f"scene_title 打字机效果单段字数过多（{n}>120），请缩短标题"
        )
    speak_first = bool(raw.get("speak_before_body") or raw.get("narrate_title_first"))
    title_audio_dur = float(scene.get("_scene_title_audio_duration_sec", 0.0) or 0.0)
    intro_sec = (
        scene_title_speak_before_intro_sec(scene) if speak_first else 0.0
    )
    start = float(raw.get("start", raw.get("start_sec", 0.0)))
    end = float(
        raw.get(
            "end",
            raw.get("end_sec", min(3.0, max(0.4, float(scene_duration) * 0.32))),
        )
    )
    start = max(0.0, start)
    end = min(float(scene_duration), max(start + 0.12, end))
    # speak_before_body：打字窗应覆盖「标题段」全长（标题口播 + pause_after_title），
    # 不能仅按 title_audio_dur 截断，否则停顿时整行已被裁掉、最后一字无可见停留。
    if speak_first and intro_sec > 1e-6:
        end = min(float(scene_duration), max(start + 0.12, min(end, intro_sec)))
    elif speak_first and title_audio_dur > 1e-6:
        end = min(float(scene_duration), max(start + 0.12, min(end, title_audio_dur)))
    tw_start = max(0.0, float(start))
    tw_end = min(float(scene_duration), max(tw_start + 0.12, float(end)))
    if speak_first and intro_sec > 1e-6:
        tw_end = min(float(scene_duration), max(tw_start + 0.12, min(tw_end, intro_sec)))
    elif speak_first and title_audio_dur > 1e-6:
        tw_end = min(float(scene_duration), max(tw_start + 0.12, min(tw_end, title_audio_dur)))
    step_base = float(raw.get("typewriter_step_sec", raw.get("typewriter_char_sec", 0.12)))
    step_base = max(0.04, min(0.45, step_base))
    try:
        step_scale = float(raw.get("typewriter_step_scale", 1.0))
    except (TypeError, ValueError):
        step_scale = 1.0
    step_scale = max(0.55, min(1.35, step_scale))
    step_eff = max(0.03, min(0.5, step_base * step_scale))
    try:
        anim_frac = float(
            raw.get("typewriter_anim_fraction", raw.get("typewriter_pace_compress", 0.5))
        )
    except (TypeError, ValueError):
        anim_frac = 0.5
    anim_frac = max(0.12, min(0.98, anim_frac))
    win = max(0.0, float(tw_end) - float(tw_start))
    tw_anim_end = float(tw_start) + max(0.06, win * anim_frac)
    appear_times = _build_typewriter_appear_times(
        chars, tw_start, tw_anim_end, step_eff, raw, scene_idx
    )
    if len(appear_times) != n:
        raise SystemExit("scene_title 打字机 appear_times 长度与字数不一致")
    return (tw_start, tw_end, n, appear_times)


def _append_overlay_typewriter_vf(
    base_vf: str,
    raw: dict,
    text: str,
    duration: float,
    canvas_w: int,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    scene: dict,
) -> str:
    """ASS 字幕逐段前缀：每段时间互不重叠，单帧只一条 Dialogue，避免多层 drawtext 居中重算造成「整行+打字」叠影。"""
    chars = _scene_title_chars_for_typewriter(text)
    if not chars:
        return base_vf
    n = len(chars)
    timing = compute_scene_title_typewriter_timing(raw, scene, duration, scene_idx=scene_idx)
    if timing is None:
        return base_vf
    tw_start, tw_end, n_tim, appear_times = timing
    if n_tim != n or len(appear_times) != n:
        raise SystemExit(f"场景 {scene_idx}: scene_title 打字机字数与计时不一致")
    font_size = int(raw.get("font_size", max(40, min(92, int(canvas_h * 0.041)))))
    font_color = str(raw.get("font_color", "white")).strip() or "white"
    border_w = int(raw.get("border_w", 2))
    box_on = bool(raw.get("box", True))
    segments: list[tuple[float, float, str]] = []
    for k in range(1, n + 1):
        prefix = "".join(chars[:k])
        start_k = appear_times[k - 1]
        if k < n:
            end_k = appear_times[k]
        else:
            end_k = tw_end
        end_k = min(float(duration), max(start_k + 1e-4, end_k))
        segments.append((start_k, end_k, prefix))
    # 最后一字出现在 appear_times[-1]；若等于 tw_end，整行仅 1 帧。延长到 tail / intro 尾以保持可读。
    if segments:
        sk, ek, pfx = segments[-1]
        tail = float(raw.get("typewriter_tail_sec", raw.get("typewriter_hold_sec", 0.45)))
        tail = max(0.12, min(6.0, tail))
        new_ek = min(float(duration), max(ek, sk + tail, tw_end + 0.02))
        sf = bool(raw.get("speak_before_body") or raw.get("narrate_title_first"))
        if sf:
            ie = float(scene.get("_scene_speech_intro_sec", 0.0) or 0.0)
            if ie > 1e-6:
                cfg_end = float(
                    raw.get("end", raw.get("end_sec", ie))
                )
                new_ek = min(
                    float(duration),
                    max(new_ek, min(ie, cfg_end, float(duration))),
                )
        if new_ek > sk + 1e-3:
            segments[-1] = (sk, new_ek, pfx)
    ass_path = work / f"_typewriter_title_{scene_idx:03d}.ass"
    ff = find_font_file()
    font_name = "Source Han Sans CN Heavy"
    fontsdir_extra = ""
    if ff is not None and ff.is_file():
        fontsdir_extra = f":fontsdir='{ffmpeg_escape_path(ff.parent)}'"
    primary_bgr = _overlay_font_color_to_ass_primary(font_color)
    _write_scene_title_typewriter_ass(
        ass_path,
        max(16, int(canvas_w)),
        max(16, int(canvas_h)),
        font_name=font_name,
        font_size=font_size,
        primary_bgr=primary_bgr,
        outline=border_w,
        box_on=box_on,
        segments=segments,
    )
    sub_esc = ffmpeg_escape_path(ass_path.resolve())
    return f"{base_vf},subtitles={sub_esc}{fontsdir_extra}"


def append_overlay_text_vf(
    base_vf: str,
    scene: dict,
    duration: float,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    *,
    canvas_w: int = 1280,
) -> str:
    """
    在 scene 上叠加短时金句（FFmpeg drawtext）。
    配置示例（scenes[] 内）：
      "scene_title": {
        "text": "第一行\\n第二行",
        "start": 0, "end": 2.5,
        "font_size": 68, "font_color": "white",
        "y": "(h-text_h)*0.70",
        "box": true,
        "border_w": 2
      }
    旧键 `overlay_text` 仍兼容，新稿请只用 `scene_title`。
    可选音效（与 `parse_scene_title_sfx_events` 一致）：`sfx` / `sfx_path` / `audio`、`sfx_gain_db`、
    `sfx_max_duration_sec`、可选 `sfx_start_sec`（非循环时默认与画面 `start` 一致）；`sfx_loop` 为 true 时与标题 TTS 等长、默认从 t=0 起（见 `parse_scene_title_sfx_events`）；
    非打字机时可选 `sfx_atempo`（或 `sfx_speed`）叠入前变速。**打字机**（`typewriter`）开启时：忽略 `sfx_loop`/`sfx_atempo`，在逐字时刻各播一次 `sfx`，与画面步长对齐。
    打字机：`typewriter` 或 `animate_typewriter` 为 true 时用 ASS 逐段前缀（每段时间互不重叠），避免多层 drawtext 叠影；
    `typewriter_step_sec` 为相邻字间隔（秒），窗口内放不下时会自动缩小步长；居中由 ASS `\\an5` 控制。
    可选 `typewriter_tail_sec`（或 `typewriter_hold_sec`）：最后一字出现后整行至少再保持的秒数（默认约 0.45），
    且 `speak_before_body` 时与 `_scene_speech_intro_sec`（标题口播 + pause + 可选 extra）对齐。
    可选 `typewriter_anim_fraction`（默认 0.5）：逐字动画只占用时间窗的前若干比例，数值越小打得越快；
    可选 `typewriter_step_scale`（默认 1）：在 `typewriter_step_sec` 上乘以该系数微调步长。
    """
    raw = resolve_scene_overlay_text_dict(scene)
    if not isinstance(raw, dict):
        return base_vf
    text = str(raw.get("text", "")).strip()
    if not text:
        return base_vf
    speak_first = bool(raw.get("speak_before_body") or raw.get("narrate_title_first"))
    title_audio_dur = float(scene.get("_scene_title_audio_duration_sec", 0.0) or 0.0)
    start = float(raw.get("start", raw.get("start_sec", 0.0)))
    end = float(
        raw.get(
            "end",
            raw.get("end_sec", min(3.0, max(0.4, float(duration) * 0.32))),
        )
    )
    start = max(0.0, start)
    end = min(float(duration), max(start + 0.12, end))
    intro_ov = scene_title_speak_before_intro_sec(scene) if speak_first else 0.0
    if speak_first and intro_ov > 1e-6:
        end = min(float(duration), max(start + 0.12, min(end, intro_ov)))
    elif speak_first and title_audio_dur > 1e-6:
        end = min(float(duration), max(start + 0.12, min(end, title_audio_dur)))
    typewriter = bool(raw.get("typewriter") or raw.get("animate_typewriter"))
    if typewriter:
        return _append_overlay_typewriter_vf(
            base_vf,
            raw,
            text,
            duration,
            canvas_w,
            canvas_h,
            work,
            scene_idx,
            scene,
        )
    tpath = work / f"_overlay_text_{scene_idx:03d}.txt"
    tpath.write_text(text, encoding="utf-8")
    font_size = int(raw.get("font_size", max(40, min(92, int(canvas_h * 0.041)))))
    font_color = str(raw.get("font_color", "white")).strip() or "white"
    border_w = int(raw.get("border_w", 2))
    y_expr = str(raw.get("y", "(h-text_h)*0.72")).strip() or "(h-text_h)*0.72"
    esc = ffmpeg_escape_path(tpath.resolve())
    pieces = [
        f"textfile='{esc}'",
        f"fontsize={font_size}",
        f"fontcolor={font_color}",
        f"borderw={border_w}",
        "bordercolor=black@0.7",
        "x=(w-text_w)/2",
        f"y={y_expr}",
        "line_spacing=12",
    ]
    ff = find_font_file()
    if ff is not None and ff.is_file():
        pieces.insert(0, f"fontfile='{ffmpeg_escape_path(ff)}'")
    if bool(raw.get("box", True)):
        pieces.extend(["box=1", "boxcolor=black@0.38", "boxborderw=14"])
    enable = f"between(t\\,{start:.3f}\\,{end:.3f})"
    pieces.append(f"enable='{enable}'")
    return f"{base_vf},drawtext=" + ":".join(pieces)


def parse_global_disclaimer_config(cfg: dict) -> dict | None:
    """
    根级 disclaimer：全程叠字，供财经等固定提示。
    支持字符串，或 { enabled, text, position, font_size, font_color, margin_h, margin_v, x, y, border_w }。
    position: top_left（默认）| top_right；也可直接写 x / y 表达式（数字或表达式字符串）。
    """
    raw = cfg.get("disclaimer")
    if raw is None or raw is False:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        return {"text": text, "enabled": True}
    if isinstance(raw, dict):
        if not bool(raw.get("enabled", True)):
            return None
        text = str(raw.get("text", "")).strip()
        if not text:
            return None
        out = dict(raw)
        out["text"] = text
        return out
    return None


def build_global_disclaimer_drawtext_filter(
    disc: dict,
    canvas_h: int,
    work: Path,
) -> str:
    tpath = work / "_global_disclaimer.txt"
    tpath.write_text(disc["text"], encoding="utf-8")
    esc = ffmpeg_escape_path(tpath.resolve())
    font_size = int(
        disc.get("font_size", max(14, min(30, int(canvas_h * 0.028))))
    )
    font_color = str(disc.get("font_color", "white@0.68")).strip() or "white@0.68"
    position = str(disc.get("position", "top_left")).strip().lower() or "top_left"
    margin_x = float(disc.get("margin_h", disc.get("side_margin", 24.0)))
    margin_y = float(disc.get("margin_v", 26.0))
    if "x" in disc and str(disc.get("x", "")).strip() != "":
        x_expr = str(disc["x"]).strip()
    elif position in ("top_right", "right"):
        x_expr = f"w-text_w-{margin_x}"
    else:
        x_expr = f"{margin_x}"
    if "y" in disc and str(disc.get("y", "")).strip() != "":
        y_expr = str(disc["y"]).strip()
    else:
        y_expr = f"{margin_y}"
    border_w = int(disc.get("border_w", 0))
    line_spacing = int(disc.get("line_spacing", 4))
    pieces = [
        f"textfile='{esc}'",
        f"fontsize={font_size}",
        f"fontcolor={font_color}",
        f"borderw={border_w}",
        "bordercolor=black@0.5",
        f"x={x_expr}",
        f"y={y_expr}",
        f"line_spacing={line_spacing}",
    ]
    ff = find_font_file()
    if ff is not None and ff.is_file():
        pieces.insert(0, f"fontfile='{ffmpeg_escape_path(ff)}'")
    return "drawtext=" + ":".join(pieces)


def parse_global_brand_config(cfg: dict, root: Path) -> dict | None:
    """
    根级 global_brand：全片固定角标（默认左下角），成片最后一遍叠在 ass 与 disclaimer 之上。
    支持字符串（等同 text），或 { enabled, text, image|path|logo, margin_h, margin_v, font_size, scale, opacity,
    shape }。`image` 可为 PNG/WebP 等或短视频（如 mp4）；视频默认与画布时长对齐（循环播放）。
    `shape`: `circle` 时先裁成正方形再按圆形 alpha 蒙版（边缘羽化抗锯齿）；`rect` 为矩形（默认：图片 rect，视频默认 circle）。
    `circle_feather_px`: 可选，圆形边缘过渡宽度（像素），默认约 2，越大越柔和。
    若 `image` 指向有效文件则优先使用；否则使用 text（默认「六郎说」）。
    """
    raw = cfg.get("global_brand")
    if raw is None or raw is False:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        return {"kind": "text", "text": text}
    if not isinstance(raw, dict):
        return None
    if not bool(raw.get("enabled", True)):
        return None
    img_key = str(raw.get("image", raw.get("path", raw.get("logo", "")))).strip()
    if img_key:
        logo_path = (root / img_key).resolve()
        if logo_path.is_file():
            ext = logo_path.suffix.lower()
            is_video = ext in _SUPPORTED_VIDEO_EXTS
            if ext not in _SUPPORTED_IMAGE_EXTS and not is_video:
                print(
                    f"警告: global_brand.image 扩展名 {ext!r} 可能无法正确叠加，建议 PNG/WebP 或 mp4/mov/webm",
                    file=sys.stderr,
                )
            shape_raw = str(raw.get("shape", "")).strip().lower()
            if shape_raw in ("circle", "round", "circular", "rect", "rectangle", "square"):
                shape = "circle" if shape_raw in ("circle", "round", "circular") else "rect"
            elif is_video:
                shape = "circle"
            else:
                shape = "rect"
            out_img: dict = {
                "kind": "image",
                "resolved_path": logo_path,
                "is_video": is_video,
                "shape": shape,
                "margin_h": float(raw.get("margin_h", 20.0)),
                "margin_v": float(raw.get("margin_v", 22.0)),
                "scale": max(0.02, float(raw.get("scale", 0.32))),
                "opacity": max(0.0, min(1.0, float(raw.get("opacity", 1.0)))),
            }
            if shape == "circle":
                out_img["circle_feather_px"] = max(
                    0.25, min(8.0, float(raw.get("circle_feather_px", 2.0)))
                )
            return out_img
        print(f"警告: global_brand.image 找不到文件 {logo_path}，改用 text", file=sys.stderr)
    text = str(raw.get("text", "六郎说")).strip()
    if not text:
        return None
    out: dict = {"kind": "text", "text": text}
    fs = raw.get("font_size")
    if fs is not None and int(fs) > 0:
        out["font_size"] = int(fs)
    out["font_color"] = str(raw.get("font_color", "white@0.88")).strip() or "white@0.88"
    out["margin_h"] = float(raw.get("margin_h", 20.0))
    out["margin_v"] = float(raw.get("margin_v", 22.0))
    out["border_w"] = int(raw.get("border_w", 0))
    return out


def build_global_brand_drawtext_filter(brand: dict, canvas_h: int, work: Path) -> str:
    """左下角叠字（与 disclaimer 对称，y 自底向上）。"""
    tpath = work / "_global_brand.txt"
    tpath.write_text(brand["text"], encoding="utf-8")
    esc = ffmpeg_escape_path(tpath.resolve())
    fs = brand.get("font_size")
    if fs is not None and int(fs) > 0:
        font_size = int(fs)
    else:
        font_size = max(18, min(30, int(canvas_h * 0.032)))
    font_color = str(brand.get("font_color", "white@0.88")).strip() or "white@0.88"
    margin_x = float(brand.get("margin_h", 20.0))
    margin_y = float(brand.get("margin_v", 22.0))
    border_w = int(brand.get("border_w", 0))
    pieces = [
        f"textfile='{esc}'",
        f"fontsize={font_size}",
        f"fontcolor={font_color}",
        f"borderw={border_w}",
        "bordercolor=black@0.45",
        f"x={margin_x}",
        f"y=h-text_h-{margin_y}",
        "line_spacing=2",
    ]
    ff = find_font_file()
    if ff is not None and ff.is_file():
        pieces.insert(0, f"fontfile='{ffmpeg_escape_path(ff)}'")
    return "drawtext=" + ":".join(pieces)


def _ffmpeg_expr_float(x: float) -> str:
    """geq 里用的数字，避免多余小数位。"""
    s = f"{float(x):.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def build_global_brand_logo_filter_chain(brand_cfg: dict) -> str:
    """第二路 [1:v]：缩放 → 可选圆裁（方形 + 羽化圆 alpha）→ rgba → 可选透明度。"""
    sc = float(brand_cfg["scale"])
    op = float(brand_cfg["opacity"])
    shape = str(brand_cfg.get("shape", "rect")).strip().lower()
    circle = shape == "circle"
    parts: list[str] = [
        f"scale=w='iw*{sc}':h='ih*{sc}':force_original_aspect_ratio=decrease",
    ]
    if circle:
        parts.append(
            "crop=min(iw\\,ih):min(iw\\,ih):(iw-min(iw\\,ih))/2:(ih-min(iw\\,ih))/2"
        )
    parts.append("format=rgba")
    if circle:
        # 已 crop 成正方形；圆半径 R=W/2。alpha 在 [R-f/2,R+f/2] 带内线性过渡（抗锯齿），非硬边 0/255
        feather = max(0.25, min(8.0, float(brand_cfg.get("circle_feather_px", 2.0))))
        fh = _ffmpeg_expr_float(feather * 0.5)
        # 用 inv_ff*((W/2+fh)-d) 代替 (...)/feather：避免在 )) 后出现 * 或 /，geq 解析会报错
        inv_ff = _ffmpeg_expr_float(1.0 / feather)
        parts.append(
            "geq=r='p(X,Y)':g='p(X,Y)':b='p(X,Y)'"
            f":a='255*min(1\\,max(0\\,{inv_ff}*((W*0.5+{fh})-sqrt((X-W*0.5)*(X-W*0.5)+(Y-H*0.5)*(Y-H*0.5)))))'"
        )
    if op < 0.999:
        parts.append(f"colorchannelmixer=aa={op:.4f}")
    return ",".join(parts)


def run_global_burnin_encode(
    muxed: Path,
    out_path: Path,
    *,
    ass_path: Path,
    work: Path,
    canvas_w: int,
    canvas_h: int,
    disc_cfg: dict | None,
    brand_cfg: dict | None,
    burn_subtitles: bool = True,
    cwd: Path | None = None,
) -> None:
    """可选 ass 字幕 → 可选 disclaimer → 可选 global_brand（文字用逗号滤镜链；图片用 filter_complex 第二路输入）。"""
    _ = canvas_w
    canvas_h = int(canvas_h)
    use_image = brand_cfg is not None and brand_cfg.get("kind") == "image"
    has_video_filter = bool(burn_subtitles or disc_cfg is not None or brand_cfg is not None)
    if not has_video_filter:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(muxed),
                "-c",
                "copy",
                str(out_path),
            ],
            cwd=cwd,
        )
        return

    if use_image:
        parts: list[str] = []
        cur = "gb0"
        if burn_subtitles:
            ass_f = f"ass={ffmpeg_escape_path(ass_path.resolve())}"
            parts.append(f"[0:v]{ass_f}[{cur}]")
        else:
            parts.append(f"[0:v]null[{cur}]")
        if disc_cfg is not None:
            df = build_global_disclaimer_drawtext_filter(disc_cfg, canvas_h, work)
            nxt = "gb1"
            parts.append(f"[{cur}]{df}[{nxt}]")
            cur = nxt
        mx = float(brand_cfg["margin_h"])
        my = float(brand_cfg["margin_v"])
        lg_inner = build_global_brand_logo_filter_chain(brand_cfg)
        parts.append(f"[1:v]{lg_inner}[gblg]")
        overlay_opts = f"x={mx}:y=H-h-{my}:format=auto:shortest=1"
        parts.append(f"[{cur}][gblg]overlay={overlay_opts}[gbout]")
        fc = ";".join(parts)
        logo_inputs: list[str | Path] = [
            "-y",
            "-i",
            str(muxed),
        ]
        if brand_cfg.get("is_video"):
            logo_inputs.extend(["-stream_loop", "-1", "-i", str(brand_cfg["resolved_path"])])
        else:
            logo_inputs.extend(["-loop", "1", "-i", str(brand_cfg["resolved_path"])])
        cmd = [
            ffmpeg_bin(),
            *logo_inputs,
            "-filter_complex",
            fc,
            "-map",
            "[gbout]",
            "-map",
            "0:a",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "12M",
            "-maxrate",
            "16M",
            "-c:a",
            "copy",
            str(out_path),
        ]
        run(cmd, cwd=cwd)
        return

    vf_parts: list[str] = []
    if burn_subtitles:
        vf_parts.append(f"ass={ass_path.resolve().as_posix()}")
    if disc_cfg is not None:
        vf_parts.append(build_global_disclaimer_drawtext_filter(disc_cfg, canvas_h, work))
    if brand_cfg is not None and brand_cfg.get("kind") == "text":
        vf_parts.append(build_global_brand_drawtext_filter(brand_cfg, canvas_h, work))
    if not vf_parts:
        vf_parts.append("null")
    vf = ",".join(vf_parts)
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(muxed),
            "-vf",
            vf,
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "12M",
            "-maxrate",
            "16M",
            "-c:a",
            "copy",
            str(out_path),
        ],
        cwd=cwd,
    )


def merge_two_scene_video_segments(
    left: Path,
    right: Path,
    transition: str,
    fade_seconds: float,
    out: Path,
) -> None:
    """衔接两段已编码的同分辨率视频；transition 为 cut 或 fade（及同义 fade-in）。"""
    tr = str(transition or "cut").strip().lower() or "cut"
    if tr in ("fade", "dissolve", "crossfade", "xfade"):
        d0 = ffprobe_duration(left)
        d1 = ffprobe_duration(right)
        cap = min(float(fade_seconds), d0 * 0.45, d1 * 0.45)
        t_overlap = max(0.04, cap)
        if t_overlap >= d0 - 0.02:
            t_overlap = max(0.04, min(d0 * 0.35, d1 * 0.35))
        offset = max(0.0, d0 - t_overlap)
        filt = (
            f"[0:v][1:v]xfade=transition=fade:duration={t_overlap:.6f}:offset={offset:.6f}[v]"
        )
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(left),
                "-i",
                str(right),
                "-filter_complex",
                filt,
                "-map",
                "[v]",
                "-an",
                "-c:v",
                "h264_videotoolbox",
                "-b:v",
                "10M",
                "-maxrate",
                "14M",
                "-pix_fmt",
                "yuv420p",
                str(out),
            ]
        )
        return
    lst = out.parent / f"_{out.stem}_concat2.txt"
    lst.write_text(
        "\n".join(
            [
                f"file '{left.resolve().as_posix()}'",
                f"file '{right.resolve().as_posix()}'",
            ]
        ),
        encoding="utf-8",
    )
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(lst),
            "-c",
            "copy",
            str(out),
        ]
    )


def concat_scene_visual_plan_segments(
    parts: list[Path],
    plan: list[dict],
    out: Path,
    work: Path,
    scene_idx: int,
    fade_seconds: float,
) -> None:
    """按 plan[].transition 拼接本镜多段素材；全为 cut 时走 concat copy。"""
    if not parts:
        raise SystemExit(f"场景 {scene_idx}: 无视频片段可拼接")
    if len(parts) == 1:
        shutil.copy2(parts[0], out)
        return
    any_fade = False
    for i in range(1, len(parts)):
        tr = str(plan[i].get("transition", "cut")).strip().lower()
        if tr in ("fade", "dissolve", "crossfade", "xfade"):
            any_fade = True
            break
    if not any_fade:
        concat_videos(parts, out)
        return
    acc = parts[0]
    for i in range(1, len(parts)):
        merged = work / f"scene_{scene_idx:03d}_merge_chain_{i:02d}.mp4"
        tr = str(plan[i].get("transition", "cut")).strip().lower() or "cut"
        merge_two_scene_video_segments(acc, parts[i], tr, fade_seconds, merged)
        if acc != parts[0] and acc.is_file():
            try:
                acc.unlink()
            except OSError:
                pass
        acc = merged
    shutil.move(str(acc), str(out))


def _hotword_left_stack_scaled_px(scene: dict, canvas_h: int, key: str, default: float) -> float:
    ch = max(360, min(int(canvas_h), 4320))
    scale = float(ch) / 720.0
    hd = scene.get("hotwords_defaults")
    if not isinstance(hd, dict):
        hd = scene.get("hotword_defaults")
    if not isinstance(hd, dict):
        hd = {}
    try:
        v = float(hd.get(key, default))
    except (TypeError, ValueError):
        v = default
    return v * scale


def _hotword_config_bool(item: dict, hd: dict, key: str, default: bool = False) -> bool:
    for src in (item, hd):
        if not isinstance(src, dict) or key not in src:
            continue
        v = src[key]
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("0", "false", "no", "off"):
                return False
            if s in ("1", "true", "yes", "on"):
                return True
        return bool(v)
    return default


def _resolve_hotword_center_media_max_wh(scene: dict, canvas_h: int, item: dict) -> tuple[int, int]:
    """画中 center media、非铺满时的最大外接框（相对 720p 高度缩放）。单条可覆盖 hotwords_defaults。"""
    ch = max(360, min(int(canvas_h), 4320))
    scale = float(ch) / 720.0
    hd = scene.get("hotwords_defaults")
    if not isinstance(hd, dict):
        hd = scene.get("hotword_defaults")
    if not isinstance(hd, dict):
        hd = {}

    def _base(long_k: str, short_k: str, default: float) -> float:
        for src in (item, hd):
            if not isinstance(src, dict):
                continue
            for k in (long_k, short_k):
                if k in src and src[k] is not None:
                    try:
                        return float(src[k])
                    except (TypeError, ValueError):
                        break
        return default

    w0 = max(32.0, _base("hotword_center_media_max_w_px", "center_media_max_w_px", 400.0))
    h0 = max(32.0, _base("hotword_center_media_max_h_px", "center_media_max_h_px", 225.0))
    return int(w0 * scale), int(h0 * scale)


def _pack_hotwords_single_column(
    phs: list[int],
    stack_gap: float,
) -> tuple[list[int], list[float], float]:
    """单列左对齐：每条热词占一格竖向槽位；可见时刻由口播 start/end 控制。"""
    n = len(phs)
    if n == 0:
        return [], [], 0.0
    left_indices = list(range(n))
    y_off = [0.0] * n
    off = 0.0
    for j, idx in enumerate(left_indices):
        y_off[idx] = off
        off += float(phs[idx])
        if j + 1 < len(left_indices):
            off += stack_gap
    h_left = float(sum(phs)) + stack_gap * max(0, n - 1)
    return left_indices, y_off, h_left


def _build_column_origin_y_exprs(
    col_indices: list[int],
    rows: list[dict],
    phs: list[int],
    stack_gap: float,
    transition_d: float,
) -> tuple[str, str]:
    """
    列内第一条纸条顶部的 y 表达式（drawtext 用 h，overlay 用 main_h）：
    仅一条时整列垂直居中；每多出现一条，在 transition_d 秒内将整列从上一档居中平滑过渡到下一档居中。

    调用方保证 ``rows``（与 phs 下标对应）已按口播 ``start`` 升序排列，使链式 ``if(lt(t,t_k))`` 的
    时间阈值递增，避免首条在可见时段内用到错误的列原点。
    """
    if not col_indices:
        return "(0)", "(0)"
    d = max(0.08, float(transition_d))
    n = len(col_indices)
    H_prefix: list[float] = []
    acc = 0.0
    for j in range(n):
        if j > 0:
            acc += stack_gap
        acc += float(phs[col_indices[j]])
        H_prefix.append(acc)
    starts_c = [float(rows[col_indices[j]]["start"]) for j in range(n)]
    o_dt = [f"(h/2-{H_prefix[k] * 0.5:.6f})" for k in range(n)]
    o_ov = [f"(main_h/2-{H_prefix[k] * 0.5:.6f})" for k in range(n)]
    if n == 1:
        return o_dt[0], o_ov[0]

    def chain(o_vals: list[str]) -> str:
        e = o_vals[0]
        for k in range(1, n):
            t_k = starts_c[k]
            t_ke = t_k + d
            inner = (
                f"if(lt(t\\,{t_ke:.3f})\\,"
                f"({o_vals[k - 1]})+((t-{t_k:.3f})/{d:.6f})*(({o_vals[k]})-({o_vals[k - 1]}))\\,"
                f"({o_vals[k]}))"
            )
            e = f"if(lt(t\\,{t_k:.3f})\\,{e}\\,{inner})"
        return e

    return chain(o_dt), chain(o_ov)


def _pack_hotwords_single_row(
    pws: list[int],
    stack_gap: float,
) -> tuple[list[int], list[float], float]:
    """底部横排：每条热词占一格横向槽位；可见时刻由口播 start/end 控制。"""
    n = len(pws)
    if n == 0:
        return [], [], 0.0
    row_indices = list(range(n))
    x_off = [0.0] * n
    off = 0.0
    for j, idx in enumerate(row_indices):
        x_off[idx] = off
        off += float(pws[idx])
        if j + 1 < len(row_indices):
            off += stack_gap
    w_row = float(sum(pws)) + stack_gap * max(0, n - 1)
    return row_indices, x_off, w_row


def _build_row_origin_x_exprs(
    row_indices: list[int],
    rows: list[dict],
    pws: list[int],
    stack_gap: float,
    transition_d: float,
) -> tuple[str, str]:
    """
    横排第一条纸条左侧的 x 表达式（drawtext 用 w，overlay 用 main_w）：
    仅一条时整行水平居中；每多出现一条，在 transition_d 秒内将整行从上一档居中平滑过渡到下一档居中。
    """
    if not row_indices:
        return "(0)", "(0)"
    d = max(0.08, float(transition_d))
    n = len(row_indices)
    W_prefix: list[float] = []
    acc = 0.0
    for j in range(n):
        if j > 0:
            acc += stack_gap
        acc += float(pws[row_indices[j]])
        W_prefix.append(acc)
    starts_c = [float(rows[row_indices[j]]["start"]) for j in range(n)]
    o_dt = [f"(w/2-{W_prefix[k] * 0.5:.6f})" for k in range(n)]
    o_ov = [f"(main_w/2-{W_prefix[k] * 0.5:.6f})" for k in range(n)]
    if n == 1:
        return o_dt[0], o_ov[0]

    def chain(o_vals: list[str]) -> str:
        e = o_vals[0]
        for k in range(1, n):
            t_k = starts_c[k]
            t_ke = t_k + d
            inner = (
                f"if(lt(t\\,{t_ke:.3f})\\,"
                f"({o_vals[k - 1]})+((t-{t_k:.3f})/{d:.6f})*(({o_vals[k]})-({o_vals[k - 1]}))\\,"
                f"({o_vals[k]}))"
            )
            e = f"if(lt(t\\,{t_k:.3f})\\,{e}\\,{inner})"
        return e

    return chain(o_dt), chain(o_ov)


def _bottom_stack_displayed_after_width_cap(
    visible_order: list[int],
    pws: list[int],
    stack_gap: float,
    max_stack_w: float,
) -> list[int]:
    """
    当前时间窗内已出现的热词按出现顺序自左向右排列；若总宽（含间距）超过上限，
    则反复移除最左（最早出现）的一条，直至总宽不超过上限或仅剩一条。
    """
    q = list(visible_order)
    while len(q) > 1:
        w = sum(float(pws[i]) for i in q) + stack_gap * float(max(0, len(q) - 1))
        if w <= max_stack_w + 1e-6:
            break
        q.pop(0)
    return q


def _bottom_stack_layout_w_and_sk(
    displayed: list[int],
    pws: list[int],
    stack_gap: float,
) -> dict[int, tuple[float, float]]:
    """displayed 自左向右顺序；返回 row_idx -> (行总宽 W_total, 该行左缘相对行左的偏移 sk)。"""
    if not displayed:
        return {}
    sk_map: dict[int, float] = {}
    off = 0.0
    for j, di in enumerate(displayed):
        sk_map[di] = off
        off += float(pws[di])
        if j + 1 < len(displayed):
            off += stack_gap
    w_total = off
    return {di: (w_total, sk_map[di]) for di in displayed}


def _bottom_stack_width_cap_time_segments(
    rows: list[dict],
    pws: list[int],
    stack_gap: float,
    max_stack_w: float,
    duration: float,
) -> tuple[
    list[list[tuple[float, float]]],
    list[list[tuple[float, float, float, float]]],
]:
    """
    沿时间轴分段：在每段内用段中点时间采样「窗内可见 + 宽度上限队首淘汰」后的展示集合。
    返回每行的 enable 区间列表、以及每行的布局段 (a,b,W_total,sk)（已合并相邻同布局）。
    """
    n = len(rows)
    times = sorted(
        {0.0, float(duration)}
        | {float(r["start"]) for r in rows}
        | {float(r["end"]) for r in rows}
    )
    row_enable_acc: list[list[tuple[float, float]]] = [[] for _ in range(n)]
    row_layout_acc: list[list[tuple[float, float, float, float]]] = [[] for _ in range(n)]

    for k in range(len(times) - 1):
        a, b = times[k], times[k + 1]
        if b - a < 1e-12:
            continue
        t_mid = (a + b) * 0.5
        vis = _left_stack_visible_indices_at(rows, t_mid)
        disp = _bottom_stack_displayed_after_width_cap(vis, pws, stack_gap, max_stack_w)
        layout = _bottom_stack_layout_w_and_sk(disp, pws, stack_gap)
        for i in range(n):
            if i not in layout:
                continue
            w_tot, sk = layout[i]
            row_enable_acc[i].append((a, b))
            row_layout_acc[i].append((a, b, w_tot, sk))

    enable_merged = [_merge_float_intervals(row_enable_acc[i]) for i in range(n)]
    layout_merged = [_left_stack_merge_layout_segments(row_layout_acc[i]) for i in range(n)]
    return enable_merged, layout_merged


def _left_stack_visible_indices_at(rows: list[dict], t: float) -> list[int]:
    """时间窗内可见的热词下标，按口播 start、再按配置 idx 排序（列自上而下 = 先出现在上）。"""
    idxs = [
        i
        for i in range(len(rows))
        if float(rows[i]["start"]) <= t <= float(rows[i]["end"])
    ]
    idxs.sort(key=lambda i: (float(rows[i]["start"]), int(rows[i].get("idx", i))))
    return idxs


def _left_stack_displayed_after_height_cap(
    visible_order: list[int],
    phs: list[int],
    stack_gap: float,
    max_stack_h: float,
) -> list[int]:
    """
    在「当前时间窗内已出现」的热词中，按出现顺序自上而下堆叠；若总高（含间距）超过上限，
    则反复移除最上方（最早出现）的一条，直至总高不超过上限或仅剩一条。
    仅剩一条仍超高时保留该条（避免整列空白）。
    """
    q = list(visible_order)
    while len(q) > 1:
        h = sum(float(phs[i]) for i in q) + stack_gap * float(max(0, len(q) - 1))
        if h <= max_stack_h + 1e-6:
            break
        q.pop(0)
    return q


def _left_stack_layout_h_and_sk(
    displayed: list[int],
    phs: list[int],
    stack_gap: float,
) -> dict[int, tuple[float, float]]:
    """displayed 自上而下顺序；返回 row_idx -> (列总高 H_total, 该行顶部相对列顶的偏移 sk)。"""
    if not displayed:
        return {}
    sk_map: dict[int, float] = {}
    off = 0.0
    for j, di in enumerate(displayed):
        sk_map[di] = off
        off += float(phs[di])
        if j + 1 < len(displayed):
            off += stack_gap
    h_total = off
    return {di: (h_total, sk_map[di]) for di in displayed}


def _left_stack_intersect_spans(
    intervals: list[tuple[float, float]],
    lo: float,
    hi: float,
) -> list[tuple[float, float]]:
    """与各热词自身 [start,end] 时间窗求交后再合并。"""
    if not intervals:
        return []
    out: list[tuple[float, float]] = []
    for a, b in intervals:
        ia, ib = max(a, lo), min(b, hi)
        if ib >= ia - 1e-9:
            out.append((ia, ib))
    return _merge_float_intervals(out)


def _merge_float_intervals(
    intervals: list[tuple[float, float]],
) -> list[tuple[float, float]]:
    if not intervals:
        return []
    iv = sorted(intervals, key=lambda x: (x[0], x[1]))
    out: list[tuple[float, float]] = [iv[0]]
    for a, b in iv[1:]:
        la, lb = out[-1]
        if a <= lb + 1e-9:
            out[-1] = (la, max(lb, b))
        else:
            out.append((a, b))
    return out


def _left_stack_merge_layout_segments(
    raw: list[tuple[float, float, float, float]],
) -> list[tuple[float, float, float, float]]:
    """合并相邻且 (H_total, sk) 相同的 (a,b,H,sk) 段。"""
    if not raw:
        return []
    segs = sorted(raw, key=lambda x: x[0])
    merged: list[tuple[float, float, float, float]] = []
    ca, cb, cH, csk = segs[0]
    for a, b, H, sk in segs[1:]:
        if abs(H - cH) < 1e-6 and abs(sk - csk) < 1e-9 and a <= cb + 1e-9:
            cb = max(cb, b)
        else:
            merged.append((ca, cb, cH, csk))
            ca, cb, cH, csk = a, b, H, sk
    merged.append((ca, cb, cH, csk))
    return merged


def _ffmpeg_piecewise_between_expr(
    segments: list[tuple[float, float, str]],
    default: str = "0",
) -> str:
    """segments: (a, b, expr) 在 t∈[a,b] 时取 expr；否则嵌套落到 default。"""
    if not segments:
        return default
    segs = sorted(segments, key=lambda x: x[0])
    if len(segs) == 1:
        a, b, e = segs[0]
        return f"if(between(t\\,{a:.3f}\\,{b:.3f})\\,{e}\\,{default})"
    e = default
    for a, b, expr in reversed(segs):
        e = f"if(between(t\\,{a:.3f}\\,{b:.3f})\\,{expr}\\,{e})"
    return e


def _ffmpeg_enable_or_intervals(intervals: list[tuple[float, float]]) -> str:
    if not intervals:
        return "0"
    parts = [f"between(t\\,{a:.3f}\\,{b:.3f})" for a, b in intervals]
    if len(parts) == 1:
        return parts[0]
    return "+".join(parts)


def _left_stack_disp_at(
    rows: list[dict],
    phs: list[int],
    stack_gap: float,
    max_stack_h: float,
    t: float,
) -> list[int]:
    vis = _left_stack_visible_indices_at(rows, t)
    return _left_stack_displayed_after_height_cap(vis, phs, stack_gap, max_stack_h)


def _left_stack_collect_eviction_exits(
    rows: list[dict],
    phs: list[int],
    stack_gap: float,
    max_stack_h: float,
    duration: float,
    trans_d: float,
) -> dict[int, list[tuple[float, float, float, float]]]:
    """
    检测「仍在口播时间窗内、但因限高从堆叠中移除」的时刻。
    返回 row_idx -> [(t_evict, t_exit_end, H_old, sk_old), ...]，用于淡出段内保持移除前布局并做 alpha 渐变。
    """
    times = sorted(
        {0.0, float(duration)}
        | {float(r["start"]) for r in rows}
        | {float(r["end"]) for r in rows}
    )
    n = len(rows)
    out: dict[int, list[tuple[float, float, float, float]]] = {i: [] for i in range(n)}
    eps = 1.2e-3
    d_exit = max(0.08, float(trans_d))

    for B in times:
        if B <= 0.0 or B >= float(duration):
            continue
        t_lo = B - eps
        t_hi = B + eps
        disp_lo = _left_stack_disp_at(rows, phs, stack_gap, max_stack_h, t_lo)
        disp_hi = _left_stack_disp_at(rows, phs, stack_gap, max_stack_h, t_hi)
        vis_hi = _left_stack_visible_indices_at(rows, t_hi)
        set_lo = set(disp_lo)
        set_hi = set(disp_hi)
        for i in set_lo:
            if i in set_hi:
                continue
            if i not in vis_hi:
                continue
            layout_pre = _left_stack_layout_h_and_sk(disp_lo, phs, stack_gap)
            if i not in layout_pre:
                continue
            H_old, sk_old = layout_pre[i]
            end_i = float(rows[i]["end"])
            t_end = min(B + d_exit, end_i)
            if t_end <= B + 1e-9:
                continue
            out[i].append((B, t_end, H_old, sk_old))

    for i in range(n):
        out[i].sort(key=lambda x: x[0])
    return out


def _left_stack_eviction_slide_px(ph_row: float, canvas_h: int) -> float:
    """限高退场：从当前位置竖直向上移出，路程与纸条高度、画布成比例（像素）。"""
    ch = float(canvas_h)
    return max(float(ph_row) * 2.4, ch * 0.09, 64.0)


def _left_stack_eviction_vertical_smooth_y_expr(
    y0_expr: str,
    t0: float,
    t1: float,
    slide_px: float,
) -> str:
    """
    在 [t0,t1] 内自 y0_expr 起竖直向上移动 slide_px；位移进度用 smoothstep，端点速度为 0，观感更顺。
    """
    d_seg = max(float(t1 - t0), 1e-6)
    u = (
        f"if(lt(t\\,{t0:.3f})\\,0\\,"
        f"if(gt(t\\,{t1:.3f})\\,1\\,(t-{t0:.3f})/{d_seg:.6f}))"
    )
    sm = f"(({u})*({u})*(3-2*({u})))"
    return f"({y0_expr})-({slide_px:.6f}*{sm})"


def _ffmpeg_y_exit_outer_first(
    exit_segments: list[tuple[float, float, str]],
    inner_y: str,
) -> str:
    """exit_segments: (t0, t1, y_expr) 优先匹配；否则用 inner_y（通常为正常堆叠 + 入场动画）。"""
    if not exit_segments:
        return inner_y
    segs = sorted(exit_segments, key=lambda x: x[0])
    e = inner_y
    for a, b, yex in reversed(segs):
        e = f"if(between(t\\,{a:.3f}\\,{b:.3f})\\,{yex}\\,{e})"
    return e


def _ffmpeg_alpha_with_eviction_exits(
    alpha_enter: str | None,
    exits: list[tuple[float, float]],
    _trans_d: float,
) -> str:
    """在退场段 [B,Bend] 内将 alpha 乘以 (1-(t-B)/(Bend-B))，与入场 alpha 相乘。第三参兼容旧调用，已忽略。"""
    base = alpha_enter.strip() if alpha_enter else "1"
    if not exits:
        return base
    e = base
    for B, Bend in reversed(sorted(exits, key=lambda x: x[0])):
        d_seg = max(float(Bend - B), 1e-6)
        fade = f"(1-(t-{B:.3f})/{d_seg:.6f})"
        e = f"if(between(t\\,{B:.3f}\\,{Bend:.3f})\\,{fade}*({base})\\,{e})"
    return e


def _left_stack_timeline_clear_slide_delta_expr(t0: float, t1: float, slide_px: float) -> str:
    """左移距离（像素）：在 [t0,t1] 内由 0 线性增至 slide_px（主时间线 t）。"""
    d = max(t1 - t0, 1e-6)
    return (
        f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,"
        f"{slide_px:.6f}*(t-{t0:.3f})/{d:.6f}\\,"
        f"if(lt(t\\,{t0:.3f})\\,0\\,{slide_px:.6f}))"
    )


def _left_stack_timeline_clear_fade_alpha_expr(t0: float, t1: float) -> str:
    """时间线截断退场：在 [t0,t1] 内由 1 线性淡出到 0。"""
    d = max(t1 - t0, 1e-6)
    return (
        f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,"
        f"1-(t-{t0:.3f})/{d:.6f}\\,"
        f"if(lt(t\\,{t0:.3f})\\,1\\,0))"
    )


def _left_stack_apply_timeline_clear_exit_alpha(
    base: str | None,
    t0: float,
    t1: float,
    mode: str,
) -> str | None:
    if mode != "fade":
        return base
    fac = _left_stack_timeline_clear_fade_alpha_expr(t0, t1)
    if base is None or str(base).strip() in ("", "1"):
        return fac
    return f"({fac})*({base})"


def _left_stack_apply_timeline_clear_exit_x(
    base_x: str,
    t0: float,
    t1: float,
    slide_px: float,
    mode: str,
) -> str:
    if mode != "slide_left":
        return base_x
    delta = _left_stack_timeline_clear_slide_delta_expr(t0, t1, slide_px)
    return f"({base_x})-({delta})"


def _center_media_overlay_xy_exprs_pendulum_drop(
    base_ox: str,
    base_oy: str,
    t0: float,
    t1: float,
) -> tuple[str, str]:
    """画中 media / media_group 清除退场：悬挂摆动（阻尼正弦）+ 后半段加速下落，叠加在 overlay 的 x/y 表达式上。"""
    d = max(t1 - t0, 1e-6)
    damp = f"(1-(t-{t0:.3f})/{d:.6f})"
    swing_x = (
        f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,"
        f"main_w*0.028*sin(2*PI*3.8*(t-{t0:.3f}))*if(gt({damp}\\,0)\\,{damp}\\,0)\\,0)"
    )
    swing_y = (
        f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,"
        f"main_h*0.018*sin(2*PI*4.6*(t-{t0:.3f}))*if(gt({damp}\\,0)\\,{damp}\\,0)\\,0)"
    )
    u = f"((t-{t0:.3f})/{d:.6f})"
    drop_y = (
        f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,"
        f"if(gt({u}\\,0.34)\\,"
        f"main_h*1.15*((({u}-0.34)/0.66)*(({u}-0.34)/0.66))\\,0)\\,0)"
    )
    ox = f"({base_ox})+({swing_x})"
    oy = f"({base_oy})+({swing_y})+({drop_y})"
    return ox, oy


def _center_media_pendulum_offset_exprs(t_exit0: float, t_exit1: float) -> tuple[str, str]:
    """与 ``_center_media_overlay_xy_exprs_pendulum_drop`` 一致的 **加性** 位移（相对静止位置），供与其它动画项相加。"""
    d = max(t_exit1 - t_exit0, 1e-6)
    damp = f"(1-(t-{t_exit0:.3f})/{d:.6f})"
    swing_x = (
        f"if(between(t\\,{t_exit0:.3f}\\,{t_exit1:.3f})\\,"
        f"main_w*0.028*sin(2*PI*3.8*(t-{t_exit0:.3f}))*if(gt({damp}\\,0)\\,{damp}\\,0)\\,0)"
    )
    swing_y = (
        f"if(between(t\\,{t_exit0:.3f}\\,{t_exit1:.3f})\\,"
        f"main_h*0.018*sin(2*PI*4.6*(t-{t_exit0:.3f}))*if(gt({damp}\\,0)\\,{damp}\\,0)\\,0)"
    )
    u = f"((t-{t_exit0:.3f})/{d:.6f})"
    drop_y = (
        f"if(between(t\\,{t_exit0:.3f}\\,{t_exit1:.3f})\\,"
        f"if(gt({u}\\,0.34)\\,"
        f"main_h*1.15*((({u}-0.34)/0.66)*(({u}-0.34)/0.66))\\,0)\\,0)"
    )
    py = f"({swing_y})+({drop_y})"
    return swing_x, py


def _media_group_dir_offset_pair(direction: int, m: float) -> tuple[str, str]:
    if direction == 0:
        return f"-main_w*{m:.6f}", "0"
    if direction == 1:
        return f"main_w*{m:.6f}", "0"
    if direction == 2:
        return "0", f"-main_h*{m:.6f}"
    return "0", f"main_h*{m:.6f}"


def _media_group_entry_dxdy_expr(
    direction: int,
    t0: float,
    t1: float,
    m: float,
) -> tuple[str, str]:
    d = max(t1 - t0, 1e-6)
    sm = f"min(1\\,max(0\\,(t-{t0:.3f})/{d:.6f}))"
    ox0, oy0 = _media_group_dir_offset_pair(direction, m)
    edx = f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,({ox0})*(1-({sm}))\\,0)"
    edy = f"if(between(t\\,{t0:.3f}\\,{t1:.3f})\\,({oy0})*(1-({sm}))\\,0)"
    return edx, edy


def _build_media_group_stagger_cells_per_cell_windows(
    entries: list[dict],
    group_en: float,
    cell_windows: list[tuple[float, float]],
    scene: dict,
    hd0: dict,
    canvas_h: int,
    scene_idx: int,
    hotword_idx: int,
    clear_exit: dict | None,
) -> list[dict] | None:
    """父级无 ``subtitle_match``、子项单独口播对齐时：每格独立可见窗；子项之间不因相邻子项出现而截断。"""
    n = len(entries)
    if n == 0 or len(cell_windows) != n:
        return None
    entry_on = _hotword_config_bool(hd0, hd0, "media_group_entry_anim_enabled", True)
    gap = int(_hotword_left_stack_scaled_px(scene, canvas_h, "media_group_gap_px", 16.0))
    gap = max(0, gap)
    enter_d = 0.34
    m_slide = 0.38
    if entry_on:
        try:
            enter_d = float(hd0.get("media_group_enter_duration_sec", 0.34))
        except (TypeError, ValueError):
            enter_d = 0.34
        enter_d = max(0.06, min(1.2, enter_d))
        try:
            m_slide = float(hd0.get("media_group_entry_slide_strength", 0.38))
        except (TypeError, ValueError):
            m_slide = 0.38
        m_slide = max(0.12, min(0.62, m_slide))

    row_h = max(int(e["cell_h"]) for e in entries)
    cws = [max(8, int(e["cell_w"])) for e in entries]
    total_w = float(sum(cws) + max(0, n - 1) * gap)
    rng = random.Random(int(scene_idx) * 10007 + int(hotword_idx) * 40063 + n * 17)
    directions = [rng.randint(0, 3) for _ in range(n)]

    tex0_clear: float | None = None
    tex1_clear: float | None = None
    if clear_exit is not None:
        try:
            tex0_clear = float(clear_exit["t0"])
            tex1_clear = float(clear_exit["t1"])
        except (TypeError, ValueError, KeyError):
            tex0_clear = None
            tex1_clear = None

    survivors_idx: list[int] = []
    if tex0_clear is not None and tex1_clear is not None:
        for ii in range(n):
            en_eff = min(float(cell_windows[ii][1]), float(group_en))
            if en_eff > float(tex0_clear) + 1e-6:
                survivors_idx.append(ii)
    n_sur = len(survivors_idx)

    def _pend_for_cell_index(cell_i: int) -> tuple[str, str]:
        if clear_exit is None or tex0_clear is None or tex1_clear is None or n_sur == 0:
            return "0", "0"
        if cell_i not in survivors_idx:
            return "0", "0"
        sk = survivors_idx.index(cell_i)
        d_exit = max(float(tex1_clear) - float(tex0_clear), 1e-6)
        e0 = float(tex0_clear) + d_exit * (float(sk) / float(n_sur))
        e1 = float(tex0_clear) + d_exit * (float(sk + 1) / float(n_sur))
        return _center_media_pendulum_offset_exprs(e0, e1)

    out: list[dict] = []
    cum = 0.0
    for i, e in enumerate(entries):
        cw = cws[i]
        x_fin = f"(main_w-{total_w:.2f})/2+{cum:.2f}"
        y_fin = f"(main_h-{row_h})/2"
        cum += float(cw) + (float(gap) if i < n - 1 else 0.0)

        st_i = float(cell_windows[i][0])
        en_i = min(float(cell_windows[i][1]), float(group_en))
        if st_i >= en_i - 1e-9:
            continue

        pdx, pdy = _pend_for_cell_index(i)

        if entry_on:
            span_i = max(en_i - st_i, 1e-6)
            enter_d_i = min(enter_d, span_i * 0.92)
            t0i = st_i
            t1i = min(st_i + enter_d_i, en_i)
            if t1i <= t0i + 1e-9:
                t1i = min(t0i + 0.05, en_i)
            edx, edy = _media_group_entry_dxdy_expr(directions[i], t0i, t1i, m_slide)
            en_i_expr = f"between(t\\,{t0i:.3f}\\,{en_i:.3f})"
        else:
            edx, edy = "0", "0"
            en_i_expr = f"between(t\\,{st_i:.3f}\\,{en_i:.3f})"

        ox = f"({x_fin})+({edx})+({pdx})"
        oy = f"({y_fin})+({edy})+({pdy})"
        out.append(
            {
                "path": e["path"],
                "is_video": bool(e["is_video"]),
                "cw": cw,
                "row_h": row_h,
                "debug_frame": bool(e.get("debug_frame")),
                "x_expr": ox,
                "y_expr": oy,
                "enable": en_i_expr,
                "media_playback_speed": float(e.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)),
            }
        )
    return out if out else None


def _build_media_group_stagger_cells(
    entries: list[dict],
    st: float,
    en: float,
    scene: dict,
    hd0: dict,
    canvas_h: int,
    scene_idx: int,
    hotword_idx: int,
    clear_exit: dict | None,
    cell_windows: list[tuple[float, float]] | None = None,
) -> list[dict] | None:
    """画中 ``media_group``：格间留隙、可选错开入场与随机方向滑入；静止格位互不重叠。

    清除退场且开启 ``clear_center_media_timeline_exit_pendulum`` 时，在 ``_clear_timeline_exit`` 的
    ``[t0,t1]`` 内按**可见格数**均分，**从左到右**依次为每格叠加晃动+下落（与原先整组共用一段动画不同）。
    ``media_group_entry_anim_enabled`` 为 false 时仍输出逐格 overlay，以便应用上述逐格退场。
    """
    n = len(entries)
    if n == 0:
        return None
    if cell_windows is not None and len(cell_windows) == n:
        return _build_media_group_stagger_cells_per_cell_windows(
            entries,
            en,
            cell_windows,
            scene,
            hd0,
            canvas_h,
            scene_idx,
            hotword_idx,
            clear_exit,
        )
    entry_on = _hotword_config_bool(hd0, hd0, "media_group_entry_anim_enabled", True)
    gap = int(_hotword_left_stack_scaled_px(scene, canvas_h, "media_group_gap_px", 16.0))
    gap = max(0, gap)
    enter_d = 0.34
    stagger = 0.14
    m_slide = 0.38
    if entry_on:
        try:
            enter_d = float(hd0.get("media_group_enter_duration_sec", 0.34))
        except (TypeError, ValueError):
            enter_d = 0.34
        enter_d = max(0.06, min(1.2, enter_d))
        try:
            stagger = float(hd0.get("media_group_stagger_sec", 0.14))
        except (TypeError, ValueError):
            stagger = 0.14
        stagger = max(0.03, stagger)
        try:
            m_slide = float(hd0.get("media_group_entry_slide_strength", 0.38))
        except (TypeError, ValueError):
            m_slide = 0.38
        m_slide = max(0.12, min(0.62, m_slide))

        span = max(float(en - st), 1e-6)
        if n > 1:
            need = (n - 1) * stagger + enter_d
            if need > span:
                sc = span / max(need, 1e-9)
                stagger *= sc
                enter_d *= sc
        else:
            enter_d = min(enter_d, span * 0.92)

    row_h = max(int(e["cell_h"]) for e in entries)
    cws = [max(8, int(e["cell_w"])) for e in entries]
    total_w = float(sum(cws) + max(0, n - 1) * gap)

    rng = random.Random(int(scene_idx) * 10007 + int(hotword_idx) * 40063 + n * 17)
    directions = [rng.randint(0, 3) for _ in range(n)]

    visible_indices: list[int]
    if entry_on:
        visible_indices = []
        for ii in range(n):
            t0ii = float(st) + ii * stagger
            if t0ii >= float(en) - 1e-9:
                break
            visible_indices.append(ii)
    else:
        visible_indices = list(range(n))

    if not visible_indices:
        return None

    n_vis = len(visible_indices)

    def _pend_offsets_for_slot(slot_k: int) -> tuple[str, str]:
        if clear_exit is None:
            return "0", "0"
        try:
            tex0 = float(clear_exit["t0"])
            tex1 = float(clear_exit["t1"])
        except (TypeError, ValueError, KeyError):
            return "0", "0"
        d_exit = max(tex1 - tex0, 1e-6)
        e0 = tex0 + d_exit * (float(slot_k) / float(n_vis))
        e1 = tex0 + d_exit * (float(slot_k + 1) / float(n_vis))
        return _center_media_pendulum_offset_exprs(e0, e1)

    out: list[dict] = []
    cum = 0.0
    slot = 0
    for i, e in enumerate(entries):
        cw = cws[i]
        x_fin = f"(main_w-{total_w:.2f})/2+{cum:.2f}"
        y_fin = f"(main_h-{row_h})/2"
        cum += float(cw) + (float(gap) if i < n - 1 else 0.0)

        if i not in visible_indices:
            continue
        pdx, pdy = _pend_offsets_for_slot(slot)
        slot += 1

        if entry_on:
            t0i = float(st) + i * stagger
            t1i = t0i + enter_d
            t1i = min(t1i, float(en))
            if t1i <= t0i + 1e-9:
                t1i = min(t0i + 0.05, float(en))
            edx, edy = _media_group_entry_dxdy_expr(directions[i], t0i, t1i, m_slide)
            en_i = f"between(t\\,{t0i:.3f}\\,{en:.3f})"
        else:
            edx, edy = "0", "0"
            en_i = f"between(t\\,{st:.3f}\\,{en:.3f})"

        ox = f"({x_fin})+({edx})+({pdx})"
        oy = f"({y_fin})+({edy})+({pdy})"
        out.append(
            {
                "path": e["path"],
                "is_video": bool(e["is_video"]),
                "cw": cw,
                "row_h": row_h,
                "debug_frame": bool(e.get("debug_frame")),
                "x_expr": ox,
                "y_expr": oy,
                "enable": en_i,
                "media_playback_speed": float(e.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)),
            }
        )
    return out if out else None


def _left_stack_height_cap_time_segments(
    rows: list[dict],
    phs: list[int],
    stack_gap: float,
    max_stack_h: float,
    duration: float,
) -> tuple[
    list[list[tuple[float, float]]],
    list[list[tuple[float, float, float, float]]],
]:
    """
    沿时间轴分段：在每段内用段中点时间采样「窗内可见 + 高度上限队首淘汰」后的展示集合。
    返回每行的 enable 区间列表、以及每行的布局段 (a,b,H_total,sk)（已合并相邻同布局）。
    """
    n = len(rows)
    times = sorted(
        {0.0, float(duration)}
        | {float(r["start"]) for r in rows}
        | {float(r["end"]) for r in rows}
    )
    row_enable_acc: list[list[tuple[float, float]]] = [[] for _ in range(n)]
    row_layout_acc: list[list[tuple[float, float, float, float]]] = [[] for _ in range(n)]

    for k in range(len(times) - 1):
        a, b = times[k], times[k + 1]
        if b - a < 1e-12:
            continue
        t_mid = (a + b) * 0.5
        vis = _left_stack_visible_indices_at(rows, t_mid)
        disp = _left_stack_displayed_after_height_cap(vis, phs, stack_gap, max_stack_h)
        layout = _left_stack_layout_h_and_sk(disp, phs, stack_gap)
        for i in range(n):
            if i not in layout:
                continue
            h_tot, sk = layout[i]
            row_enable_acc[i].append((a, b))
            row_layout_acc[i].append((a, b, h_tot, sk))

    enable_merged = [_merge_float_intervals(row_enable_acc[i]) for i in range(n)]
    layout_merged = [_left_stack_merge_layout_segments(row_layout_acc[i]) for i in range(n)]
    return enable_merged, layout_merged


def _media_only_starts_for_timeline_clear(
    center_media_specs: list[dict],
    rows: list[dict],
) -> list[tuple[int, float]]:
    """画中 media/media_group 与左列小图 media 的 ``(hotwords 下标, start)``；**不含** text，用于「仅素材互斥」截断。"""
    media_starts: list[tuple[int, float]] = []
    for spec in center_media_specs:
        media_starts.append((int(spec["idx"]), float(spec["start"])))
    for r in rows:
        if r.get("is_media"):
            media_starts.append((int(r["idx"]), float(r["start"])))
    return media_starts


def _left_stack_cap_center_media_specs_ends_before_downstream_media(
    center_media_specs: list[dict],
    rows: list[dict],
    duration: float,
    scene: dict,
    _scene_idx: int,
) -> None:
    """画中 ``media`` / ``media_group``：在 **下标更大** 的另一段画中/左列 **media** 开始前截断 ``end``（素材之间互斥）。

    与左列 **text** 无关；text 的截断见 ``_left_stack_cap_text_ends_before_downstream_media``。
    截短后**不**写入 ``_clear_timeline_exit``。
    """
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    if not _hotword_config_bool(hd0, hd0, "clear_text_when_follow_media", True):
        return
    media_starts = _media_only_starts_for_timeline_clear(center_media_specs, rows)
    if not media_starts:
        return
    dur = float(duration)
    eps = 0.002
    for spec in center_media_specs:
        my_idx = int(spec["idx"])
        lo = float(spec["start"])
        hi = float(spec["end"])
        new_hi = hi
        for ii, st in media_starts:
            if ii <= my_idx:
                continue
            st = float(st)
            if lo >= st:
                continue
            new_hi = min(new_hi, max(lo + 0.04, st - eps))
        new_hi = min(new_hi, dur)
        if new_hi < lo + 1e-3:
            new_hi = lo + 0.04
        spec["end"] = new_hi


def _left_stack_cap_text_ends_before_downstream_media(
    rows: list[dict],
    center_media_specs: list[dict],
    duration: float,
    scene: dict,
    _scene_idx: int,
) -> None:
    """左列 **text** 与左列 **media**：在 **下标更大** 的画中/左列 **media**（仅素材类）开始前截断 ``end``。

    **text** 由后续画中 media、media_group 或左列小图 media 截断。**左列 media** 只受 **media 类** 触发截断（触发列表 ``_media_only_starts_for_timeline_clear`` 不含 text，故仅后面出现 text 不会截断前面的左列图）。画中全幅/小框素材互斥见 ``_left_stack_cap_center_media_specs_ends_before_downstream_media``。

    若 ``end`` 被截短，仅缩短时间窗，**不**再写入 ``_clear_timeline_exit``（无 fade/左移截断退场）。
    """
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    if not _hotword_config_bool(hd0, hd0, "clear_text_when_follow_media", True):
        return
    media_starts = _media_only_starts_for_timeline_clear(center_media_specs, rows)
    if not media_starts:
        return
    dur = float(duration)
    eps = 0.002
    for r in rows:
        if r.get("is_media"):
            pass
        elif not str(r.get("text", "")).strip():
            continue
        my_idx = int(r["idx"])
        lo = float(r["start"])
        hi = float(r["end"])
        new_hi = hi
        for ii, st in media_starts:
            if ii <= my_idx:
                continue
            st = float(st)
            # 口播上在该素材出现之后才开始的条目：不应被这段素材截断
            if lo >= st:
                continue
            new_hi = min(new_hi, max(lo + 0.04, st - eps))
        new_hi = min(new_hi, dur)
        if new_hi < lo + 1e-3:
            new_hi = lo + 0.04
        r["end"] = new_hi


def _left_stack_build_rows_and_center_specs(
    scene: dict,
    duration: float,
    scene_idx: int,
    canvas_h: int,
) -> tuple[list[dict], list[dict]]:
    """与 ``append_hotwords_left_stack_center`` 一致：构建左列 ``rows`` 与画中 ``center_media_specs``（供截断与音效解析复用）。"""
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return [], []
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    rows: list[dict] = []
    center_media_specs: list[dict] = []
    hotword_ord = 0
    for idx, raw_item in enumerate(raw):
        if not isinstance(raw_item, dict):
            continue
        item = merge_hotword_item(scene, raw_item)
        if not hotword_entry_participates_timeline(scene, item):
            continue
        text = str(item.get("text", "")).strip()
        is_media_row = False
        media_path: Path | None = None
        is_video_m = False
        mw = 0
        mh = 0
        if not text and hotword_media_row_is_center(item):
            has_group = isinstance(item.get("media_group"), list) and any(
                str(x or "").strip() for x in (item.get("media_group") or [])
            )
            if has_group:
                if hotword_center_media_fill_canvas(item, hd0):
                    raise SystemExit(
                        f"场景 {scene_idx}: hotwords[{idx}] media_group 仅能与 media_fill_canvas: false 合用"
                    )
                group_entries = resolve_hotword_media_group_entries(
                    scene, item, scene_idx=scene_idx, canvas_h=canvas_h, hd0=hd0
                )
                parent_sm = str(item.get("subtitle_match", "")).strip()
                use_per_cell = (not parent_sm) and any(
                    str(e.get("subtitle_match", "")).strip() for e in group_entries
                )
                body_fb = hotword_body_timeline_window(scene, duration)
                if use_per_cell:
                    pairs: list[tuple[float, float]] = []
                    for ci, ent in enumerate(group_entries):
                        a, b = _resolve_media_group_cell_time_window(
                            scene=scene,
                            merged=item,
                            group_entries=group_entries,
                            cell_index=ci,
                            ent=ent,
                            duration=duration,
                            hotword_raw_index=idx,
                            body_fallback=body_fb,
                        )
                        ent["cell_t0"] = float(a)
                        ent["cell_t1"] = float(b)
                        pairs.append((float(a), float(b)))
                    start_c = min(a for a, _ in pairs)
                    end_c = max(b for _, b in pairs)
                    start_c = max(0.0, min(float(duration), float(start_c)))
                    end_c = min(float(duration), max(float(end_c), start_c + 0.08))
                    if hotword_persist_until_scene_end(item):
                        end_c = float(duration)
                        for ent in group_entries:
                            ent["cell_t1"] = float(duration)
                else:
                    start_c, end_c = resolve_hotword_window(
                        item, scene, duration, hotword_raw_index=idx
                    )
                    if hotword_persist_until_scene_end(item):
                        end_c = float(duration)
                center_media_specs.append(
                    {
                        "idx": idx,
                        "raw_item": raw_item,
                        "item": item,
                        "media_group_entries": group_entries,
                        "media_path": None,
                        "is_video": False,
                        "fill_canvas": False,
                        "start": float(start_c),
                        "end": float(end_c),
                        "media_group_per_cell_timeline": bool(use_per_cell),
                    }
                )
                continue
            media_path, is_video_m = resolve_hotword_media_abs(
                scene, item, scene_idx=scene_idx
            )
            mw, mh = _resolve_hotword_center_media_max_wh(scene, canvas_h, item)
            start_c, end_c = resolve_hotword_window(
                item, scene, duration, hotword_raw_index=idx
            )
            if hotword_persist_until_scene_end(item):
                end_c = float(duration)
            center_media_specs.append(
                {
                    "idx": idx,
                    "raw_item": raw_item,
                    "item": item,
                    "media_path": media_path,
                    "is_video": is_video_m,
                    "mw": mw,
                    "mh": mh,
                    "fill_canvas": hotword_center_media_fill_canvas(item, hd0),
                    "media_debug_frame": _hotword_config_bool(
                        item, hd0, "media_debug_frame", False
                    ),
                    "start": float(start_c),
                    "end": float(end_c),
                    "media_playback_speed": _resolve_hotword_media_playback_speed(
                        item, hd0, raw_item
                    ),
                }
            )
            continue
        if text:
            if hotword_is_text_only_emphasis(item):
                continue
            item = apply_hotword_style_random(item, raw_item, scene_idx, hotword_ord, canvas_h)
            item = finalize_hotword_paper_fields(item, scene_idx, hotword_ord)
        else:
            media_path, is_video_m = resolve_hotword_media_abs(
                scene, item, scene_idx=scene_idx
            )
            mw = int(
                _hotword_left_stack_scaled_px(
                    scene, canvas_h, "hotword_media_max_w_px", 280.0
                )
            )
            mh = int(
                _hotword_left_stack_scaled_px(
                    scene, canvas_h, "hotword_media_max_h_px", 158.0
                )
            )
            is_media_row = True
        hotword_ord += 1
        start, end = resolve_hotword_window(
            item, scene, duration, hotword_raw_index=idx
        )
        if hotword_persist_until_scene_end(item):
            end = float(duration)
        rows.append(
            {
                "idx": idx,
                "raw_item": raw_item,
                "item": item,
                "text": text,
                "start": float(start),
                "end": float(end),
                "is_media": is_media_row,
                "media_path": media_path,
                "is_video": is_video_m,
                "mw": mw,
                "mh": mh,
                "media_playback_speed": _resolve_hotword_media_playback_speed(
                    item, hd0, raw_item
                )
                if is_media_row
                else 1.0,
            }
        )
    return rows, center_media_specs


def _resolve_clear_timeline_exit_sfx_params(
    item: dict,
    hd0: dict,
    raw_item: dict | None,
) -> tuple[str, float, float]:
    """单条热词清除退场音效：路径、增益、最大时长；单条可在 JSON 中写 ``clear_timeline_exit_sfx`` 等覆盖 ``hotwords_defaults``。"""
    raw_item = raw_item if isinstance(raw_item, dict) else {}
    if "clear_timeline_exit_sfx" in raw_item:
        v = raw_item.get("clear_timeline_exit_sfx")
        path = str(v).strip() if v is not None else ""
    else:
        path = str(hd0.get("clear_timeline_exit_sfx") or "").strip()

    def _pick_float(key: str, default: float) -> float:
        for d in (raw_item, item, hd0):
            if not isinstance(d, dict) or key not in d:
                continue
            try:
                return float(d[key])
            except (TypeError, ValueError):
                continue
        return default

    gain_db = _pick_float("clear_timeline_exit_sfx_gain_db", -12.0)
    max_sec = max(0.05, _pick_float("clear_timeline_exit_sfx_max_duration_sec", 0.35))
    return path, gain_db, max_sec


def parse_hotword_timeline_clear_sfx_events(
    scene: dict,
    root: Path,
    library_dir: Path,
    scene_idx: int,
    canvas_h: int,
) -> list[dict]:
    """若条目中存在 ``_clear_timeline_exit``（当前互斥截断默认不写入），在 ``t0`` 叠短音效。通常为空列表。"""
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    lay0 = str(hd0.get("layout", "")).strip().lower()
    if lay0 not in ("left_stack_center", "bottom_stack_center"):
        return []
    d_hw = scene.get("_hotword_resolve_duration_sec")
    if d_hw is None:
        d_hw = float(scene.get("_subtitle_speech_duration", 0.0) or 0.0)
    else:
        d_hw = float(d_hw)
    if d_hw <= 1e-6:
        return []
    precompute_hotword_array_order_windows(scene, d_hw)
    if not _hotword_config_bool(hd0, hd0, "clear_text_when_follow_media", True):
        return []
    rows, center_specs = _left_stack_build_rows_and_center_specs(
        scene, d_hw, scene_idx, canvas_h
    )
    apply_hook_clear_before_to_rows_and_center_specs(
        scene, float(d_hw), rows, center_specs
    )
    _left_stack_cap_center_media_specs_ends_before_downstream_media(
        center_specs, rows, float(d_hw), scene, scene_idx
    )
    if not rows and not center_specs:
        return []
    n_kept = len(rows)
    if n_kept > 1:
        perm_t = sorted(
            range(n_kept),
            key=lambda i: (float(rows[i]["start"]), int(rows[i].get("idx", i))),
        )
        rows = [rows[i] for i in perm_t]
    _left_stack_cap_text_ends_before_downstream_media(
        rows, center_specs, float(d_hw), scene, scene_idx
    )
    events: list[dict] = []
    for spec in center_specs:
        cex = spec.get("_clear_timeline_exit")
        if not isinstance(cex, dict):
            continue
        item = spec.get("item") or {}
        raw_item = spec.get("raw_item")
        path_rel, gain_db, max_sec = _resolve_clear_timeline_exit_sfx_params(
            item, hd0, raw_item if isinstance(raw_item, dict) else None
        )
        if not path_rel:
            continue
        abs_path = (root / path_rel).resolve()
        if not abs_path.is_file():
            lib_path = (library_dir / path_rel).resolve()
            if lib_path.is_file():
                abs_path = lib_path
            else:
                print(
                    f"警告: 热词清除退场音效不存在 {path_rel}（画中 hotwords[{spec.get('idx')}]），已跳过",
                    file=sys.stderr,
                )
                continue
        t0 = float(cex["t0"])
        label = f"hotword_center_clear_idx{spec.get('idx', 0)}"
        events.append(
            {
                "path": abs_path,
                "t_sec": t0,
                "gain_db": gain_db,
                "max_duration_sec": max_sec,
                "label": label,
            }
        )
    for r in rows:
        cex = r.get("_clear_timeline_exit")
        if not isinstance(cex, dict):
            continue
        raw_item = r.get("raw_item")
        item = r.get("item") or {}
        path_rel, gain_db, max_sec = _resolve_clear_timeline_exit_sfx_params(
            item, hd0, raw_item if isinstance(raw_item, dict) else None
        )
        if not path_rel:
            continue
        abs_path = (root / path_rel).resolve()
        if not abs_path.is_file():
            lib_path = (library_dir / path_rel).resolve()
            if lib_path.is_file():
                abs_path = lib_path
            else:
                print(
                    f"警告: 热词清除退场音效不存在 {path_rel}（hotwords[{r.get('idx')}]），已跳过",
                    file=sys.stderr,
                )
                continue
        t0 = float(cex["t0"])
        label = f"hotword_clear_idx{r.get('idx', 0)}"
        events.append(
            {
                "path": abs_path,
                "t_sec": t0,
                "gain_db": gain_db,
                "max_duration_sec": max_sec,
                "label": label,
            }
        )
    return events


def append_hotwords_left_stack_center(
    base_vf: str,
    scene: dict,
    duration: float,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    canvas_w: int = 1280,
    *,
    upstream_fc: str | None = None,
    upstream_out_label: str = "outfc",
    upstream_vf_aux: list[dict] | None = None,
    canvas_fps: int = 30,
    hotwords_emit: str | None = None,
) -> tuple[str, str | None, list[Path], list[dict]]:
    """
    左侧单列纵向堆叠热词纸条：自上而下排列。
    首条出现时先单独垂直居中；后续条在列内出现时，整列在 `stack_vertical_transition_sec` 内
    平滑过渡到「当前条数」下的垂直居中（仅当 ``left_stack_height_cap_enabled`` 为 false 时走该平滑链）。
    **不**做横向滑向画面水平中心。

    **高度上限与队首淘汰**（默认开启）：沿口播时间线，当某时刻窗内已出现的热词（按出现顺序自上而下堆叠）
    与间距之和超过 ``画布高 × left_stack_max_height_fraction``（默认 0.75）时，从**最上方已显示**
    的那条开始移除，直至总高不超过上限或仅剩一条。
    被限高挤下但仍处于口播时间窗内的条，在退场窗内自**当前位置**沿竖直方向经 smoothstep **平滑上移**
    移出（路程与纸条高度、画布成比例），并同步淡出；退场时长不超过 ``stack_vertical_transition_sec`` 与口播窗终点。
    每条最终是否绘制还与其自身
    ``start``/``end`` 时间窗求交。
    当**后续**（``hotwords[]`` 中下标更大）出现画中 ``media`` / ``media_group`` 或左列小图 ``media`` 时：左列 **text** 在口播上早于该段素材且重叠的，将 ``end`` 截断到其 ``start`` 之前；左列 **media** 仅被 **media 类**（画中或左列小图）截断，**不会被后面的 text 截断**。画中多条 ``media`` / ``media_group`` 之间同样按时间线互斥截断（``hotwords_defaults.clear_text_when_follow_media``，默认 true）。
    时间线互斥截断时仅缩短 ``end``，**不**再生成截断 fade/左移或整幅 pendulum 退场窗。
    ``media_fill_canvas: false`` 的 **单条小框 media** 与 **media_group** 共用同一套逐格滤镜链：入场（间隙、错开、四向滑入等）与退场（窗内按格均分子窗、从左到右依次 pendulum）；单格时子窗即整段退场窗（仅画中素材，左列小图仍走左移逻辑）。

    无 `text` 的素材热词使用 `media`（图或视频路径）。``media_placement`` 为 ``center``（默认）时：
    默认 **铺满画布**（cover，叠在底轨之上），且**先于**左列文字绘制，不遮挡纸条；``media_fill_canvas: false``
    可改回小框居中（最大外接框见 ``hotword_center_media_max_w_px`` / ``_h_px``，单条可写 ``center_media_max_w_px`` 等覆盖）。
    ``media_group``（仅与 ``media_fill_canvas: false``）：数组内 **每项** 为路径字符串，或含 ``path``/``media`` 与可选 ``center_media_max_w_px`` / ``center_media_max_h_px`` / ``media_debug_frame`` 的对象；**父级热词上的** ``center_media_max_*`` / ``media_debug_frame`` 不约束整组。默认 **逐格** 叠画（单条小框 media 视为 1 格）：``media_group_gap_px`` 留水平间隙、``media_group_stagger_sec`` 与 ``media_group_enter_duration_sec`` 错时入场、随机四向滑入（``media_group_entry_anim_enabled``）；为 false 时回退为 ``hstack`` 整条居中。
    调试小框位置与边界时可设 ``media_debug_frame: true``（白描边；与指定 ``center_media_max_*`` 时的留白不同，留白区为透明底而非黑底）。``left_stack`` 或与旧稿仅写 ``image``/``video`` 时走左列小图。

    依赖 hotwords_defaults.layout: left_stack_center；字号由 uniform_font_size / font_size 统一。
    """
    uv_pre = list(upstream_vf_aux or [])
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )
    use_u = _hotwords_use_upstream_fc(upstream_fc)
    ff = find_font_file()
    font_piece = (
        [f"fontfile='{ffmpeg_escape_path(ff)}'"]
        if ff is not None and ff.is_file()
        else []
    )
    margin = _hotword_left_stack_scaled_px(scene, canvas_h, "left_stack_margin_px", 56.0)
    stack_gap = _hotword_left_stack_scaled_px(scene, canvas_h, "stack_gap_px", 12.0)
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    try:
        trans_d = float(hd0.get("stack_vertical_transition_sec", 0.48))
    except (TypeError, ValueError):
        trans_d = 0.48
    trans_d = max(0.08, trans_d)
    try:
        lh_frac = float(hd0.get("left_stack_max_height_fraction", 0.75))
    except (TypeError, ValueError):
        lh_frac = 0.75
    lh_frac = max(0.15, min(1.0, lh_frac))
    max_stack_h = float(canvas_h) * lh_frac
    _cap = hd0.get("left_stack_height_cap_enabled", True)
    if isinstance(_cap, str):
        cap_enabled = _cap.strip().lower() in ("1", "true", "yes", "on")
    else:
        cap_enabled = bool(_cap)

    rows, center_media_specs = _left_stack_build_rows_and_center_specs(
        scene, duration, scene_idx, canvas_h
    )
    apply_hook_clear_before_to_rows_and_center_specs(
        scene, float(duration), rows, center_media_specs
    )
    _left_stack_cap_center_media_specs_ends_before_downstream_media(
        center_media_specs, rows, float(duration), scene, scene_idx
    )
    for _spec in center_media_specs:
        if not _spec.get("media_group_per_cell_timeline"):
            continue
        g0 = float(_spec["start"])
        g1 = float(_spec["end"])
        for ent in _spec.get("media_group_entries") or []:
            if "cell_t0" not in ent:
                continue
            ent["cell_t0"] = max(g0, min(float(duration), float(ent["cell_t0"])))
            ent["cell_t1"] = max(
                float(ent["cell_t0"]) + 0.08,
                min(g1, float(ent["cell_t1"]), float(duration)),
            )

    n = len(rows)
    if n == 0 and not center_media_specs:
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )

    ops: list[dict] = []
    # 画中全幅 media 先叠入（在下层），左列文字与圆角纸条后绘（在上层），避免挡住纸条
    for spec in center_media_specs:
        st, en = float(spec["start"]), float(spec["end"])
        enable = f"between(t\\,{st:.3f}\\,{en:.3f})"
        fill = bool(spec.get("fill_canvas", True))
        cex = spec.get("_clear_timeline_exit")
        pend_ok = isinstance(cex, dict) and _hotword_config_bool(
            hd0, hd0, "clear_center_media_timeline_exit_pendulum", True
        )
        pend_extra: dict = {}
        if pend_ok:
            pend_extra["center_clear_exit"] = cex
        if fill:
            ops.append(
                {
                    "kind": "media",
                    "path": spec["media_path"],
                    "is_video": bool(spec["is_video"]),
                    "enable": enable,
                    "fill_canvas": True,
                    "ox": "0",
                    "oy": "0",
                    "tw": int(canvas_w),
                    "th": int(canvas_h),
                    "media_playback_speed": float(spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)),
                    **pend_extra,
                }
            )
        else:
            if spec.get("media_group_entries"):
                mg_entries = spec["media_group_entries"]
                cw_timeline = None
                if spec.get("media_group_per_cell_timeline"):
                    cw_timeline = [
                        (float(e["cell_t0"]), float(e["cell_t1"])) for e in mg_entries
                    ]
                mg_cells = _build_media_group_stagger_cells(
                    mg_entries,
                    st,
                    en,
                    scene,
                    hd0,
                    canvas_h,
                    scene_idx,
                    int(spec["idx"]),
                    cex if pend_ok else None,
                    cw_timeline,
                )
                if mg_cells is not None:
                    ops.append(
                        {
                            "kind": "media_group",
                            "media_group_cells": mg_cells,
                            "enable": enable,
                        }
                    )
                else:
                    ops.append(
                        {
                            "kind": "media_group",
                            "entries": mg_entries,
                            "enable": enable,
                            "ox": "(main_w-w)/2",
                            "oy": "(main_h-h)/2",
                            **pend_extra,
                        }
                    )
            else:
                # 单条小框 media：与 media_group 逐格共用 `_build_media_group_stagger_cells`（入场滑入 + 退场子窗 pendulum）
                one_entries = [
                    {
                        "path": spec["media_path"],
                        "is_video": bool(spec["is_video"]),
                        "cell_w": int(spec["mw"]),
                        "cell_h": int(spec["mh"]),
                        "debug_frame": bool(spec.get("media_debug_frame")),
                        "media_playback_speed": float(
                            spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                        ),
                    }
                ]
                mg_one = _build_media_group_stagger_cells(
                    one_entries,
                    st,
                    en,
                    scene,
                    hd0,
                    canvas_h,
                    scene_idx,
                    int(spec["idx"]),
                    cex if pend_ok else None,
                )
                if mg_one is not None:
                    ops.append(
                        {
                            "kind": "media_group",
                            "media_group_cells": mg_one,
                            "enable": enable,
                        }
                    )
                else:
                    ops.append(
                        {
                            "kind": "media",
                            "path": spec["media_path"],
                            "is_video": bool(spec["is_video"]),
                            "enable": enable,
                            "fill_canvas": False,
                            "media_debug_frame": bool(spec.get("media_debug_frame")),
                            "ox": "(main_w-w)/2",
                            "oy": "(main_h-h)/2",
                            "tw": int(spec["mw"]),
                            "th": int(spec["mh"]),
                            "media_playback_speed": float(
                                spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                            ),
                            **pend_extra,
                        }
                    )

    if n > 0:
        phs: list[int] = []
        pws: list[int] = []
        tws: list[int] = []
        ths: list[int] = []
        pls: list[int] = []
        pts: list[int] = []
        for r in rows:
            it = r["item"]
            if r.get("is_media"):
                mw_i = int(r["mw"])
                mh_i = int(r["mh"])
                phs.append(mh_i)
                pws.append(mw_i)
                tws.append(mw_i)
                ths.append(mh_i)
                pls.append(0)
                pts.append(0)
                continue
            paper_hw = hotword_paper_slip_enabled(it)
            fs = int(it.get("font_size", max(42, min(96, int(canvas_h * 0.05)))))
            bbw_str = resolve_paper_boxborderw_str(it, canvas_h) if paper_hw else "0|0|0|0"
            pt, pr, pb, pl = parse_paper_pad_four(bbw_str)
            tw, th = measure_hotword_text_bbox(ff, fs, r["text"]) if ff and ff.is_file() else (1, 1)
            pw = tw + pl + pr
            ph = th + pt + pb
            pws.append(pw)
            phs.append(ph)
            tws.append(tw)
            ths.append(th)
            pls.append(pl)
            pts.append(pt)

        # 列动画链依赖 starts_c 递增：按口播时间排序
        n_kept = len(rows)
        if n_kept > 1:
            perm_t = sorted(
                range(n_kept),
                key=lambda i: (float(rows[i]["start"]), int(rows[i].get("idx", i))),
            )
            rows = [rows[i] for i in perm_t]
            phs = [phs[i] for i in perm_t]
            pws = [pws[i] for i in perm_t]
            tws = [tws[i] for i in perm_t]
            ths = [ths[i] for i in perm_t]
            pls = [pls[i] for i in perm_t]
            pts = [pts[i] for i in perm_t]

        _left_stack_cap_text_ends_before_downstream_media(
            rows, center_media_specs, float(duration), scene, scene_idx
        )

        cap_enable_iv: list[list[tuple[float, float]]] | None = None
        cap_layout_seg: list[list[tuple[float, float, float, float]]] | None = None
        cap_eviction_exits: dict[int, list[tuple[float, float, float, float]]] | None = (
            None
        )
        y_off: list[float] = []
        o_left_dt, o_left_ov = "(0)", "(0)"
        if cap_enabled:
            raw_en, raw_lo = _left_stack_height_cap_time_segments(
                rows, phs, stack_gap, max_stack_h, float(duration)
            )
            cap_enable_iv = [
                _left_stack_intersect_spans(
                    raw_en[i], float(rows[i]["start"]), float(rows[i]["end"])
                )
                for i in range(n_kept)
            ]
            cap_layout_seg = raw_lo
            cap_eviction_exits = _left_stack_collect_eviction_exits(
                rows, phs, stack_gap, max_stack_h, float(duration), trans_d
            )
        else:
            _left_ix, y_off, _h_left = _pack_hotwords_single_column(phs, stack_gap)
            o_left_dt, o_left_ov = _build_column_origin_y_exprs(
                _left_ix, rows, phs, stack_gap, trans_d
            )

        for i, r in enumerate(rows):
            idx = r["idx"]
            it = r["item"]
            text = r["text"]
            start, end = r["start"], r["end"]
            pl_i, pt_i = pls[i], pts[i]
            ev_list: list[tuple[float, float, float, float]] = []
            if cap_enabled and cap_enable_iv is not None and cap_layout_seg is not None:
                enable_iv = cap_enable_iv[i]
                if cap_eviction_exits is not None:
                    ev_list = cap_eviction_exits.get(i, [])
                exit_time_iv = [(a, b) for a, b, _, _ in ev_list]
                enable_parts: list[str] = []
                if enable_iv:
                    enable_parts.append(_ffmpeg_enable_or_intervals(enable_iv))
                if exit_time_iv:
                    enable_parts.append(
                        _ffmpeg_enable_or_intervals(
                            _merge_float_intervals(exit_time_iv)
                        )
                    )
                enable = "+".join(enable_parts) if enable_parts else "0"
                lay = cap_layout_seg[i]
                if lay:
                    segs_dt = [
                        (a, b, f"(h/2-{H * 0.5:.6f})+{sk:.6f}")
                        for a, b, H, sk in lay
                    ]
                    segs_ov = [
                        (a, b, f"(main_h/2-{H * 0.5:.6f})+{sk:.6f}")
                        for a, b, H, sk in lay
                    ]
                    paper_top_dt = _ffmpeg_piecewise_between_expr(segs_dt, "0")
                    paper_top_ov = _ffmpeg_piecewise_between_expr(segs_ov, "0")
                else:
                    paper_top_dt = "(h/2)"
                    paper_top_ov = "(main_h/2)"
            else:
                enable = f"between(t\\,{start:.3f}\\,{end:.3f})"
                sk = float(y_off[i])
                od, oo = o_left_dt, o_left_ov
                paper_top_dt = f"({od})+{sk:.6f}"
                paper_top_ov = f"({oo})+{sk:.6f}"
            base_y_expr = f"({paper_top_dt})+{float(pt_i):.6f}"
            pw_i = float(pws[i])
            base_x_expr = f"{margin + float(pl_i):.6f}"
            origin_x_ov = f"{margin:.6f}"
            if r.get("is_media"):
                mw = int(r["mw"])
                mh = int(r["mh"])
                y_med = base_y_expr
                if ev_list:
                    slide_total = _left_stack_eviction_slide_px(float(phs[i]), int(canvas_h))
                    exit_dm: list[tuple[float, float, str]] = []
                    for B, Bend, H_old, sk_old in ev_list:
                        y0 = (
                            f"((h/2-{H_old * 0.5:.6f})+{sk_old + float(pt_i):.6f})"
                        )
                        yd = _left_stack_eviction_vertical_smooth_y_expr(
                            y0, B, Bend, slide_total
                        )
                        exit_dm.append((B, Bend, yd))
                    y_med = _ffmpeg_y_exit_outer_first(exit_dm, base_y_expr)
                slide_px_m = max(
                    96.0, min(float(canvas_w) * 0.42, margin + float(pws[i]) + 160.0)
                )
                mx = base_x_expr
                cex_m = r.get("_clear_timeline_exit")
                if cex_m:
                    # overlay 小图无法用主时间线 alpha 可靠淡出：与 slide 一致用左移退场
                    mx = _left_stack_apply_timeline_clear_exit_x(
                        mx,
                        float(cex_m["t0"]),
                        float(cex_m["t1"]),
                        slide_px_m,
                        "slide_left",
                    )
                ox_m = drawtext_expr_for_overlay(mx, mw, mh)
                oy_m = drawtext_expr_for_overlay(y_med, mw, mh)
                ops.append(
                    {
                        "kind": "media",
                        "path": r["media_path"],
                        "is_video": bool(r["is_video"]),
                        "enable": enable,
                        "ox": ox_m,
                        "oy": oy_m,
                        "tw": mw,
                        "th": mh,
                        "media_playback_speed": float(
                            r.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                        ),
                    }
                )
                continue
            tpath = work / f"_hotword_{scene_idx:03d}_{idx:02d}.txt"
            tpath.write_text(text, encoding="utf-8")
            paper_hw = hotword_paper_slip_enabled(it)
            fs = int(it.get("font_size", max(42, min(96, int(canvas_h * 0.05)))))
            font_color = str(it.get("font_color", "#F8E71C")).strip() or "#F8E71C"
            border_w = int(it.get("border_w", 1 if paper_hw else 3))
            x_expr = base_x_expr
            y_expr = base_y_expr
            esc = ffmpeg_escape_path(tpath.resolve())
            pieces = [
                *font_piece,
                f"textfile='{esc}'",
                f"fontsize={fs}",
                f"fontcolor={font_color}",
                f"borderw={border_w}",
                "bordercolor=black@0.75",
                f"x={x_expr}",
                f"y={y_expr}",
                "line_spacing=8",
            ]
            enter_preset = str(it.get("enter_preset", "none")).strip().lower() or "none"
            enter_duration = max(0.08, float(it.get("enter_duration_sec", 0.28)))
            alpha_expr = None
            if enter_preset in ("fade_up", "fade-in-up", "slide_up"):
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})+"
                    f"if(lt(t\\,{start:.3f})\\,28\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(1-(t-{start:.3f})/{enter_duration:.3f})*28\\,0))"
                )
            elif enter_preset in ("pop_in", "pop", "bounce_in"):
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})-"
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,"
                    f"(sin((t-{start:.3f})/{enter_duration:.3f}*PI))*16\\,0))"
                )
            elif enter_preset in ("paste", "sticker", "sticker_tap", "tap_down"):
                d = max(0.1, float(enter_duration))
                a_d = min(d, 0.18)
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + a_d:.3f})\\,(t-{start:.3f})/{a_d:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})-"
                    f"if(lt(t\\,{start:.3f})\\,18\\,"
                    f"if(lt(t\\,{start + d:.3f})\\,(1-(t-{start:.3f})/{d:.3f})*18\\,0))"
                )
            if ev_list:
                slide_total = _left_stack_eviction_slide_px(float(phs[i]), int(canvas_h))
                exit_dt_txt: list[tuple[float, float, str]] = []
                exit_ov_txt: list[tuple[float, float, str]] = []
                for B, Bend, H_old, sk_old in ev_list:
                    y0_dt = (
                        f"((h/2-{H_old * 0.5:.6f})+{sk_old + float(pt_i):.6f})"
                    )
                    y0_ov = f"((main_h/2-{H_old * 0.5:.6f})+{sk_old:.6f})"
                    yd = _left_stack_eviction_vertical_smooth_y_expr(
                        y0_dt, B, Bend, slide_total
                    )
                    yo = _left_stack_eviction_vertical_smooth_y_expr(
                        y0_ov, B, Bend, slide_total
                    )
                    exit_dt_txt.append((B, Bend, yd))
                    exit_ov_txt.append((B, Bend, yo))
                y_expr = _ffmpeg_y_exit_outer_first(exit_dt_txt, y_expr)
                paper_top_ov = _ffmpeg_y_exit_outer_first(exit_ov_txt, paper_top_ov)
                alpha_expr = _ffmpeg_alpha_with_eviction_exits(
                    alpha_expr,
                    [(a, b) for a, b, _, _ in ev_list],
                    trans_d,
                )
            slide_px = max(
                96.0, min(float(canvas_w) * 0.42, margin + float(pws[i]) + 160.0)
            )
            cex_row = r.get("_clear_timeline_exit")
            r_px_clear = hotword_paper_corner_radius_px(it, canvas_h) if paper_hw else 0
            if cex_row:
                t0c, t1c = float(cex_row["t0"]), float(cex_row["t1"])
                eff_mode = str(cex_row.get("mode", "slide_left"))
                if (
                    eff_mode == "fade"
                    and paper_hw
                    and r_px_clear > 0
                    and ff is not None
                    and ff.is_file()
                ):
                    eff_mode = "slide_left"
                x_expr = _left_stack_apply_timeline_clear_exit_x(
                    x_expr, t0c, t1c, slide_px, eff_mode
                )
                alpha_expr = _left_stack_apply_timeline_clear_exit_alpha(
                    alpha_expr, t0c, t1c, eff_mode
                )
                origin_x_ov = _left_stack_apply_timeline_clear_exit_x(
                    f"({margin:.6f})", t0c, t1c, slide_px, eff_mode
                )
            for pi, p in enumerate(pieces):
                if p.startswith("x="):
                    pieces[pi] = f"x={x_expr}"
                    break
            for pi, p in enumerate(pieces):
                if p.startswith("y="):
                    pieces[pi] = f"y={y_expr}"
                    break
            if alpha_expr is not None:
                pieces.append(f"alpha='{alpha_expr}'")
            if paper_hw:
                pieces.extend(
                    [
                        "shadowcolor=black@0.45",
                        "shadowx=4",
                        "shadowy=5",
                    ]
                )
    
            bbw_str = resolve_paper_boxborderw_str(it, canvas_h) if paper_hw else "0|0|0|0"
            pt, pr, pb, pl = parse_paper_pad_four(bbw_str)
            r_px = hotword_paper_corner_radius_px(it, canvas_h) if paper_hw else 0
            bcol = str(it.get("boxcolor", "#FFF1A6")).strip() or "#FFF1A6"
            fill_alpha = resolve_hotword_paper_fill_alpha(it)
            rounded_ok = False
            png_path: Path | None = None
            tw, th = tws[i], ths[i]
            if (
                paper_hw
                and bool(it.get("box", True))
                and r_px > 0
                and ff is not None
                and ff.is_file()
            ):
                pw = tw + pl + pr
                ph = th + pt + pb
                png_path = work / f"_hotword_paper_{scene_idx:03d}_{idx:02d}.png"
                rounded_ok = write_hotword_rounded_paper_png(
                    png_path, pw, ph, bcol, min(r_px, min(pw, ph) // 2), fill_alpha
                )
    
            if bool(it.get("box", True)):
                if paper_hw and not rounded_ok:
                    pieces.extend(
                        [
                            "box=1",
                            f"boxcolor={bcol}@{fill_alpha:.4f}",
                            f"boxborderw={bbw_str}",
                        ]
                    )
                elif not paper_hw:
                    pieces.extend(["box=1", "boxcolor=black@0.32", "boxborderw=12"])
            pieces.append(f"enable='{enable}'")
    
            y_final = base_y_expr
            for _p in pieces:
                if _p.startswith("y="):
                    y_final = _p[2:]
                    break
    
            if paper_hw and rounded_ok and png_path is not None:
                pc = [
                    p
                    for p in pieces
                    if not (
                        p.startswith("box=1")
                        or p.startswith("boxcolor=")
                        or p.startswith("boxborderw=")
                    )
                ]
                oy_paper = f"({paper_top_ov})"
                ops.append(
                    {
                        "rounded": True,
                        "png": png_path,
                        "ox_expr": origin_x_ov,
                        "oy_expr": oy_paper,
                        "subtract_pad_t": False,
                        "pad_t": pt,
                        "enable": enable,
                        "pieces": pc,
                        "y_expr": y_final,
                        "tw": int(tw),
                        "th": int(th),
                    }
                )
            else:
                ops.append({"rounded": False, "pieces": pieces})

    if hotwords_emit is not None:
        ops = _filter_hotword_ops_for_emit(ops, hotwords_emit)

    if not ops:
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )

    has_media = any(o.get("kind") in ("media", "media_group") for o in ops)
    if not any(o.get("rounded") for o in ops) and not has_media:
        if not use_u:
            vf = base_vf
            for o in ops:
                vf = f"{vf},drawtext=" + ":".join(o["pieces"])
            return vf, None, [], uv_pre
        cur_u = str(upstream_out_label or "outfc").strip() or "outfc"
        fc_full = str(upstream_fc).strip().rstrip(";")
        for j, o in enumerate(ops):
            nxt = "outfc" if j == len(ops) - 1 else f"hwls{j}"
            fc_full += f";[{cur_u}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}]"
            cur_u = nxt
        return "", fc_full, [], uv_pre

    # 与 filter 中 [1:v],[2:v],… 顺序一致：媒体与圆角 PNG 可能交错，不可拆成「先全部 PNG 再全部 media」
    vf_aux_ordered: list[dict] = []
    fc_parts, cur, in_idx = _hotwords_fc_chain_start(
        base_vf, upstream_fc if use_u else None, upstream_out_label, uv_pre
    )
    for j, o in enumerate(ops):
        is_last = j == len(ops) - 1
        nxt = "outfc" if is_last else f"hw{j+1}"
        if o.get("kind") == "media_group":
            en = o["enable"]
            if o.get("media_group_cells"):
                mg_cells = o["media_group_cells"]
                n_mg = len(mg_cells)
                for i, cell in enumerate(mg_cells):
                    pth = cell["path"]
                    is_vid = bool(cell["is_video"])
                    cw = max(8, int(cell["cw"]))
                    row_h = max(1, int(cell["row_h"]))
                    vf_aux_ordered.append(
                        {
                            "path": pth,
                            "mode": "stream_loop" if is_vid else "loop1",
                        }
                    )
                    vin = in_idx
                    lab = f"mg{j}_{i}"
                    _p_cell = Path(str(pth))
                    _spd_c = float(cell.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
                    _pre_c = _hotword_overlay_video_speed_prefix(
                        _p_cell, is_vid, _spd_c, canvas_fps
                    )
                    fc_parts.append(
                        f"[{vin}:v]{_pre_c}scale={cw}:{row_h}:force_original_aspect_ratio=decrease,"
                        f"format=rgba,pad={cw}:{row_h}:(ow-iw)/2:(oh-ih)/2:color=black@0.0,setsar=1[{lab}];"
                    )
                    lab_out = lab
                    if cell.get("debug_frame"):
                        labd = f"{lab}d"
                        fc_parts.append(
                            f"[{lab}]drawbox=x=0:y=0:w=iw:h=ih:t=2:color=white@0.92[{labd}];"
                        )
                        lab_out = labd
                    en_cell = cell["enable"]
                    ox_m = cell["x_expr"]
                    oy_m = cell["y_expr"]
                    is_final = (j == len(ops) - 1) and (i == n_mg - 1)
                    nxt_lab = "outfc" if is_final else f"mgc{j}_{i}"
                    fc_parts.append(
                        f"[{cur}][{lab_out}]overlay=x='{ox_m}':y='{oy_m}':format=auto:shortest=1:eval=1:enable='{en_cell}'[{nxt_lab}];"
                    )
                    cur = nxt_lab
                    in_idx += 1
                continue
            entries = o["entries"]
            n_g = len(entries)
            row_h = max(int(e["cell_h"]) for e in entries) if entries else 1
            strip_labels: list[str] = []
            for i, e in enumerate(entries):
                pth = e["path"]
                is_vid = bool(e["is_video"])
                cw = max(8, int(e["cell_w"]))
                vf_aux_ordered.append(
                    {
                        "path": pth,
                        "mode": "stream_loop" if is_vid else "loop1",
                    }
                )
                vin = in_idx + i
                lab = f"mg{j}_{i}"
                _p_e = Path(str(pth))
                _spd_e = float(e.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
                _pre_e = _hotword_overlay_video_speed_prefix(
                    _p_e, is_vid, _spd_e, canvas_fps
                )
                fc_parts.append(
                    f"[{vin}:v]{_pre_e}scale={cw}:{row_h}:force_original_aspect_ratio=decrease,"
                    f"format=rgba,pad={cw}:{row_h}:(ow-iw)/2:(oh-ih)/2:color=black@0.0,setsar=1[{lab}];"
                )
                lab_out = lab
                if e.get("debug_frame"):
                    labd = f"{lab}d"
                    fc_parts.append(
                        f"[{lab}]drawbox=x=0:y=0:w=iw:h=ih:t=2:color=white@0.92[{labd}];"
                    )
                    lab_out = labd
                strip_labels.append(lab_out)
            ins = "".join(f"[{lb}]" for lb in strip_labels)
            strip_out = f"mgstrip{j}"
            fc_parts.append(f"{ins}hstack=inputs={n_g}[{strip_out}];")
            ox_m, oy_m = o["ox"], o["oy"]
            cce = o.get("center_clear_exit")
            if isinstance(cce, dict):
                ox_m, oy_m = _center_media_overlay_xy_exprs_pendulum_drop(
                    o["ox"], o["oy"], float(cce["t0"]), float(cce["t1"])
                )
            fc_parts.append(
                f"[{cur}][{strip_out}]overlay=x='{ox_m}':y='{oy_m}':format=auto:shortest=1:eval=1:enable='{en}'[{nxt}];"
            )
            cur = nxt
            in_idx += n_g
            continue
        if o.get("kind") == "media":
            vf_aux_ordered.append(
                {
                    "path": o["path"],
                    "mode": "stream_loop" if o["is_video"] else "loop1",
                }
            )
            tw = int(o["tw"])
            th = int(o["th"])
            en = o["enable"]
            scn = f"hmed{j}"
            _p_med = Path(str(o["path"]))
            _spd_m = float(o.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
            _pre_m = _hotword_overlay_video_speed_prefix(
                _p_med, bool(o["is_video"]), _spd_m, canvas_fps
            )
            if o.get("fill_canvas"):
                # cover 铺满主画面：显式居中 crop（两参数 crop 在部分 ffmpeg 上默认 x/y 不可靠）
                fc_parts.append(
                    f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=increase,"
                    f"crop={tw}:{th}:(iw-{tw})/2:(ih-{th})/2,setsar=1[{scn}];"
                )
                ox, oy = "0", "0"
            else:
                if o.get("media_debug_frame"):
                    fc_parts.append(
                        f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1,"
                        f"drawbox=x=0:y=0:w=iw:h=ih:t=3:color=white@0.92[{scn}];"
                    )
                else:
                    fc_parts.append(
                        f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1[{scn}];"
                    )
                ox = o["ox"]
                oy = o["oy"]
            cce_m = o.get("center_clear_exit")
            if isinstance(cce_m, dict):
                ox, oy = _center_media_overlay_xy_exprs_pendulum_drop(
                    ox, oy, float(cce_m["t0"]), float(cce_m["t1"])
                )
            fc_parts.append(
                f"[{cur}][{scn}]overlay=x='{ox}':y='{oy}':format=auto:shortest=1:eval=1:enable='{en}'[{nxt}];"
            )
            cur = nxt
            in_idx += 1
            continue
        if not o.get("rounded"):
            fc_parts.append(f"[{cur}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
            cur = nxt
            continue
        vf_aux_ordered.append({"path": o["png"], "mode": "loop1"})
        if o.get("ox_expr") is not None:
            ox = o["ox_expr"]
        else:
            ox = f"(main_w-w)/2+{o['dx']:.4f}"
        if o.get("subtract_pad_t", True):
            oy = (
                f"({drawtext_expr_for_overlay(o['y_expr'], o['tw'], o['th'])})"
                f"-{int(o['pad_t'])}"
            )
        else:
            oy = drawtext_expr_for_overlay(o["oy_expr"], o["tw"], o["th"])
        en = o["enable"]
        ov_label = f"hw{j}ov"
        fc_parts.append(
            f"[{cur}][{in_idx}:v]overlay=x='{ox}':y='{oy}':format=auto:shortest=1:eval=1:enable='{en}'[{ov_label}];"
        )
        fc_parts.append(f"[{ov_label}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
        cur = nxt
        in_idx += 1

    return "", "".join(fc_parts), [], uv_pre + vf_aux_ordered


def append_hotwords_bottom_stack_center(
    base_vf: str,
    scene: dict,
    duration: float,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    canvas_w: int = 1280,
    *,
    upstream_fc: str | None = None,
    upstream_out_label: str = "outfc",
    upstream_vf_aux: list[dict] | None = None,
    canvas_fps: int = 30,
    hotwords_emit: str | None = None,
) -> tuple[str, str | None, list[Path], list[dict]]:
    """
    底部横向堆叠热词纸条：自左向右排列，整行在水平方向居中。
    首条出现时单独置于底部居中；后续条出现时，整行在 ``stack_vertical_transition_sec`` 内
    平滑过渡到「当前条数」下的水平居中（仅当 ``bottom_stack_width_cap_enabled`` 为 false 时走该平滑链）。

    **宽度上限与队首淘汰**（默认开启）：沿口播时间线，当某时刻窗内已出现的热词（按出现顺序自左向右）
    与间距之和超过 ``画布宽 × bottom_stack_max_width_fraction``（默认 0.75）时，从**最左侧已显示**
    的那条开始移除，直至总宽不超过上限或仅剩一条。
    被限宽移出堆叠时**瞬时**消失（无水平滑移/淡出；与左列限高挤出退场不同）。

    画中 ``media`` / ``media_group``、口播互斥截断（仅缩短 ``end``，无截断 fade 退场）等与 ``append_hotwords_left_stack_center`` 共用同一套逻辑。

    依赖 hotwords_defaults.layout: bottom_stack_center；字号由 uniform_font_size / font_size 统一。
    """
    uv_pre = list(upstream_vf_aux or [])
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )
    use_u = _hotwords_use_upstream_fc(upstream_fc)
    ff = find_font_file()
    font_piece = (
        [f"fontfile='{ffmpeg_escape_path(ff)}'"]
        if ff is not None and ff.is_file()
        else []
    )
    bottom_m = _hotword_left_stack_scaled_px(
        scene, canvas_h, "bottom_stack_margin_px", 48.0
    )
    stack_gap = _hotword_left_stack_scaled_px(scene, canvas_h, "stack_gap_px", 12.0)
    hd0 = scene.get("hotwords_defaults")
    if not isinstance(hd0, dict):
        hd0 = scene.get("hotword_defaults")
    if not isinstance(hd0, dict):
        hd0 = {}
    try:
        trans_d = float(hd0.get("stack_vertical_transition_sec", 0.48))
    except (TypeError, ValueError):
        trans_d = 0.48
    trans_d = max(0.08, trans_d)
    try:
        lw_frac = float(hd0.get("bottom_stack_max_width_fraction", 0.75))
    except (TypeError, ValueError):
        lw_frac = 0.75
    lw_frac = max(0.15, min(1.0, lw_frac))
    max_stack_w = float(canvas_w) * lw_frac
    _bcap = hd0.get("bottom_stack_width_cap_enabled", True)
    if isinstance(_bcap, str):
        cap_enabled = _bcap.strip().lower() in ("1", "true", "yes", "on")
    else:
        cap_enabled = bool(_bcap)

    rows, center_media_specs = _left_stack_build_rows_and_center_specs(
        scene, duration, scene_idx, canvas_h
    )
    apply_hook_clear_before_to_rows_and_center_specs(
        scene, float(duration), rows, center_media_specs
    )
    _left_stack_cap_center_media_specs_ends_before_downstream_media(
        center_media_specs, rows, float(duration), scene, scene_idx
    )
    for _spec in center_media_specs:
        if not _spec.get("media_group_per_cell_timeline"):
            continue
        g0 = float(_spec["start"])
        g1 = float(_spec["end"])
        for ent in _spec.get("media_group_entries") or []:
            if "cell_t0" not in ent:
                continue
            ent["cell_t0"] = max(g0, min(float(duration), float(ent["cell_t0"])))
            ent["cell_t1"] = max(
                float(ent["cell_t0"]) + 0.08,
                min(g1, float(ent["cell_t1"]), float(duration)),
            )

    n = len(rows)
    if n == 0 and not center_media_specs:
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )

    ops: list[dict] = []
    for spec in center_media_specs:
        st, en = float(spec["start"]), float(spec["end"])
        enable = f"between(t\\,{st:.3f}\\,{en:.3f})"
        fill = bool(spec.get("fill_canvas", True))
        cex = spec.get("_clear_timeline_exit")
        pend_ok = isinstance(cex, dict) and _hotword_config_bool(
            hd0, hd0, "clear_center_media_timeline_exit_pendulum", True
        )
        pend_extra: dict = {}
        if pend_ok:
            pend_extra["center_clear_exit"] = cex
        if fill:
            ops.append(
                {
                    "kind": "media",
                    "path": spec["media_path"],
                    "is_video": bool(spec["is_video"]),
                    "enable": enable,
                    "fill_canvas": True,
                    "ox": "0",
                    "oy": "0",
                    "tw": int(canvas_w),
                    "th": int(canvas_h),
                    "media_playback_speed": float(spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)),
                    **pend_extra,
                }
            )
        else:
            if spec.get("media_group_entries"):
                mg_entries = spec["media_group_entries"]
                cw_timeline = None
                if spec.get("media_group_per_cell_timeline"):
                    cw_timeline = [
                        (float(e["cell_t0"]), float(e["cell_t1"])) for e in mg_entries
                    ]
                mg_cells = _build_media_group_stagger_cells(
                    mg_entries,
                    st,
                    en,
                    scene,
                    hd0,
                    canvas_h,
                    scene_idx,
                    int(spec["idx"]),
                    cex if pend_ok else None,
                    cw_timeline,
                )
                if mg_cells is not None:
                    ops.append(
                        {
                            "kind": "media_group",
                            "media_group_cells": mg_cells,
                            "enable": enable,
                        }
                    )
                else:
                    ops.append(
                        {
                            "kind": "media_group",
                            "entries": mg_entries,
                            "enable": enable,
                            "ox": "(main_w-w)/2",
                            "oy": "(main_h-h)/2",
                            **pend_extra,
                        }
                    )
            else:
                one_entries = [
                    {
                        "path": spec["media_path"],
                        "is_video": bool(spec["is_video"]),
                        "cell_w": int(spec["mw"]),
                        "cell_h": int(spec["mh"]),
                        "debug_frame": bool(spec.get("media_debug_frame")),
                        "media_playback_speed": float(
                            spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                        ),
                    }
                ]
                mg_one = _build_media_group_stagger_cells(
                    one_entries,
                    st,
                    en,
                    scene,
                    hd0,
                    canvas_h,
                    scene_idx,
                    int(spec["idx"]),
                    cex if pend_ok else None,
                )
                if mg_one is not None:
                    ops.append(
                        {
                            "kind": "media_group",
                            "media_group_cells": mg_one,
                            "enable": enable,
                        }
                    )
                else:
                    ops.append(
                        {
                            "kind": "media",
                            "path": spec["media_path"],
                            "is_video": bool(spec["is_video"]),
                            "enable": enable,
                            "fill_canvas": False,
                            "media_debug_frame": bool(spec.get("media_debug_frame")),
                            "ox": "(main_w-w)/2",
                            "oy": "(main_h-h)/2",
                            "tw": int(spec["mw"]),
                            "th": int(spec["mh"]),
                            "media_playback_speed": float(
                                spec.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                            ),
                            **pend_extra,
                        }
                    )

    if n > 0:
        phs: list[int] = []
        pws: list[int] = []
        tws: list[int] = []
        ths: list[int] = []
        pls: list[int] = []
        pts: list[int] = []
        for r in rows:
            it = r["item"]
            if r.get("is_media"):
                mw_i = int(r["mw"])
                mh_i = int(r["mh"])
                phs.append(mh_i)
                pws.append(mw_i)
                tws.append(mw_i)
                ths.append(mh_i)
                pls.append(0)
                pts.append(0)
                continue
            paper_hw = hotword_paper_slip_enabled(it)
            fs = int(it.get("font_size", max(42, min(96, int(canvas_h * 0.05)))))
            bbw_str = resolve_paper_boxborderw_str(it, canvas_h) if paper_hw else "0|0|0|0"
            pt, pr, pb, pl = parse_paper_pad_four(bbw_str)
            tw, th = measure_hotword_text_bbox(ff, fs, r["text"]) if ff and ff.is_file() else (1, 1)
            pw = tw + pl + pr
            ph = th + pt + pb
            pws.append(pw)
            phs.append(ph)
            tws.append(tw)
            ths.append(th)
            pls.append(pl)
            pts.append(pt)

        n_kept = len(rows)
        if n_kept > 1:
            perm_t = sorted(
                range(n_kept),
                key=lambda i: (float(rows[i]["start"]), int(rows[i].get("idx", i))),
            )
            rows = [rows[i] for i in perm_t]
            phs = [phs[i] for i in perm_t]
            pws = [pws[i] for i in perm_t]
            tws = [tws[i] for i in perm_t]
            ths = [ths[i] for i in perm_t]
            pls = [pls[i] for i in perm_t]
            pts = [pts[i] for i in perm_t]

        _left_stack_cap_text_ends_before_downstream_media(
            rows, center_media_specs, float(duration), scene, scene_idx
        )

        cap_enable_iv: list[list[tuple[float, float]]] | None = None
        cap_layout_seg: list[list[tuple[float, float, float, float]]] | None = None
        x_off: list[float] = []
        o_row_dt, o_row_ov = "(0)", "(0)"
        if cap_enabled:
            raw_en, raw_lo = _bottom_stack_width_cap_time_segments(
                rows, pws, stack_gap, max_stack_w, float(duration)
            )
            cap_enable_iv = [
                _left_stack_intersect_spans(
                    raw_en[i], float(rows[i]["start"]), float(rows[i]["end"])
                )
                for i in range(n_kept)
            ]
            cap_layout_seg = raw_lo
        else:
            _row_ix, x_off, _w_row = _pack_hotwords_single_row(pws, stack_gap)
            o_row_dt, o_row_ov = _build_row_origin_x_exprs(
                _row_ix, rows, pws, stack_gap, trans_d
            )

        for i, r in enumerate(rows):
            idx = r["idx"]
            it = r["item"]
            text = r["text"]
            start, end = r["start"], r["end"]
            pl_i, pt_i = pls[i], pts[i]
            if cap_enabled and cap_enable_iv is not None and cap_layout_seg is not None:
                enable_iv = cap_enable_iv[i]
                enable = (
                    _ffmpeg_enable_or_intervals(enable_iv) if enable_iv else "0"
                )
                lay = cap_layout_seg[i]
                if lay:
                    segs_dt = [
                        (a, b, f"(w/2-{W * 0.5:.6f})+{sk:.6f}")
                        for a, b, W, sk in lay
                    ]
                    segs_ov = [
                        (a, b, f"(main_w/2-{W * 0.5:.6f})+{sk:.6f}")
                        for a, b, W, sk in lay
                    ]
                    paper_left_dt = _ffmpeg_piecewise_between_expr(segs_dt, "0")
                    paper_left_ov = _ffmpeg_piecewise_between_expr(segs_ov, "0")
                else:
                    paper_left_dt = "(w/2)"
                    paper_left_ov = "(main_w/2)"
            else:
                enable = f"between(t\\,{start:.3f}\\,{end:.3f})"
                sk = float(x_off[i])
                od, oo = o_row_dt, o_row_ov
                paper_left_dt = f"({od})+{sk:.6f}"
                paper_left_ov = f"({oo})+{sk:.6f}"
            base_x_expr = f"({paper_left_dt})+{float(pl_i):.6f}"
            base_y_expr = (
                f"(h-{bottom_m:.6f}-{float(phs[i]):.6f})+{float(pt_i):.6f}"
            )
            origin_x_ov = f"({paper_left_ov})"
            if r.get("is_media"):
                mw = int(r["mw"])
                mh = int(r["mh"])
                x_med = base_x_expr
                slide_px_m = max(
                    96.0,
                    min(
                        float(canvas_h) * 0.42,
                        bottom_m + float(phs[i]) + 160.0,
                    ),
                )
                y_med = base_y_expr
                cex_m = r.get("_clear_timeline_exit")
                if cex_m:
                    x_med = _left_stack_apply_timeline_clear_exit_x(
                        x_med,
                        float(cex_m["t0"]),
                        float(cex_m["t1"]),
                        slide_px_m,
                        "slide_left",
                    )
                ox_m = drawtext_expr_for_overlay(x_med, mw, mh)
                oy_m = drawtext_expr_for_overlay(y_med, mw, mh)
                ops.append(
                    {
                        "kind": "media",
                        "path": r["media_path"],
                        "is_video": bool(r["is_video"]),
                        "enable": enable,
                        "ox": ox_m,
                        "oy": oy_m,
                        "tw": mw,
                        "th": mh,
                        "media_playback_speed": float(
                            r.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED)
                        ),
                    }
                )
                continue
            tpath = work / f"_hotword_{scene_idx:03d}_{idx:02d}.txt"
            tpath.write_text(text, encoding="utf-8")
            paper_hw = hotword_paper_slip_enabled(it)
            fs = int(it.get("font_size", max(42, min(96, int(canvas_h * 0.05)))))
            font_color = str(it.get("font_color", "#F8E71C")).strip() or "#F8E71C"
            border_w = int(it.get("border_w", 1 if paper_hw else 3))
            x_expr = base_x_expr
            y_expr = base_y_expr
            esc = ffmpeg_escape_path(tpath.resolve())
            pieces = [
                *font_piece,
                f"textfile='{esc}'",
                f"fontsize={fs}",
                f"fontcolor={font_color}",
                f"borderw={border_w}",
                "bordercolor=black@0.75",
                f"x={x_expr}",
                f"y={y_expr}",
                "line_spacing=8",
            ]
            enter_preset = str(it.get("enter_preset", "none")).strip().lower() or "none"
            enter_duration = max(0.08, float(it.get("enter_duration_sec", 0.28)))
            alpha_expr = None
            if enter_preset in ("fade_up", "fade-in-up", "slide_up"):
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})+"
                    f"if(lt(t\\,{start:.3f})\\,28\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(1-(t-{start:.3f})/{enter_duration:.3f})*28\\,0))"
                )
            elif enter_preset in ("pop_in", "pop", "bounce_in"):
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})-"
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + enter_duration:.3f})\\,"
                    f"(sin((t-{start:.3f})/{enter_duration:.3f}*PI))*16\\,0))"
                )
            elif enter_preset in ("paste", "sticker", "sticker_tap", "tap_down"):
                d = max(0.1, float(enter_duration))
                a_d = min(d, 0.18)
                alpha_expr = (
                    f"if(lt(t\\,{start:.3f})\\,0\\,"
                    f"if(lt(t\\,{start + a_d:.3f})\\,(t-{start:.3f})/{a_d:.3f}\\,1))"
                )
                y_expr = (
                    f"({base_y_expr})-"
                    f"if(lt(t\\,{start:.3f})\\,18\\,"
                    f"if(lt(t\\,{start + d:.3f})\\,(1-(t-{start:.3f})/{d:.3f})*18\\,0))"
                )
            slide_px = max(
                96.0,
                min(
                    float(canvas_h) * 0.42,
                    bottom_m + float(phs[i]) + 160.0,
                ),
            )
            cex_row = r.get("_clear_timeline_exit")
            r_px_clear = hotword_paper_corner_radius_px(it, canvas_h) if paper_hw else 0
            if cex_row:
                t0c, t1c = float(cex_row["t0"]), float(cex_row["t1"])
                eff_mode = str(cex_row.get("mode", "slide_left"))
                if (
                    eff_mode == "fade"
                    and paper_hw
                    and r_px_clear > 0
                    and ff is not None
                    and ff.is_file()
                ):
                    eff_mode = "slide_left"
                x_expr = _left_stack_apply_timeline_clear_exit_x(
                    x_expr, t0c, t1c, slide_px, eff_mode
                )
                alpha_expr = _left_stack_apply_timeline_clear_exit_alpha(
                    alpha_expr, t0c, t1c, eff_mode
                )
                origin_x_ov = _left_stack_apply_timeline_clear_exit_x(
                    origin_x_ov, t0c, t1c, slide_px, eff_mode
                )
            for pi, p in enumerate(pieces):
                if p.startswith("x="):
                    pieces[pi] = f"x={x_expr}"
                    break
            for pi, p in enumerate(pieces):
                if p.startswith("y="):
                    pieces[pi] = f"y={y_expr}"
                    break
            if alpha_expr is not None:
                pieces.append(f"alpha='{alpha_expr}'")
            if paper_hw:
                pieces.extend(
                    [
                        "shadowcolor=black@0.45",
                        "shadowx=4",
                        "shadowy=5",
                    ]
                )

            bbw_str = resolve_paper_boxborderw_str(it, canvas_h) if paper_hw else "0|0|0|0"
            pt, pr, pb, pl = parse_paper_pad_four(bbw_str)
            r_px = hotword_paper_corner_radius_px(it, canvas_h) if paper_hw else 0
            bcol = str(it.get("boxcolor", "#FFF1A6")).strip() or "#FFF1A6"
            fill_alpha = resolve_hotword_paper_fill_alpha(it)
            rounded_ok = False
            png_path: Path | None = None
            tw, th = tws[i], ths[i]
            if (
                paper_hw
                and bool(it.get("box", True))
                and r_px > 0
                and ff is not None
                and ff.is_file()
            ):
                pw = tw + pl + pr
                ph = th + pt + pb
                png_path = work / f"_hotword_paper_{scene_idx:03d}_{idx:02d}.png"
                rounded_ok = write_hotword_rounded_paper_png(
                    png_path, pw, ph, bcol, min(r_px, min(pw, ph) // 2), fill_alpha
                )

            if bool(it.get("box", True)):
                if paper_hw and not rounded_ok:
                    pieces.extend(
                        [
                            "box=1",
                            f"boxcolor={bcol}@{fill_alpha:.4f}",
                            f"boxborderw={bbw_str}",
                        ]
                    )
                elif not paper_hw:
                    pieces.extend(["box=1", "boxcolor=black@0.32", "boxborderw=12"])
            pieces.append(f"enable='{enable}'")

            y_final = base_y_expr
            for _p in pieces:
                if _p.startswith("y="):
                    y_final = _p[2:]
                    break

            oy_paper_num = float(canvas_h) - bottom_m - float(phs[i])
            oy_paper = f"{oy_paper_num:.6f}"

            if paper_hw and rounded_ok and png_path is not None:
                pc = [
                    p
                    for p in pieces
                    if not (
                        p.startswith("box=1")
                        or p.startswith("boxcolor=")
                        or p.startswith("boxborderw=")
                    )
                ]
                ops.append(
                    {
                        "rounded": True,
                        "png": png_path,
                        "ox_expr": origin_x_ov,
                        "oy_expr": oy_paper,
                        "subtract_pad_t": False,
                        "pad_t": pt,
                        "enable": enable,
                        "pieces": pc,
                        "y_expr": y_final,
                        "tw": int(tw),
                        "th": int(th),
                    }
                )
            else:
                ops.append({"rounded": False, "pieces": pieces})

    if hotwords_emit is not None:
        ops = _filter_hotword_ops_for_emit(ops, hotwords_emit)

    if not ops:
        return _hotwords_return_passthrough_upstream(
            base_vf, upstream_fc, upstream_vf_aux
        )

    has_media = any(o.get("kind") in ("media", "media_group") for o in ops)
    if not any(o.get("rounded") for o in ops) and not has_media:
        if not use_u:
            vf = base_vf
            for o in ops:
                vf = f"{vf},drawtext=" + ":".join(o["pieces"])
            return vf, None, [], uv_pre
        cur_u = str(upstream_out_label or "outfc").strip() or "outfc"
        fc_full = str(upstream_fc).strip().rstrip(";")
        for j, o in enumerate(ops):
            nxt = "outfc" if j == len(ops) - 1 else f"hwbs{j}"
            fc_full += f";[{cur_u}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}]"
            cur_u = nxt
        return "", fc_full, [], uv_pre

    vf_aux_ordered: list[dict] = []
    fc_parts, cur, in_idx = _hotwords_fc_chain_start(
        base_vf, upstream_fc if use_u else None, upstream_out_label, uv_pre
    )
    for j, o in enumerate(ops):
        is_last = j == len(ops) - 1
        nxt = "outfc" if is_last else f"hw{j+1}"
        if o.get("kind") == "media_group":
            en = o["enable"]
            if o.get("media_group_cells"):
                mg_cells = o["media_group_cells"]
                n_mg = len(mg_cells)
                for i, cell in enumerate(mg_cells):
                    pth = cell["path"]
                    is_vid = bool(cell["is_video"])
                    cw = max(8, int(cell["cw"]))
                    row_h = max(1, int(cell["row_h"]))
                    vf_aux_ordered.append(
                        {
                            "path": pth,
                            "mode": "stream_loop" if is_vid else "loop1",
                        }
                    )
                    vin = in_idx
                    lab = f"mg{j}_{i}"
                    _p_cell = Path(str(pth))
                    _spd_c = float(cell.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
                    _pre_c = _hotword_overlay_video_speed_prefix(
                        _p_cell, is_vid, _spd_c, canvas_fps
                    )
                    fc_parts.append(
                        f"[{vin}:v]{_pre_c}scale={cw}:{row_h}:force_original_aspect_ratio=decrease,"
                        f"format=rgba,pad={cw}:{row_h}:(ow-iw)/2:(oh-ih)/2:color=black@0.0,setsar=1[{lab}];"
                    )
                    lab_out = lab
                    if cell.get("debug_frame"):
                        labd = f"{lab}d"
                        fc_parts.append(
                            f"[{lab}]drawbox=x=0:y=0:w=iw:h=ih:t=2:color=white@0.92[{labd}];"
                        )
                        lab_out = labd
                    en_cell = cell["enable"]
                    ox_m = cell["x_expr"]
                    oy_m = cell["y_expr"]
                    is_final = (j == len(ops) - 1) and (i == n_mg - 1)
                    nxt_lab = "outfc" if is_final else f"mgc{j}_{i}"
                    fc_parts.append(
                        f"[{cur}][{lab_out}]overlay=x='{ox_m}':y='{oy_m}':format=auto:shortest=1:eval=1:enable='{en_cell}'[{nxt_lab}];"
                    )
                    cur = nxt_lab
                    in_idx += 1
                continue
            entries = o["entries"]
            n_g = len(entries)
            row_h = max(int(e["cell_h"]) for e in entries) if entries else 1
            strip_labels: list[str] = []
            for i, e in enumerate(entries):
                pth = e["path"]
                is_vid = bool(e["is_video"])
                cw = max(8, int(e["cell_w"]))
                vf_aux_ordered.append(
                    {
                        "path": pth,
                        "mode": "stream_loop" if is_vid else "loop1",
                    }
                )
                vin = in_idx + i
                lab = f"mg{j}_{i}"
                _p_e = Path(str(pth))
                _spd_e = float(e.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
                _pre_e = _hotword_overlay_video_speed_prefix(
                    _p_e, is_vid, _spd_e, canvas_fps
                )
                fc_parts.append(
                    f"[{vin}:v]{_pre_e}scale={cw}:{row_h}:force_original_aspect_ratio=decrease,"
                    f"format=rgba,pad={cw}:{row_h}:(ow-iw)/2:(oh-ih)/2:color=black@0.0,setsar=1[{lab}];"
                )
                lab_out = lab
                if e.get("debug_frame"):
                    labd = f"{lab}d"
                    fc_parts.append(
                        f"[{lab}]drawbox=x=0:y=0:w=iw:h=ih:t=2:color=white@0.92[{labd}];"
                    )
                    lab_out = labd
                strip_labels.append(lab_out)
            ins = "".join(f"[{lb}]" for lb in strip_labels)
            strip_out = f"mgstrip{j}"
            fc_parts.append(f"{ins}hstack=inputs={n_g}[{strip_out}];")
            ox_m, oy_m = o["ox"], o["oy"]
            cce = o.get("center_clear_exit")
            if isinstance(cce, dict):
                ox_m, oy_m = _center_media_overlay_xy_exprs_pendulum_drop(
                    o["ox"], o["oy"], float(cce["t0"]), float(cce["t1"])
                )
            fc_parts.append(
                f"[{cur}][{strip_out}]overlay=x='{ox_m}':y='{oy_m}':format=auto:shortest=1:eval=1:enable='{en}'[{nxt}];"
            )
            cur = nxt
            in_idx += n_g
            continue
        if o.get("kind") == "media":
            vf_aux_ordered.append(
                {
                    "path": o["path"],
                    "mode": "stream_loop" if o["is_video"] else "loop1",
                }
            )
            tw = int(o["tw"])
            th = int(o["th"])
            en = o["enable"]
            scn = f"hmed{j}"
            _p_med = Path(str(o["path"]))
            _spd_m = float(o.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
            _pre_m = _hotword_overlay_video_speed_prefix(
                _p_med, bool(o["is_video"]), _spd_m, canvas_fps
            )
            if o.get("fill_canvas"):
                fc_parts.append(
                    f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=increase,"
                    f"crop={tw}:{th}:(iw-{tw})/2:(ih-{th})/2,setsar=1[{scn}];"
                )
                ox, oy = "0", "0"
            else:
                if o.get("media_debug_frame"):
                    fc_parts.append(
                        f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1,"
                        f"drawbox=x=0:y=0:w=iw:h=ih:t=3:color=white@0.92[{scn}];"
                    )
                else:
                    fc_parts.append(
                        f"[{in_idx}:v]{_pre_m}scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1[{scn}];"
                    )
                ox = o["ox"]
                oy = o["oy"]
            cce_m = o.get("center_clear_exit")
            if isinstance(cce_m, dict):
                ox, oy = _center_media_overlay_xy_exprs_pendulum_drop(
                    ox, oy, float(cce_m["t0"]), float(cce_m["t1"])
                )
            fc_parts.append(
                f"[{cur}][{scn}]overlay=x='{ox}':y='{oy}':format=auto:shortest=1:eval=1:enable='{en}'[{nxt}];"
            )
            cur = nxt
            in_idx += 1
            continue
        if not o.get("rounded"):
            fc_parts.append(f"[{cur}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
            cur = nxt
            continue
        vf_aux_ordered.append({"path": o["png"], "mode": "loop1"})
        if o.get("ox_expr") is not None:
            ox = o["ox_expr"]
        else:
            ox = f"(main_w-w)/2+{o['dx']:.4f}"
        if o.get("subtract_pad_t", True):
            oy = (
                f"({drawtext_expr_for_overlay(o['y_expr'], o['tw'], o['th'])})"
                f"-{int(o['pad_t'])}"
            )
        else:
            oy = drawtext_expr_for_overlay(o["oy_expr"], o["tw"], o["th"])
        en = o["enable"]
        ov_label = f"hw{j}ov"
        fc_parts.append(
            f"[{cur}][{in_idx}:v]overlay=x='{ox}':y='{oy}':format=auto:shortest=1:eval=1:enable='{en}'[{ov_label}];"
        )
        fc_parts.append(f"[{ov_label}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
        cur = nxt
        in_idx += 1

    return "", "".join(fc_parts), [], uv_pre + vf_aux_ordered


def _hotwords_use_upstream_fc(upstream_fc: str | None) -> bool:
    return upstream_fc is not None and bool(str(upstream_fc).strip())


def _hotwords_return_passthrough_upstream(
    base_vf: str,
    upstream_fc: str | None,
    upstream_vf_aux: list[dict] | None,
) -> tuple[str, str | None, list[Path], list[dict]]:
    """本层无热词滤镜时仍返回上游 filter_complex（钩子叠层），避免 vf 为空且 fc 被丢弃。"""
    uv_pre = list(upstream_vf_aux or [])
    if _hotwords_use_upstream_fc(upstream_fc):
        u = str(upstream_fc).strip().rstrip(";")
        if u:
            return "", u, [], uv_pre
    return base_vf, None, [], uv_pre


def _hotwords_fc_chain_start(
    base_vf: str,
    upstream_fc: str | None,
    upstream_out_label: str,
    upstream_vf_aux: list[dict],
) -> tuple[list[str], str, int]:
    """filter_complex 热词链起点：无 upstream 时为 ``[0:v]{base_vf}[hw0]``；有 upstream 时接在钩子滤镜尾标签之后。"""
    n_ext = len(upstream_vf_aux)
    if _hotwords_use_upstream_fc(upstream_fc):
        u = str(upstream_fc).strip().rstrip(";")
        return [f"{u};"], str(upstream_out_label or "outfc").strip() or "outfc", 1 + n_ext
    return [f"[0:v]{base_vf}[hw0];"], "hw0", 1


def append_hotwords_vf(
    base_vf: str,
    scene: dict,
    duration: float,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    canvas_w: int = 1280,
    *,
    upstream_fc: str | None = None,
    upstream_out_label: str = "outfc",
    upstream_vf_aux: list[dict] | None = None,
    canvas_fps: int = 30,
    hotwords_emit: str | None = None,
) -> tuple[str, str | None, list[Path], list[dict]]:
    """
    热词 drawtext 链。返回 (vf_linear, filter_complex_or_none, extra_png_inputs, vf_aux_media)。
    第四段为热词 media 叠层所需的额外输入（path + mode），可与 PNG 纸条输入一并传给 ffmpeg。

    若 ``upstream_fc`` 非空（通常为先于本函数执行的钩子图/视频叠层），则从 ``upstream_out_label`` 继续链接热词，
    输入序从 ``1+len(upstream_vf_aux)`` 起（与钩子附加轨一致）。

    ``hotwords_emit``：``media_only`` / ``text_only`` 用于钩子 ``narration_pip`` 分阶段合成（仅媒体或仅文案）。
    """
    uv_pre = list(upstream_vf_aux or [])
    use_u = _hotwords_use_upstream_fc(upstream_fc)
    raw = scene.get("hotwords")
    if not isinstance(raw, list):
        if use_u:
            return "", str(upstream_fc).strip().rstrip(";"), [], uv_pre
        return base_vf, None, [], uv_pre
    eff_hw = scene.get("_hotword_resolve_duration_sec")
    precompute_hotword_array_order_windows(
        scene, float(eff_hw if eff_hw is not None else duration)
    )
    first_layout = ""
    for _it in raw:
        if not isinstance(_it, dict):
            continue
        _mg = merge_hotword_item(scene, _it)
        if str(_mg.get("text", "")).strip() or (
            hotword_item_declares_media(_mg)
            and hotword_entry_participates_timeline(scene, _mg)
        ):
            first_layout = str(_mg.get("layout", "")).strip().lower()
            break
    _uk = {
        "upstream_fc": upstream_fc,
        "upstream_out_label": upstream_out_label,
        "upstream_vf_aux": uv_pre,
        "canvas_fps": canvas_fps,
        "hotwords_emit": hotwords_emit,
    }
    if first_layout == "bottom_stack_center":
        return append_hotwords_bottom_stack_center(
            base_vf, scene, duration, canvas_h, work, scene_idx, canvas_w, **_uk
        )
    if first_layout == "left_stack_center":
        return append_hotwords_left_stack_center(
            base_vf, scene, duration, canvas_h, work, scene_idx, canvas_w, **_uk
        )
    ff = find_font_file()
    font_piece = (
        [f"fontfile='{ffmpeg_escape_path(ff)}'"]
        if ff is not None and ff.is_file()
        else []
    )
    n_hw = 0
    use_spiral = False
    for _it in raw:
        if not isinstance(_it, dict):
            continue
        _mg = merge_hotword_item(scene, _it)
        if str(_mg.get("text", "")).strip() or (
            hotword_item_declares_media(_mg)
            and hotword_entry_participates_timeline(scene, _mg)
        ):
            n_hw += 1
        _lay = str(_mg.get("layout", "")).strip().lower()
        if _lay in ("spider_web", "ripple", "spiral"):
            use_spiral = True
    sep_scale = hotword_spider_sep_scale(scene)
    spiral: list[tuple[float, float]] = (
        hotword_spider_offsets_no_overlap(n_hw, scene_idx, canvas_h, sep_scale)
        if use_spiral and n_hw > 0
        else []
    )
    spiral_i = 0
    hotword_ord = 0
    stack_idx = 0
    ops: list[dict] = []

    for idx, raw_item in enumerate(raw):
        if not isinstance(raw_item, dict):
            continue
        item = merge_hotword_item(scene, raw_item)
        layout = str(item.get("layout", "")).strip().lower()
        text = str(item.get("text", "")).strip()
        if not text:
            if hotword_entry_participates_timeline(scene, item) and hotword_item_declares_media(
                item
            ):
                raise SystemExit(
                    f"场景 {scene_idx}: 热词仅 media 素材（无 text）时须使用 "
                    "layout=left_stack_center 或 bottom_stack_center（可在 hotwords_defaults 中统一设置）"
                )
            continue
        if hotword_is_text_only_emphasis(item):
            continue
        item = apply_hotword_style_random(item, raw_item, scene_idx, hotword_ord, canvas_h)
        item = finalize_hotword_paper_fields(item, scene_idx, hotword_ord)
        hotword_ord += 1
        sdx, sdy = 0.0, 0.0
        if layout in ("spider_web", "ripple", "spiral") and spiral_i < len(spiral):
            if not (
                str(item.get("x", "")).strip() and str(item.get("y", "")).strip()
            ):
                dx, dy = spiral[spiral_i]
                sdx, sdy = float(dx), float(dy)
                item = {
                    **item,
                    "x": f"w/2-text_w/2+{dx:.4f}",
                    "y": f"h/2-text_h/2+{dy:.4f}",
                }
            spiral_i += 1
        tpath = work / f"_hotword_{scene_idx:03d}_{idx:02d}.txt"
        tpath.write_text(text, encoding="utf-8")
        start, end = resolve_hotword_window(
            item, scene, duration, hotword_raw_index=idx
        )
        if hotword_persist_until_scene_end(item):
            end = float(duration)
        paper_hw = hotword_paper_slip_enabled(item)
        font_size = int(item.get("font_size", max(42, min(96, int(canvas_h * 0.05)))))
        font_color = str(item.get("font_color", "#F8E71C")).strip() or "#F8E71C"
        border_w = int(item.get("border_w", 1 if paper_hw else 3))
        if str(item.get("x", "")).strip():
            x_expr = str(item.get("x")).strip()
        else:
            x_expr = "(w-text_w)/2"
        if "y" in item:
            base_y_expr = str(item.get("y", "(h-text_h)*0.22")).strip() or "(h-text_h)*0.22"
        else:
            base_y = max(72, int(canvas_h * 0.14))
            line_gap = max(56, int(canvas_h * 0.095))
            base_y_expr = str(base_y + stack_idx * line_gap)
        stack_idx += 1
        y_expr = base_y_expr
        esc = ffmpeg_escape_path(tpath.resolve())
        pieces = [
            *font_piece,
            f"textfile='{esc}'",
            f"fontsize={font_size}",
            f"fontcolor={font_color}",
            f"borderw={border_w}",
            "bordercolor=black@0.75",
            f"x={x_expr}",
            f"y={y_expr}",
            "line_spacing=8",
        ]
        enter_preset = str(item.get("enter_preset", "none")).strip().lower() or "none"
        enter_duration = max(0.08, float(item.get("enter_duration_sec", 0.28)))
        alpha_expr = None
        if enter_preset in ("fade_up", "fade-in-up", "slide_up"):
            alpha_expr = (
                f"if(lt(t\\,{start:.3f})\\,0\\,"
                f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
            )
            y_expr = (
                f"({base_y_expr})+"
                f"if(lt(t\\,{start:.3f})\\,28\\,"
                f"if(lt(t\\,{start + enter_duration:.3f})\\,(1-(t-{start:.3f})/{enter_duration:.3f})*28\\,0))"
            )
            pieces[pieces.index(f"y={base_y_expr}")] = f"y={y_expr}"
        elif enter_preset in ("pop_in", "pop", "bounce_in"):
            alpha_expr = (
                f"if(lt(t\\,{start:.3f})\\,0\\,"
                f"if(lt(t\\,{start + enter_duration:.3f})\\,(t-{start:.3f})/{enter_duration:.3f}\\,1))"
            )
            y_expr = (
                f"({base_y_expr})-"
                f"if(lt(t\\,{start:.3f})\\,0\\,"
                f"if(lt(t\\,{start + enter_duration:.3f})\\,"
                f"(sin((t-{start:.3f})/{enter_duration:.3f}*PI))*16\\,0))"
            )
            pieces[pieces.index(f"y={base_y_expr}")] = f"y={y_expr}"
        elif enter_preset in ("paste", "sticker", "sticker_tap", "tap_down"):
            d = max(0.1, float(enter_duration))
            a_d = min(d, 0.18)
            alpha_expr = (
                f"if(lt(t\\,{start:.3f})\\,0\\,"
                f"if(lt(t\\,{start + a_d:.3f})\\,(t-{start:.3f})/{a_d:.3f}\\,1))"
            )
            y_expr = (
                f"({base_y_expr})-"
                f"if(lt(t\\,{start:.3f})\\,18\\,"
                f"if(lt(t\\,{start + d:.3f})\\,(1-(t-{start:.3f})/{d:.3f})*18\\,0))"
            )
            pieces[pieces.index(f"y={base_y_expr}")] = f"y={y_expr}"
        if alpha_expr is not None:
            pieces.append(f"alpha='{alpha_expr}'")
        if paper_hw:
            pieces.extend(
                [
                    "shadowcolor=black@0.45",
                    "shadowx=4",
                    "shadowy=5",
                ]
            )

        bbw_str = resolve_paper_boxborderw_str(item, canvas_h) if paper_hw else "0|0|0|0"
        pt, pr, pb, pl = parse_paper_pad_four(bbw_str)
        r_px = hotword_paper_corner_radius_px(item, canvas_h) if paper_hw else 0
        bcol = str(item.get("boxcolor", "#FFF1A6")).strip() or "#FFF1A6"
        fill_alpha = resolve_hotword_paper_fill_alpha(item)
        rounded_ok = False
        png_path: Path | None = None
        if (
            paper_hw
            and bool(item.get("box", True))
            and r_px > 0
            and ff is not None
            and ff.is_file()
        ):
            tw, th = measure_hotword_text_bbox(ff, font_size, text)
            pw = tw + pl + pr
            ph = th + pt + pb
            png_path = work / f"_hotword_paper_{scene_idx:03d}_{idx:02d}.png"
            rounded_ok = write_hotword_rounded_paper_png(
                png_path,
                pw,
                ph,
                bcol,
                min(r_px, min(pw, ph) // 2),
                fill_alpha,
            )

        if bool(item.get("box", True)):
            if paper_hw and not rounded_ok:
                pieces.extend(
                    [
                        "box=1",
                        f"boxcolor={bcol}@{fill_alpha:.4f}",
                        f"boxborderw={bbw_str}",
                    ]
                )
            elif not paper_hw:
                pieces.extend(["box=1", "boxcolor=black@0.32", "boxborderw=12"])
        enable = f"between(t\\,{start:.3f}\\,{end:.3f})"
        pieces.append(f"enable='{enable}'")

        y_final = base_y_expr
        for _p in pieces:
            if _p.startswith("y="):
                y_final = _p[2:]
                break

        if paper_hw and rounded_ok and png_path is not None:
            pc = [
                p
                for p in pieces
                if not (
                    p.startswith("box=1")
                    or p.startswith("boxcolor=")
                    or p.startswith("boxborderw=")
                )
            ]
            ops.append(
                {
                    "rounded": True,
                    "png": png_path,
                    "dx": sdx,
                    "dy": sdy,
                    "pad_t": pt,
                    "enable": enable,
                    "pieces": pc,
                    "y_expr": y_final,
                    "tw": int(tw),
                    "th": int(th),
                }
            )
        else:
            ops.append({"rounded": False, "pieces": pieces})

    if hotwords_emit is not None:
        ops = _filter_hotword_ops_for_emit(ops, hotwords_emit)

    if not ops:
        if use_u:
            return "", str(upstream_fc).strip().rstrip(";"), [], uv_pre
        return base_vf, None, [], uv_pre

    if not any(o.get("rounded") for o in ops):
        if not use_u:
            vf = base_vf
            for o in ops:
                vf = f"{vf},drawtext=" + ":".join(o["pieces"])
            return vf, None, [], uv_pre
        cur_u = str(upstream_out_label or "outfc").strip() or "outfc"
        fc_full = str(upstream_fc).strip().rstrip(";")
        for j, o in enumerate(ops):
            nxt = "outfc" if j == len(ops) - 1 else f"hws{j}"
            fc_full += f";[{cur_u}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}]"
            cur_u = nxt
        return "", fc_full, [], uv_pre

    fc_parts, cur, in_idx = _hotwords_fc_chain_start(
        base_vf, upstream_fc if use_u else None, upstream_out_label, uv_pre
    )
    png_inputs: list[Path] = []
    for j, o in enumerate(ops):
        is_last = j == len(ops) - 1
        nxt = "outfc" if is_last else f"hw{j+1}"
        if not o.get("rounded"):
            fc_parts.append(f"[{cur}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
            cur = nxt
            continue
        png_inputs.append(o["png"])
        if o.get("ox_expr") is not None:
            ox = o["ox_expr"]
        else:
            ox = f"(main_w-w)/2+{o['dx']:.4f}"
        if o.get("subtract_pad_t", True):
            oy = (
                f"({drawtext_expr_for_overlay(o['y_expr'], o['tw'], o['th'])})"
                f"-{int(o['pad_t'])}"
            )
        else:
            oy = drawtext_expr_for_overlay(o["oy_expr"], o["tw"], o["th"])
        en = o["enable"]
        ov_label = f"hw{j}ov"
        fc_parts.append(
            f"[{cur}][{in_idx}:v]overlay=x='{ox}':y='{oy}':format=auto:shortest=1:eval=1:enable='{en}'[{ov_label}];"
        )
        fc_parts.append(f"[{ov_label}]drawtext=" + ":".join(o["pieces"]) + f"[{nxt}];")
        cur = nxt
        in_idx += 1

    return "", "".join(fc_parts), png_inputs, uv_pre


def is_image_file(path: Path) -> bool:
    return path.suffix.lower() in _IMAGE_EXTS


def validate_media_file(path: Path, scene_idx: int) -> None:
    ext = path.suffix.lower()
    if ext == ".svg":
        raise SystemExit(
            f"场景 {scene_idx}: 不支持 SVG 素材 {path}，请先转成 PNG/JPG 后再执行"
        )
    if ext not in _SUPPORTED_IMAGE_EXTS and ext not in _SUPPORTED_VIDEO_EXTS:
        raise SystemExit(
            f"场景 {scene_idx}: 不支持的素材类型 {path.suffix}，请使用 PNG/JPG/JPEG/WEBP/GIF/BMP/MP4/MOV/M4V/AVI/MKV/WEBM"
        )


def scene_has_primary_media(scene: dict) -> bool:
    """是否已指定主轨图片/视频路径（与 resolve_scene_media_key 查找顺序一致）。"""
    assets = scene.get("assets")
    if not isinstance(assets, dict):
        assets = {}
    for candidate in (
        assets.get("video"),
        assets.get("image"),
        assets.get("path"),
        assets.get("primary"),
        assets.get("main"),
        assets.get("media"),
        scene.get("video"),
        scene.get("image"),
        scene.get("path"),
        scene.get("media"),
    ):
        if str(candidate or "").strip():
            return True
    return False


def merge_default_assets_into_scene(scene: dict, root_cfg: dict) -> None:
    """无主素材时并入根级 default_assets（分镜 assets 优先覆盖同名字段）。

    default_assets 可以不包含 image/video：此时主轨由根级 background（铺满色/底图）承担；
    仍会并入 mute_video、motion 等非路径字段。
    """
    if scene_has_primary_media(scene):
        return
    da = root_cfg.get("default_assets")
    if not isinstance(da, dict):
        da = {}
    ok = False
    for k in ("video", "image", "path", "primary", "main", "media"):
        if str(da.get(k) or "").strip():
            ok = True
            break
    cur = scene.get("assets")
    if not isinstance(cur, dict):
        cur = {}
    if ok:
        merged = dict(da)
        merged.update(cur)
        scene["assets"] = merged
        return
    merged = dict(da)
    merged.update(cur)
    scene["assets"] = merged


def try_resolve_scene_media_key(scene: dict) -> str | None:
    assets = scene.get("assets")
    if not isinstance(assets, dict):
        assets = {}
    for candidate in (
        assets.get("video"),
        assets.get("image"),
        assets.get("path"),
        assets.get("primary"),
        assets.get("main"),
        assets.get("media"),
        scene.get("video"),
        scene.get("image"),
        scene.get("path"),
        scene.get("media"),
    ):
        value = str(candidate or "").strip()
        if value:
            return value
    return None


def resolve_scene_media_key(scene: dict) -> str:
    pk = try_resolve_scene_media_key(scene)
    if pk:
        return pk
    assets = scene.get("assets")
    if not isinstance(assets, dict):
        assets = {}
    if any(str(scene.get(k, "")).strip() for k in ("overlay_text", "scene_title", "text")) and assets.get("text"):
        raise SystemExit("场景仅提供了文本类素材，当前仍需至少一个 image/video/media 主素材路径")
    raise SystemExit(
        "场景缺少主素材：请写 assets.video / assets.image（或 assets.primary），"
        "或兼容旧稿顶层 image / video / media，或配置根级 default_assets，"
        "或启用根级 background 由底色/底图铺满主轨"
    )


def build_scene_visual_vf(
    scene: dict,
    duration: float,
    canvas_h: int,
    work: Path,
    scene_idx: int,
    fade_seconds: float,
    canvas_w: int = 1280,
    canvas_fps: int = 30,
) -> dict[str, Any]:
    vf = build_transition_vf(
        "null", duration, fade_seconds, clip_fade_in=(scene_idx > 0)
    )
    vf = append_overlay_text_vf(
        vf, scene, duration, canvas_h, work, scene_idx, canvas_w=canvas_w
    )
    root_scene = Path(str(scene.get("_pipeline_root") or ".")).resolve()
    hook_bun: dict[str, Any] = {
        "vf": vf,
        "filter_complex": None,
        "vf_aux_inputs": [],
        "filter_complex_out_label": "outfc",
    }
    use_pip = scene_has_hook_narration_pip(scene)
    if not use_pip:
        append_scene_hooks_to_visual_bundle(
            hook_bun,
            scene,
            duration,
            canvas_w,
            canvas_h,
            work,
            scene_idx,
            root_scene,
            canvas_fps=canvas_fps,
            hook_phase="all",
        )
        vf_line, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
            str(hook_bun.get("vf") or ""),
            scene,
            duration,
            canvas_h,
            work,
            scene_idx,
            canvas_w=canvas_w,
            upstream_fc=hook_bun.get("filter_complex"),
            upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
            upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
            canvas_fps=canvas_fps,
            hotwords_emit=None,
        )
        out_label = "outfc"
        if fc_hot is not None:
            m = re.search(r"\[([A-Za-z0-9_]+)\]\s*$", str(fc_hot).strip())
            if m:
                out_label = str(m.group(1))
            else:
                out_label = str(hook_bun.get("filter_complex_out_label") or "outfc").strip() or "outfc"
        if vf_aux_extra:
            vf_aux_inputs = list(vf_aux_extra)
        else:
            vf_aux_inputs = [
                {"path": p, "mode": "loop1"} for p in (paper_pngs or [])
            ]
        return {
            "vf": vf_line if fc_hot is None else None,
            "filter_complex": fc_hot,
            "paper_pngs": paper_pngs or [],
            "vf_aux_inputs": vf_aux_inputs,
            "filter_complex_out_label": out_label,
        }

    append_scene_hooks_to_visual_bundle(
        hook_bun,
        scene,
        duration,
        canvas_w,
        canvas_h,
        work,
        scene_idx,
        root_scene,
        canvas_fps=canvas_fps,
        hook_phase="media",
    )
    vf_line, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
        str(hook_bun.get("vf") or ""),
        scene,
        duration,
        canvas_h,
        work,
        scene_idx,
        canvas_w=canvas_w,
        upstream_fc=hook_bun.get("filter_complex"),
        upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
        upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
        canvas_fps=canvas_fps,
        hotwords_emit="media_only",
    )
    _merge_hotwords_stage_into_hook_bun(hook_bun, vf_line, fc_hot, paper_pngs, vf_aux_extra)
    append_narration_pip_to_bundle(
        hook_bun,
        scene,
        duration,
        canvas_w,
        canvas_h,
        scene_idx,
        root_scene,
        canvas_fps,
    )
    append_scene_hooks_to_visual_bundle(
        hook_bun,
        scene,
        duration,
        canvas_w,
        canvas_h,
        work,
        scene_idx,
        root_scene,
        canvas_fps=canvas_fps,
        hook_phase="drawtext",
    )
    vf_line, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
        str(hook_bun.get("vf") or ""),
        scene,
        duration,
        canvas_h,
        work,
        scene_idx,
        canvas_w=canvas_w,
        upstream_fc=hook_bun.get("filter_complex"),
        upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
        upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
        canvas_fps=canvas_fps,
        hotwords_emit="text_only",
    )
    _merge_hotwords_stage_into_hook_bun(hook_bun, vf_line, fc_hot, paper_pngs, vf_aux_extra)

    fc_hot = hook_bun.get("filter_complex")
    vf_line = str(hook_bun.get("vf") or "")
    out_label = str(hook_bun.get("filter_complex_out_label") or "outfc").strip() or "outfc"
    if fc_hot is not None:
        m = re.search(r"\[([A-Za-z0-9_]+)\]\s*$", str(fc_hot).strip())
        if m:
            out_label = str(m.group(1))
    vf_aux_inputs = list(hook_bun.get("vf_aux_inputs") or [])
    return {
        "vf": vf_line if fc_hot is None else None,
        "filter_complex": fc_hot,
        "paper_pngs": paper_pngs or [],
        "vf_aux_inputs": vf_aux_inputs,
        "filter_complex_out_label": out_label,
    }


def resolve_scene_broll_items(scene: dict) -> list[dict]:
    assets = scene.get("assets")
    if not isinstance(assets, dict):
        return []
    default_mute_video = bool(assets.get("mute_video", True))
    raw_items = assets.get("broll")
    if raw_items is None:
        return []
    if not isinstance(raw_items, list):
        raise SystemExit("assets.broll 必须是数组")
    items: list[dict] = []
    for idx, raw in enumerate(raw_items):
        if isinstance(raw, str):
            path_key = raw.strip()
            if not path_key:
                continue
            items.append(
                {
                    "path_key": path_key,
                    "duration_sec": None,
                    "duration_ratio": 1.0,
                    "label": f"broll_{idx:02d}",
                    "start_sec": None,
                    "end_sec": None,
                    "source_start_sec": 0.0,
                    "transition": "cut",
                    "mute_video": default_mute_video,
                }
            )
            continue
        if not isinstance(raw, dict):
            raise SystemExit(f"assets.broll[{idx}] 必须是字符串或对象")
        path_key = ""
        for key in ("path", "file", "video", "image", "media", "src"):
            value = str(raw.get(key, "")).strip()
            if value:
                path_key = value
                break
        if not path_key:
            raise SystemExit(f"assets.broll[{idx}] 缺少 path/file/video/image/media/src")
        duration_sec = raw.get("duration_sec")
        start_sec = raw.get("start_sec")
        end_sec = raw.get("end_sec")
        ratio_raw = raw.get("duration_ratio", raw.get("weight", 1.0))
        ratio = max(0.01, float(ratio_raw))
        item_mute = bool(raw.get("mute_video", default_mute_video))
        items.append(
            {
                "path_key": path_key,
                "duration_sec": None if duration_sec is None else max(0.12, float(duration_sec)),
                "duration_ratio": ratio,
                "label": str(raw.get("label", f"broll_{idx:02d}")).strip() or f"broll_{idx:02d}",
                "start_sec": None if start_sec is None else max(0.0, float(start_sec)),
                "end_sec": None if end_sec is None else max(0.0, float(end_sec)),
                "source_start_sec": max(0.0, float(raw.get("source_start_sec", raw.get("clip_start_sec", 0.0)))),
                "transition": str(raw.get("transition", "cut")).strip().lower() or "cut",
                "mute_video": item_mute,
            }
        )
    return items


def _prepend_intro_hold_segment(plan: list[dict], intro_hold_sec: float) -> list[dict]:
    """标题先读+停顿时长内仅铺底，不展示主轨/broll。"""
    if intro_hold_sec <= 1e-6:
        return plan
    intro_item: dict = {
        "intro_hold": True,
        "duration_sec": float(intro_hold_sec),
        "timeline_start_sec": 0.0,
        "sequence_idx": 0,
        "label": "intro_hold",
    }
    for j, it in enumerate(plan):
        it["sequence_idx"] = int(j) + 1
    return [intro_item, *plan]


def build_scene_visual_plan(
    scene: dict,
    root: Path,
    total_duration: float,
    scene_idx: int,
    background_cfg: dict | None = None,
) -> list[dict]:
    budget = float(total_duration)
    intro_hold_sec = 0.0
    ov_hold = resolve_scene_overlay_text_dict(scene)
    if scene_title_speak_before_intro_sec(scene) > 1e-6:
        if not (isinstance(ov_hold, dict) and ov_hold.get("hold_assets_until_body") is False):
            intro_hold_sec = float(scene_title_speak_before_intro_sec(scene))
            budget = float(total_duration) - intro_hold_sec
            if budget < 0.12:
                raise SystemExit(
                    f"场景 {scene_idx}: 标题/停顿占 {intro_hold_sec:.2f}s，"
                    f"剩余时长不足以展示主轨与 broll（需 >0.12s）"
                )

    assets = scene.get("assets")
    if not isinstance(assets, dict):
        assets = {}
    primary_mute_video = bool(assets.get("mute_video", True))
    pk = try_resolve_scene_media_key(scene)
    if not pk:
        if any(str(scene.get(k, "")).strip() for k in ("overlay_text", "scene_title", "text")) and assets.get(
            "text"
        ):
            raise SystemExit("场景仅提供了文本类素材，当前仍需至少一个 image/video/media 主素材路径")
        if background_cfg is None or not background_cfg.get("enabled"):
            raise SystemExit(
                f"场景 {scene_idx}: 无主轨素材且未启用根级 background：请补 assets.image/video，"
                "或设置 background.enabled=true 并用 color / media（或兼容字段 image）铺满"
            )
        primary = {
            "path_key": "",
            "background_only": True,
            "duration_sec": None,
            "duration_ratio": 1.0,
            "label": "primary",
            "start_sec": 0.0,
            "end_sec": float(budget),
            "source_start_sec": 0.0,
            "transition": "cut",
            "mute_video": True,
        }
    else:
        primary = {
            "path_key": pk,
            "duration_sec": None,
            "duration_ratio": 1.0,
            "label": "primary",
            "start_sec": 0.0,
            "end_sec": float(budget),
            "source_start_sec": 0.0,
            "transition": "cut",
            "mute_video": primary_mute_video,
        }
    broll_items = resolve_scene_broll_items(scene)
    items = [primary, *broll_items]
    resolved_items: list[dict] = []
    for idx, item in enumerate(items):
        if item.get("background_only"):
            resolved_items.append(
                {
                    **item,
                    "path": None,
                    "is_image": True,
                    "sequence_idx": idx,
                }
            )
            continue
        vpath = (root / item["path_key"]).resolve()
        if not vpath.is_file():
            raise SystemExit(f"场景 {scene_idx}: 找不到素材 {vpath}")
        validate_media_file(vpath, scene_idx)
        resolved_items.append(
            {
                **item,
                "path": vpath,
                "is_image": is_image_file(vpath),
                "sequence_idx": idx,
            }
        )

    timed_brolls = [item for item in resolved_items[1:] if item.get("start_sec") is not None]
    if timed_brolls:
        plan: list[dict] = []
        cursor = 0.0
        seq = 0
        for item in sorted(timed_brolls, key=lambda entry: float(entry["start_sec"])):
            start_sec = min(float(budget), max(0.0, float(item["start_sec"])))
            end_sec = item.get("end_sec")
            if end_sec is not None:
                end_value = min(float(budget), max(start_sec + 0.12, float(end_sec)))
            elif item.get("duration_sec") is not None:
                end_value = min(float(budget), start_sec + float(item["duration_sec"]))
            else:
                raise SystemExit(
                    f"场景 {scene_idx}: assets.broll 使用 start_sec 时，还需提供 duration_sec 或 end_sec"
                )
            if start_sec < cursor - 1e-4:
                raise SystemExit(f"场景 {scene_idx}: assets.broll 时间轴发生重叠，请检查 start_sec/end_sec")
            if start_sec > cursor + 1e-4:
                plan.append(
                    {
                        **resolved_items[0],
                        "duration_sec": start_sec - cursor,
                        "source_start_sec": cursor,
                        "sequence_idx": seq,
                        "timeline_start_sec": cursor,
                    }
                )
                seq += 1
            plan.append(
                {
                    **item,
                    "duration_sec": end_value - start_sec,
                    "sequence_idx": seq,
                    "timeline_start_sec": start_sec,
                }
            )
            seq += 1
            cursor = end_value
        if cursor < float(budget) - 1e-4:
            plan.append(
                {
                    **resolved_items[0],
                    "duration_sec": float(budget) - cursor,
                    "source_start_sec": cursor,
                    "sequence_idx": seq,
                    "timeline_start_sec": cursor,
                }
            )
        if not plan:
            raise SystemExit(f"场景 {scene_idx}: 视觉时间轴为空")
        return _prepend_intro_hold_segment(plan, intro_hold_sec)

    plan = resolved_items
    if len(plan) == 1:
        plan[0]["duration_sec"] = float(budget)
        plan[0]["timeline_start_sec"] = 0.0
        return _prepend_intro_hold_segment(plan, intro_hold_sec)

    fixed_total = float(
        sum(item["duration_sec"] for item in plan if item["duration_sec"] is not None)
    )
    auto_items = [item for item in plan if item["duration_sec"] is None]
    if auto_items:
        remaining = float(budget) - fixed_total
        if remaining <= 0.12:
            raise SystemExit(
                f"场景 {scene_idx}: assets.broll 指定的 duration_sec 总和过大，无法给其它素材分配时长"
            )
        ratio_total = float(sum(item["duration_ratio"] for item in auto_items))
        for item in auto_items:
            item["duration_sec"] = remaining * float(item["duration_ratio"]) / ratio_total
    else:
        if fixed_total <= 0.0:
            raise SystemExit(f"场景 {scene_idx}: 视觉素材时长配置无效")
        scale = float(budget) / fixed_total
        for item in plan:
            item["duration_sec"] = float(item["duration_sec"]) * scale

    assigned_total = float(sum(float(item["duration_sec"]) for item in plan))
    plan[-1]["duration_sec"] = max(
        0.12, float(plan[-1]["duration_sec"]) + float(budget) - assigned_total
    )
    cursor = 0.0
    for item in plan:
        item["timeline_start_sec"] = cursor
        cursor += float(item["duration_sec"])
    return _prepend_intro_hold_segment(plan, intro_hold_sec)


def _resolve_background_media_flags(background_cfg: dict) -> tuple[Path | None, bool]:
    """返回 (路径, 是否视频底)。无路径时第二项为 False。"""
    bg_path = background_cfg.get("media_path") or background_cfg.get("image_path")
    if bg_path is None:
        return None, False
    p = Path(bg_path)
    raw = background_cfg.get("background_is_video")
    if raw is None:
        ext = p.suffix.lower()
        is_video = ext in _SUPPORTED_VIDEO_EXTS
    else:
        is_video = bool(raw)
    return p, is_video


def _normalize_background_fit_mode(raw: str | None) -> str:
    """根级 background.fit_mode：cover / contain / stretch。"""
    m = str(raw or "cover").strip().lower() or "cover"
    if m in ("contain", "letterbox", "fit", "inside"):
        return "contain"
    if m in ("stretch", "fill", "force_fill", "full"):
        return "stretch"
    return "cover"


def _parse_background_crop_offset(raw: object, field: str) -> float:
    if raw is None or raw is False:
        return 0.0
    if isinstance(raw, str) and not raw.strip():
        return 0.0
    try:
        v = float(raw)
    except (TypeError, ValueError) as e:
        raise SystemExit(f"background.{field} 无效: {raw!r}") from e
    if not math.isfinite(v):
        raise SystemExit(f"background.{field} 须为有限数字，当前: {raw!r}")
    return v


def _background_canvas_fit_filters(
    width: int,
    height: int,
    fps: int,
    *,
    fit_mode: str = "cover",
    crop_offset_x: float = 0.0,
    crop_offset_y: float = 0.0,
) -> list[str]:
    """将源画面适配到画布 WxH（cover / contain / stretch），再接 setsar + fps。"""
    w, h = int(width), int(height)
    fps_i = int(fps)
    mode = _normalize_background_fit_mode(fit_mode)
    ox = int(round(float(crop_offset_x)))
    oy = int(round(float(crop_offset_y)))
    tail = ["setsar=1", f"fps={fps_i}:round=near"]

    if mode == "stretch":
        return [f"scale={w}:{h}:flags=bilinear", *tail]
    if mode == "contain":
        return [
            f"scale={w}:{h}:force_original_aspect_ratio=decrease",
            f"pad={w}:{h}:max(0\\,min(ow-iw\\,(ow-iw)/2+{ox})):max(0\\,min(oh-ih\\,(oh-ih)/2+{oy})):color=black",
            *tail,
        ]
    return [
        f"scale={w}:{h}:force_original_aspect_ratio=increase",
        f"crop={w}:{h}:max(0\\,min(iw-{w}\\,(iw-{w})/2+{ox})):max(0\\,min(ih-{h}\\,(ih-{h})/2+{oy}))",
        *tail,
    ]


def try_resolve_narration_pip_background_media_key(
    background_cfg: dict | None, root: Path
) -> str | None:
    """根级 ``background.media`` 为视频时返回相对项目根的路径键，供 narration_pip 默认小窗源。"""
    if not isinstance(background_cfg, dict) or not background_cfg.get("enabled"):
        return None
    bg_path, is_video = _resolve_background_media_flags(background_cfg)
    if bg_path is None or not is_video or not bg_path.is_file():
        return None
    root = Path(root).resolve()
    try:
        rel = bg_path.resolve().relative_to(root)
    except ValueError:
        return str(bg_path.resolve())
    return str(rel).replace("\\", "/")


def _append_background_visual_input(
    cmd: list[str],
    fc_parts: list[str],
    *,
    media_path: Path,
    background_is_video: bool,
    width: int,
    height: int,
    fps: int,
    scene_duration: float,
    filter_out_label: str,
    media_playback_speed: float = DEFAULT_MEDIA_PLAYBACK_SPEED,
    source_start_sec: float = 0.0,
    fit_mode: str = "cover",
    crop_offset_x: float = 0.0,
    crop_offset_y: float = 0.0,
) -> None:
    """在 cmd 上追加底图/底视频输入，并在 fc_parts 追加铺满画布的 scale/crop（或 pad）+ fps。

    仅视频底支持 media_playback_speed（setpts）；静图循环铺满时忽略倍速。

    视频底：先 ``fps=源帧率:round=near`` 将解码流收成 CFR，再 ``setpts`` 变速，最后按
    ``fit_mode``（cover / contain / stretch）与相对居中的 ``crop_offset_*`` 适配画布后
    ``fps=画布:round=near``。避免「先变速再硬拉 fps」导致重复/丢帧不均匀而产生顿挫感（尤其慢放、VFR 素材）。
    """
    if not background_is_video:
        cmd.extend(["-loop", "1", "-i", str(media_path)])
    else:
        vlen = ffprobe_duration(media_path)
        # ``source_start_sec`` 为**全片累计**位置（见 apply_background_source_offset_to_plan），
        # 可能远超底视频自身时长。先按底视频长度取模回绕，避免 ``-ss`` 越过文件末尾导致
        # 解码 0 帧、产出空容器（nb_streams=0）。回绕后再判定是否需要循环铺满本段时长。
        eff_start = max(0.0, float(source_start_sec))
        # longcat_stitched 为全片轴：禁止 fmod 回绕到片头，否则中后段口型错位
        if vlen > 1e-6 and "longcat_batch" not in media_path.as_posix():
            eff_start = math.fmod(eff_start, vlen)
        elif vlen > 1e-6:
            eff_start = min(eff_start, max(0.0, vlen - 0.05))
        if vlen + 0.05 < eff_start + scene_duration:
            cmd.extend(["-stream_loop", "-1"])
        if eff_start > 1e-6:
            cmd.extend(["-ss", f"{eff_start:.4f}"])
        cmd.extend(["-i", str(media_path)])
    parts: list[str] = []
    if background_is_video:
        src_fr = ffprobe_video_r_frame_rate(media_path)
        if src_fr is not None and src_fr > 1e-3:
            # 不超过画布帧率，避免先无意义上采样；与画布对齐前的 CFR 基准
            norm_fps = min(float(fps), max(1.0, float(src_fr)))
            parts.append(f"fps={norm_fps:g}:round=near")
        spd = float(media_playback_speed)
        if not math.isfinite(spd) or spd <= 0:
            spd = DEFAULT_MEDIA_PLAYBACK_SPEED
        spd = max(0.05, min(20.0, spd))
        if abs(spd - DEFAULT_MEDIA_PLAYBACK_SPEED) > 1e-9:
            parts.append(f"setpts=PTS/{spd}")
    parts.extend(
        _background_canvas_fit_filters(
            width,
            height,
            fps,
            fit_mode=fit_mode,
            crop_offset_x=crop_offset_x,
            crop_offset_y=crop_offset_y,
        )
    )
    fc_parts.append(f"[0:v]{','.join(parts)}[{filter_out_label}]")


def apply_background_source_offset_to_plan(
    plan: list[dict], scene: dict[str, Any]
) -> list[dict]:
    """让 background-only / intro-hold 分段按 LongCat 口型轴（或回退成片累计）取 background.media。"""
    align = scene.get("_longcat_align")
    base = max(0.0, float(scene.get("_scene_global_start_sec", 0.0) or 0.0))
    out: list[dict] = []
    for item in plan:
        copied = dict(item)
        if copied.get("background_only") or copied.get("intro_hold"):
            rel = float(copied.get("timeline_start_sec", 0.0) or 0.0)
            if isinstance(align, dict):
                copied["source_start_sec"] = map_scene_local_to_stitch_media_sec(
                    align, rel
                )
            else:
                copied["source_start_sec"] = max(0.0, base + rel)
        out.append(copied)
    return out


def render_media_to_duration(
    src: Path,
    duration: float,
    out: Path,
    width: int,
    height: int,
    fps: int,
    fade_seconds: float,
    scene_idx: int,
    scale_factor: float,
    is_image: bool,
    scene: dict | None = None,
    work: Path | None = None,
    background_cfg: dict | None = None,
    fit_mode: str = "cover",
    foreground_scale: float = 1.0,
    source_start_sec: float = 0.0,
    motion_mode: str = "pan",
) -> None:
    fg_vf = build_foreground_visual_filter(
        width,
        height,
        fps,
        duration,
        scene_idx,
        scale_factor,
        fit_mode=fit_mode,
        foreground_scale=foreground_scale,
        motion_mode=motion_mode,
    )
    if background_cfg is None:
        vf = build_transition_vf(
            fg_vf, duration, fade_seconds, clip_fade_in=(scene_idx > 0)
        )
        fc_hot: str | None = None
        paper_pngs: list[Path] = []
        vf_aux_extra: list[dict] = []
        vf_aux_inputs: list[dict] = []
        if scene is not None and work is not None:
            scene["_pip_fallback_source_start_sec"] = float(source_start_sec)
            vf = append_overlay_text_vf(vf, scene, duration, height, work, scene_idx)
            hook_bun: dict[str, Any] = {
                "vf": vf,
                "filter_complex": None,
                "vf_aux_inputs": [],
                "filter_complex_out_label": "outfc",
            }
            _root_m = _hotword_project_root(scene)
            use_pip_m = scene_has_hook_narration_pip(scene)
            if not use_pip_m:
                append_scene_hooks_to_visual_bundle(
                    hook_bun,
                    scene,
                    duration,
                    width,
                    height,
                    work,
                    scene_idx,
                    _root_m,
                    canvas_fps=fps,
                    hook_phase="all",
                )
                vf, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
                    str(hook_bun.get("vf") or ""),
                    scene,
                    duration,
                    height,
                    work,
                    scene_idx,
                    canvas_w=width,
                    upstream_fc=hook_bun.get("filter_complex"),
                    upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
                    upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
                    canvas_fps=fps,
                    hotwords_emit=None,
                )
            else:
                append_scene_hooks_to_visual_bundle(
                    hook_bun,
                    scene,
                    duration,
                    width,
                    height,
                    work,
                    scene_idx,
                    _root_m,
                    canvas_fps=fps,
                    hook_phase="media",
                )
                vf, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
                    str(hook_bun.get("vf") or ""),
                    scene,
                    duration,
                    height,
                    work,
                    scene_idx,
                    canvas_w=width,
                    upstream_fc=hook_bun.get("filter_complex"),
                    upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
                    upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
                    canvas_fps=fps,
                    hotwords_emit="media_only",
                )
                _merge_hotwords_stage_into_hook_bun(
                    hook_bun, vf, fc_hot, paper_pngs, vf_aux_extra
                )
                append_narration_pip_to_bundle(
                    hook_bun,
                    scene,
                    duration,
                    width,
                    height,
                    scene_idx,
                    _root_m,
                    fps,
                    background_cfg=background_cfg,
                )
                append_scene_hooks_to_visual_bundle(
                    hook_bun,
                    scene,
                    duration,
                    width,
                    height,
                    work,
                    scene_idx,
                    _root_m,
                    canvas_fps=fps,
                    hook_phase="drawtext",
                )
                vf, fc_hot, paper_pngs, vf_aux_extra = append_hotwords_vf(
                    str(hook_bun.get("vf") or ""),
                    scene,
                    duration,
                    height,
                    work,
                    scene_idx,
                    canvas_w=width,
                    upstream_fc=hook_bun.get("filter_complex"),
                    upstream_out_label=str(hook_bun.get("filter_complex_out_label") or "outfc"),
                    upstream_vf_aux=list(hook_bun.get("vf_aux_inputs") or []),
                    canvas_fps=fps,
                    hotwords_emit="text_only",
                )
                _merge_hotwords_stage_into_hook_bun(
                    hook_bun, vf, fc_hot, paper_pngs, vf_aux_extra
                )
                fc_hot = hook_bun.get("filter_complex")
                vf = str(hook_bun.get("vf") or "")
            if use_pip_m:
                vf_aux_inputs = list(hook_bun.get("vf_aux_inputs") or [])
            elif vf_aux_extra:
                vf_aux_inputs = list(vf_aux_extra)
            else:
                vf_aux_inputs = [
                    {"path": p, "mode": "loop1"} for p in paper_pngs
                ]
        fc_map_lbl = "outfc"
        cmd = [ffmpeg_bin(), "-y"]
        if is_image:
            cmd.extend(["-loop", "1", "-i", str(src)])
        else:
            vlen = ffprobe_duration(src)
            if vlen + 0.05 < duration or source_start_sec > 1e-6:
                cmd.extend(["-stream_loop", "-1"])
            if source_start_sec > 1e-6:
                cmd.extend(["-ss", f"{source_start_sec:.3f}"])
            cmd.extend(["-i", str(src)])
        if fc_hot is not None:
            extend_ffmpeg_cmd_vf_aux_inputs(cmd, vf_aux_inputs)
            cmd.extend(
                [
                    "-t",
                    str(duration),
                    "-filter_complex",
                    str(fc_hot),
                    "-map",
                    f"[{fc_map_lbl}]",
                    "-an",
                    "-c:v",
                    "h264_videotoolbox",
                    "-b:v",
                    "10M",
                    "-maxrate",
                    "14M",
                    "-pix_fmt",
                    "yuv420p",
                    str(out),
                ]
            )
        else:
            cmd.extend(
                [
                    "-t",
                    str(duration),
                    "-vf",
                    vf,
                    "-an",
                    "-c:v",
                    "h264_videotoolbox",
                    "-b:v",
                    "10M",
                    "-maxrate",
                    "14M",
                    "-pix_fmt",
                    "yuv420p",
                    str(out),
                ]
            )
        run(cmd)
        return

    bg_path, bg_is_video = _resolve_background_media_flags(background_cfg)
    fc_parts: list[str] = []
    cmd = [ffmpeg_bin(), "-y"]
    if bg_path is not None:
        bg_speed = float(background_cfg.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
        bg_fit = str(background_cfg.get("fit_mode", "cover") or "cover")
        bg_ox = _parse_background_crop_offset(
            background_cfg.get("crop_offset_x"), "crop_offset_x"
        )
        bg_oy = _parse_background_crop_offset(
            background_cfg.get("crop_offset_y"), "crop_offset_y"
        )
        _append_background_visual_input(
            cmd,
            fc_parts,
            media_path=bg_path,
            background_is_video=bg_is_video,
            width=width,
            height=height,
            fps=fps,
            scene_duration=duration,
            filter_out_label="bg",
            media_playback_speed=bg_speed,
            fit_mode=bg_fit,
            crop_offset_x=bg_ox,
            crop_offset_y=bg_oy,
        )
    else:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c={background_cfg['color']}:s={width}x{height}:r={fps}:d={duration:.4f}",
            ]
        )
        fc_parts.append("[0:v]setsar=1,fps={fps}[bg]".format(fps=fps))

    fg_input_idx = 1
    if is_image:
        cmd.extend(["-loop", "1", "-i", str(src)])
    else:
        vlen = ffprobe_duration(src)
        if vlen + 0.05 < duration or source_start_sec > 1e-6:
            cmd.extend(["-stream_loop", "-1"])
        if source_start_sec > 1e-6:
            cmd.extend(["-ss", f"{source_start_sec:.3f}"])
        cmd.extend(["-i", str(src)])
    fc_parts.append(f"[{fg_input_idx}:v]{fg_vf}[fg]")
    comp_vf = build_transition_vf(
        "overlay=(W-w)/2:(H-h)/2:shortest=1",
        duration,
        fade_seconds,
        clip_fade_in=(scene_idx > 0),
    )
    fc_parts.append(f"[bg][fg]{comp_vf}[outv]")
    cmd.extend(
        [
            "-t",
            str(duration),
            "-filter_complex",
            ";".join(fc_parts),
            "-map",
            "[outv]",
            "-an",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "10M",
            "-maxrate",
            "14M",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ]
    )
    run(cmd)


def trim_video_to_duration(
    src: Path,
    duration: float,
    out: Path,
    width: int,
    height: int,
    fps: int,
    fade_seconds: float,
    scene_idx: int,
    scene: dict | None = None,
    work: Path | None = None,
    background_cfg: dict | None = None,
    fit_mode: str = "cover",
    foreground_scale: float = 1.0,
    source_start_sec: float = 0.0,
    motion_mode: str = "pan",
) -> None:
    render_media_to_duration(
        src,
        duration,
        out,
        width,
        height,
        fps,
        fade_seconds,
        scene_idx,
        1.12,
        False,
        scene,
        work,
        background_cfg,
        fit_mode,
        foreground_scale,
        source_start_sec,
        motion_mode,
    )


def render_image_to_duration(
    src: Path,
    duration: float,
    out: Path,
    width: int,
    height: int,
    fps: int,
    fade_seconds: float,
    scene_idx: int,
    scene: dict | None = None,
    work: Path | None = None,
    background_cfg: dict | None = None,
    fit_mode: str = "cover",
    foreground_scale: float = 1.0,
    motion_mode: str = "pan",
) -> None:
    render_media_to_duration(
        src,
        duration,
        out,
        width,
        height,
        fps,
        fade_seconds,
        scene_idx,
        # 与 background.media 一致：按画布 WxH 做 increase + 居中裁切，避免主轨额外「放大」与底图错位
        1.0,
        True,
        scene,
        work,
        background_cfg,
        fit_mode,
        foreground_scale,
        0.0,
        motion_mode,
    )


def extend_ffmpeg_cmd_vf_aux_inputs(cmd: list[str], vf_aux: list[dict]) -> None:
    """热词 filter_complex 额外输入：圆角 PNG（loop1）或热词 media 素材（loop1 / stream_loop）。"""
    for ex in vf_aux or []:
        p = ex.get("path")
        if p is None:
            continue
        mode = str(ex.get("mode", "loop1")).strip().lower()
        ps = str(p)
        # 作用于**下一路** ``-i``：拼接长素材中途改分辨率时，VideoToolbox 硬解会触发
        # ``Reconfiguring filter graph``，与输出端 ``h264_videotoolbox`` 组合易在尾帧卡住。
        if bool(ex.get("hwaccel_none")):
            cmd.extend(["-hwaccel", "none"])
        if mode == "stream_loop":
            cmd.extend(["-stream_loop", "-1", "-i", ps])
        else:
            cmd.extend(["-loop", "1", "-i", ps])


def apply_scene_visual_pass(
    src: Path,
    duration: float,
    out: Path,
    width: int,
    height: int,
    fade_seconds: float,
    scene_idx: int,
    scene: dict,
    work: Path,
    canvas_fps: int = 30,
) -> None:
    bundle = build_scene_visual_vf(
        scene,
        duration,
        height,
        work,
        scene_idx,
        fade_seconds,
        canvas_w=width,
        canvas_fps=canvas_fps,
    )
    fc = bundle.get("filter_complex")
    out_lbl = str(bundle.get("filter_complex_out_label") or "outfc").strip() or "outfc"
    if fc:
        cmd = [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
        ]
        extend_ffmpeg_cmd_vf_aux_inputs(cmd, bundle.get("vf_aux_inputs") or [])
        # 输出时长须作为**输出文件**前的选项，避免与 `-stream_loop` 辅轨组合时部分版本无法收敛结束
        cmd.extend(
            [
                "-filter_complex",
                str(fc),
                "-map",
                f"[{out_lbl}]",
                "-an",
                "-c:v",
                "h264_videotoolbox",
                "-b:v",
                "10M",
                "-maxrate",
                "14M",
                "-pix_fmt",
                "yuv420p",
                "-t",
                str(duration),
                str(out),
            ]
        )
        run(cmd)
        return
    vf_main = str(bundle.get("vf") or "").strip()
    if not vf_main:
        # 无任何画面滤镜时，显式给一个 no-op，避免传入空 `-vf` 导致 ffmpeg 失败。
        vf_main = "null"
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
            "-vf",
            vf_main,
            "-an",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "10M",
            "-maxrate",
            "14M",
            "-pix_fmt",
            "yuv420p",
            "-t",
            str(duration),
            str(out),
        ]
    )


def render_intro_hold_background(
    out: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    background_cfg: dict | None,
    source_start_sec: float = 0.0,
) -> None:
    """仅铺底（与主轨 composite 相同的底色/背景图），无前景素材。"""
    if duration <= 1e-6:
        raise SystemExit("intro_hold 时长无效")
    color = "#081018"
    bg_path: Path | None = None
    bg_is_video = False
    if background_cfg is not None:
        color = str(background_cfg.get("color", color)).strip() or color
        bg_path, bg_is_video = _resolve_background_media_flags(background_cfg)
    cmd = [ffmpeg_bin(), "-y"]
    fc_parts: list[str] = []
    if bg_path is not None and bg_path.is_file():
        bg_speed = float(background_cfg.get("media_playback_speed", DEFAULT_MEDIA_PLAYBACK_SPEED))
        bg_fit = str(background_cfg.get("fit_mode", "cover") or "cover")
        bg_ox = _parse_background_crop_offset(
            background_cfg.get("crop_offset_x"), "crop_offset_x"
        )
        bg_oy = _parse_background_crop_offset(
            background_cfg.get("crop_offset_y"), "crop_offset_y"
        )
        _append_background_visual_input(
            cmd,
            fc_parts,
            media_path=bg_path,
            background_is_video=bg_is_video,
            width=width,
            height=height,
            fps=fps,
            scene_duration=duration,
            filter_out_label="outv",
            media_playback_speed=bg_speed,
            source_start_sec=source_start_sec,
            fit_mode=bg_fit,
            crop_offset_x=bg_ox,
            crop_offset_y=bg_oy,
        )
    else:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s={width}x{height}:r={fps}",
            ]
        )
        fc_parts.append("[0:v]setsar=1,fps={fps}[outv]".format(fps=fps))
    cmd.extend(
        [
            "-filter_complex",
            ";".join(fc_parts),
            "-map",
            "[outv]",
            "-t",
            f"{duration:.4f}",
            "-an",
            "-c:v",
            "h264_videotoolbox",
            "-b:v",
            "10M",
            "-maxrate",
            "14M",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ]
    )
    run(cmd)


def render_scene_visual_plan(
    plan: list[dict],
    duration: float,
    out: Path,
    width: int,
    height: int,
    fps: int,
    fade_seconds: float,
    scene_idx: int,
    scene: dict,
    work: Path,
    background_cfg: dict | None = None,
) -> None:
    if not plan:
        raise SystemExit(f"场景 {scene_idx}: 无可渲染的视觉素材")
    scene["_visual_plan_for_pip"] = plan
    fit_mode = str(
        scene.get(
            "fit_mode",
            background_cfg.get("foreground_fit", "cover") if background_cfg else "cover",
        )
    ).strip().lower() or "cover"
    foreground_scale = float(
        scene.get(
            "foreground_scale",
            background_cfg.get("foreground_scale", 1.0) if background_cfg else 1.0,
        )
    )
    motion_mode = resolve_assets_motion_mode(scene)

    seq_parts: list[Path] = []
    for item in plan:
        part_out = work / f"scene_{scene_idx:03d}_seq_{int(item['sequence_idx']):02d}.mp4"
        seq_parts.append(part_out)
        if item.get("intro_hold"):
            render_intro_hold_background(
                part_out,
                float(item["duration_sec"]),
                width,
                height,
                fps,
                background_cfg,
                float(item.get("source_start_sec", 0.0)),
            )
            continue
        if item.get("background_only"):
            render_intro_hold_background(
                part_out,
                float(item["duration_sec"]),
                width,
                height,
                fps,
                background_cfg,
                float(item.get("source_start_sec", 0.0)),
            )
            continue
        if bool(item["is_image"]):
            render_image_to_duration(
                item["path"],
                float(item["duration_sec"]),
                part_out,
                width,
                height,
                fps,
                0.0,
                scene_idx + int(item["sequence_idx"]),
                None,
                None,
                background_cfg,
                fit_mode,
                foreground_scale,
                motion_mode,
            )
        else:
            trim_video_to_duration(
                item["path"],
                float(item["duration_sec"]),
                part_out,
                width,
                height,
                fps,
                0.0,
                scene_idx + int(item["sequence_idx"]),
                None,
                None,
                background_cfg,
                fit_mode,
                foreground_scale,
                float(item.get("source_start_sec", item.get("timeline_start_sec", 0.0))),
                motion_mode,
            )
    merged_seq = work / f"scene_{scene_idx:03d}_seq_merged.mp4"
    if len(seq_parts) == 1:
        shutil.copy2(seq_parts[0], merged_seq)
    else:
        concat_scene_visual_plan_segments(
            seq_parts,
            plan,
            merged_seq,
            work,
            scene_idx,
            fade_seconds,
        )
    print(
        f"[pipeline_07] 场景 {scene_idx + 1}: 成片编码（钩子/热词/口播小窗）→ {out.name}，"
        f"时长约 {float(duration):.1f}s",
        flush=True,
    )
    apply_scene_visual_pass(
        merged_seq,
        duration,
        out,
        width,
        height,
        fade_seconds,
        scene_idx,
        scene,
        work,
        canvas_fps=fps,
    )
    print(
        f"[pipeline_07] 场景 {scene_idx + 1}: 已完成 {out.name}",
        flush=True,
    )


def concat_videos(parts: list[Path], out: Path) -> None:
    lst = out.parent / f"_{out.stem}_concat_v.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in parts]
    lst.write_text("\n".join(lines), encoding="utf-8")
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(lst),
            "-c",
            "copy",
            str(out),
        ]
    )


def concat_audios(parts: list[Path], out: Path) -> None:
    if not parts:
        raise SystemExit("无音频片段")
    if len(parts) == 1:
        shutil.copy2(parts[0], out)
        return
    ins: list[str] = []
    for i, p in enumerate(parts):
        ins.extend(["-i", str(p)])
    n = len(parts)
    lab = "".join(f"[{i}:a]" for i in range(n))
    filt = f"{lab}concat=n={n}:v=0:a=1[outa]"
    cmd = [ffmpeg_bin(), "-y", *ins, "-filter_complex", filt, "-map", "[outa]", "-c:a", "aac", "-b:a", "192k", str(out)]
    run(cmd)


def concat_m4a_parts_unified_rate(parts: list[Path], out: Path, target_sr: int = 48000) -> None:
    """多段 m4a 串联：各段先 aresample + 统一到立体声再 concat。

    静音段（scene_tts.sample_rate，常为 24k）与 TTS 段（常为 44.1k/48k）混用时，
    裸用 concat 滤镜会因采样率/声道不一致失败或产生无声；mixin 口播与「标题+静音+正文」均依赖此路径。
    """
    if not parts:
        raise SystemExit("无音频片段")
    if len(parts) == 1:
        shutil.copy2(parts[0], out)
        return
    ins: list[str] = []
    for p in parts:
        ins.extend(["-i", str(p)])
    n = len(parts)
    af = f"aresample={target_sr},aformat=channel_layouts=stereo"
    chains = [f"[{i}:a]{af}[a{i}]" for i in range(n)]
    lab = "".join(f"[a{i}]" for i in range(n))
    chains.append(f"{lab}concat=n={n}:v=0:a=1[outa]")
    fc = ";".join(chains)
    cmd = [
        ffmpeg_bin(),
        "-y",
        *ins,
        "-filter_complex",
        fc,
        "-map",
        "[outa]",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        str(out),
    ]
    run(cmd)


def infer_premerged_title_audio(merged_scene_audio: Path) -> Path:
    """pipeline_06 合并轨旁常见标题分轨：``…_local.m4a`` → ``…_local_title.m4a``，``…_s000.mp3`` → ``…_s000_title.mp3``。"""
    p = merged_scene_audio.resolve()
    return p.with_name(f"{p.stem}_title{p.suffix}")


def extract_audio_first_seconds(src: Path, duration_sec: float, out_m4a: Path) -> None:
    """截取音轨前若干秒（从 pipeline_06 合并轨拆出「标题+标题后静音」前缀）。"""
    if duration_sec <= 1e-4:
        raise SystemExit(f"无效截取时长: {duration_sec}")
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(src),
            "-t",
            f"{float(duration_sec):.4f}",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def visual_plan_has_non_cut_transition(plan: list[dict]) -> bool:
    if len(plan) <= 1:
        return False
    for i in range(1, len(plan)):
        tr = str(plan[i].get("transition", "cut")).strip().lower() or "cut"
        if tr not in ("cut", "none"):
            return True
    return False


def extract_video_audio_segment(
    src: Path,
    source_start_sec: float,
    duration_sec: float,
    out_m4a: Path,
) -> None:
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-ss",
            f"{max(0.0, float(source_start_sec)):.4f}",
            "-i",
            str(src),
            "-t",
            f"{max(0.05, float(duration_sec)):.4f}",
            "-vn",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def build_visual_plan_ambient_m4a(
    plan: list[dict],
    scene_idx: int,
    work: Path,
) -> Path | None:
    """
    从本镜 visual_plan 抽取未静音视频段的音轨，按与画面相同的切段顺序拼接，再与口播时间线混合。
    全图 / 全静音 / 无可用音轨时返回 None。多段且含非 cut 衔接（fade）时暂不支持。
    """
    wants_clip_audio = False
    for it in plan:
        if not bool(it.get("is_image")) and not bool(it.get("mute_video", True)):
            wants_clip_audio = True
            break
    if not wants_clip_audio:
        return None
    if visual_plan_has_non_cut_transition(plan):
        print(
            f"警告: 场景 {scene_idx}: 多段素材使用 fade 等衔接时暂不支持混入未静音视频音轨，本镜仍仅使用口播轨",
            file=sys.stderr,
        )
        return None

    pieces: list[Path] = []
    for idx, it in enumerate(plan):
        dsec = max(0.05, float(it["duration_sec"]))
        if it.get("intro_hold") or it.get("background_only"):
            part = work / f"_amb_s{scene_idx:03d}_{idx:02d}.m4a"
            make_silence_m4a(dsec, 44100, part)
            pieces.append(part)
            continue
        is_image = bool(it.get("is_image"))
        muted = bool(it.get("mute_video", True))
        part = work / f"_amb_s{scene_idx:03d}_{idx:02d}.m4a"
        if is_image or muted:
            make_silence_m4a(dsec, 44100, part)
            pieces.append(part)
            continue
        src = it.get("path")
        if not isinstance(src, Path):
            src = Path(str(src))
        if not ffprobe_has_audio(src):
            print(
                f"警告: 场景 {scene_idx}: 视频素材 {src.name} 无音轨，以静音替代",
                file=sys.stderr,
            )
            make_silence_m4a(dsec, 44100, part)
            pieces.append(part)
            continue
        ss = float(
            it.get(
                "source_start_sec",
                it.get("timeline_start_sec", 0.0),
            )
            or 0.0
        )
        extract_video_audio_segment(src, ss, dsec, part)
        pieces.append(part)

    if len(pieces) == 1:
        return pieces[0]
    out = work / f"_amb_concat_s{scene_idx:03d}.m4a"
    concat_audios(pieces, out)
    return out


def mix_scene_timeline_with_ambient_m4a(
    timeline_m4a: Path,
    ambient_m4a: Path,
    out_m4a: Path,
) -> None:
    fc = (
        "[1:a]aresample=async=1:first_pts=0[amb];"
        "[0:a][amb]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
    )
    run(
        [
            ffmpeg_bin(),
            "-y",
            "-i",
            str(timeline_m4a),
            "-i",
            str(ambient_m4a),
            "-filter_complex",
            fc,
            "-map",
            "[outa]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            str(out_m4a),
        ]
    )


def main() -> None:
    _init_spin = SpinnerThread(
        "成片流水线初始化（配置、缓存与逐镜准备）…",
        tty_spinner_stream(),
    )
    _init_spin.start()
    try:
        root = Path(__file__).resolve().parents[2]
        # 支持：python3 ... scene/foo.json --no-cache 或 python3 ... --no-cache scene/foo.json
        positional = [a for a in sys.argv[1:] if not str(a).startswith("-")]
        cfg_name = positional[0] if positional else "scene/pipeline_scene_template.json5"
        cfg_path = root / cfg_name
        voice_stem = cfg_path.stem
        cfg = load_json_config(cfg_path)
        rb = truncate_scenes_at_render_break(cfg)
        if rb:
            print(rb, end="", file=sys.stderr)
        out_rel = Path(cfg.get("output_name", "scene_out.mp4"))

        scenes = cfg["scenes"]
        if not scenes:
            raise SystemExit("scenes 为空")
        merge_root_hotwords_defaults_into_scenes(cfg, scenes)
        merge_root_hooks_defaults_into_scenes(cfg, scenes)
        merge_root_scene_title_defaults_into_scenes(cfg, scenes)

        w = int(cfg.get("canvas", {}).get("width", 1080))
        h = int(cfg.get("canvas", {}).get("height", 1920))
        fps = int(cfg.get("canvas", {}).get("fps", 30))
        tts = cfg.get("tts", {})
        if not isinstance(tts, dict):
            tts = {}
        if bool(cfg.get("local_tts_debug", False)):
            tts = dict(tts)
            tts.setdefault("engine", "edge_tts")
            cfg["tts"] = tts
        subtitle_cfg = cfg.get("subtitles", {})
        subtitle_font = subtitle_cfg.get("font_name", "PingFang SC")
        subtitle_font_size = int(subtitle_cfg.get("font_size", 52 if h > w else 38))
        subtitle_margin_v = int(subtitle_cfg.get("margin_v", 160 if h > w else 90))
        subtitle_side_margin = int(subtitle_cfg.get("side_margin", 96 if h > w else 72))
        subtitle_italic = bool(subtitle_cfg.get("italic", False))
        subtitle_strip_punctuation = bool(subtitle_cfg.get("strip_punctuation", True))
        subtitle_max_chars = int(
            subtitle_cfg.get(
                "max_chars",
                derive_subtitle_max_chars(w, subtitle_font_size, subtitle_side_margin),
            )
        )
        fade_seconds, scene_gap_seconds = 0.0, 0.0
        subtitle_min_display = float(subtitle_cfg.get("min_display_units", 10.0))
        if subtitle_min_display < 0:
            subtitle_min_display = 0.0
        bridge_sub_font = str(subtitle_cfg.get("bridge_font_name", "PingFang SC")).strip() or "PingFang SC"
        bridge_sub_size = int(
            subtitle_cfg.get("bridge_font_size", max(28, subtitle_font_size - 8))
        )
        bridge_sub_margin_v = int(
            subtitle_cfg.get("bridge_margin_v", subtitle_margin_v + 20)
        )
        bridge_sub_italic = bool(subtitle_cfg.get("bridge_italic", False))
        bridge_sub_underline = bool(subtitle_cfg.get("bridge_underline", False))
        render_cfg = cfg.get("render", {})
        audio_tracks_cfg = render_cfg.get("audio_tracks", {})
        if not isinstance(audio_tracks_cfg, dict):
            audio_tracks_cfg = {}
        audio_tracks_enabled = bool(audio_tracks_cfg.get("enabled", False))
        audio_tracks_mux_multi = bool(audio_tracks_cfg.get("mux_multi_track", False))
        audio_tracks_export_sidecars = bool(audio_tracks_cfg.get("export_sidecars", True))
        audio_tracks_sidecar_scope = (
            str(audio_tracks_cfg.get("sidecar_scope", "narration_only")).strip().lower()
            or "narration_only"
        )
        if audio_tracks_sidecar_scope not in {"narration_only", "all"}:
            raise SystemExit(
                "render.audio_tracks.sidecar_scope 仅支持 narration_only 或 all"
            )
        audio_tracks_sidecar_format = (
            str(audio_tracks_cfg.get("sidecar_format", "m4a")).strip().lower() or "m4a"
        )
        if audio_tracks_sidecar_format not in {"m4a", "wav"}:
            raise SystemExit(
                "render.audio_tracks.sidecar_format 仅支持 m4a 或 wav"
            )
        render_workers = int(
            render_cfg.get(
                "workers",
                min(4, max(1, (os.cpu_count() or 4) // 2)),
            )
        )
        audio_fx_parsed = parse_audio_fx_config(cfg, root)
        bgm_parsed = parse_bgm_config(cfg, root, scenes)
        background_cfg = parse_background_config(cfg, root)
        scene_sfx_library = (
            audio_fx_parsed["library_dir"]
            if audio_fx_parsed is not None
            else (root / "audio").resolve()
        )

        out_dir = root / "output"
        out_dir.mkdir(exist_ok=True)
        out_path = out_dir / out_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        work = out_path.parent / "_scenes_work"
        work.mkdir(parents=True, exist_ok=True)

        from render_cache import (
            CACHE_SCHEMA_VERSION,
            cache_enabled_flag,
            cache_root_dir,
            collect_scene_media_paths_for_cache,
            collect_tts_weight_sigs,
            file_sig,
            fingerprint,
            pipeline_cache_stamp,
            read_audio_cache_bundle,
            save_audio_cache,
            save_bridge_cache,
            save_video_cache,
            scene_public_dict,
            try_load_bridge_cache,
            try_load_video_cache,
            visual_plan_from_jsonable,
            visual_plan_to_jsonable,
        )

        cache_on = cache_enabled_flag(cfg, sys.argv[1:])
        audio_cache_on = cache_on and not audio_tracks_enabled
        if cache_on and not audio_cache_on:
            print(
                "提示: render.audio_tracks.enabled=true，已禁用音频缓存以确保分轨一致",
                file=sys.stderr,
            )
        cache_base = cache_root_dir(cfg, root)
        if cache_on:
            cache_base.mkdir(parents=True, exist_ok=True)
        n_audio_hit = 0
        n_audio_miss = 0
        n_video_hit = 0
        n_video_miss = 0
        n_bridge_hit = 0
        n_bridge_miss = 0

        scene_subs: list[dict] = []
        render_jobs: list[dict] = []
        t_cursor = 0.0
        n_scenes = len(scenes)
        skipped_render_continue: set[int] = set()
        scene_hook_visual_dur: dict[int, float] = {}

    finally:
        _init_spin.stop()

    for i, sc in enumerate(scenes):
        merge_default_assets_into_scene(sc, cfg)
        _hooks_d = cfg.get("hooks_defaults")
        if isinstance(_hooks_d, dict):
            _np = _hooks_d.get("narration_pip")
            if isinstance(_np, dict):
                sc["_hooks_defaults_narration_pip"] = {
                    k: v for k, v in _np.items() if k != "enabled"
                }
            elif _np is True:
                sc["_hooks_defaults_narration_pip"] = dict(DEFAULT_HOOK_NARRATION_PIP)
            else:
                sc.pop("_hooks_defaults_narration_pip", None)
        else:
            sc.pop("_hooks_defaults_narration_pip", None)
        if isinstance(sc, dict) and scene_skips_render_continue(sc):
            print(
                f"场景 {i + 1}: render_continue，跳过本分镜配音/叠字/画面（不参与成片时间线）",
                file=sys.stderr,
            )
            skipped_render_continue.add(i)
            sc.pop("render_continue", None)
            continue
        timeline_base, _bg_align_hint = resolve_background_timeline_base_sec(
            i,
            t_cursor,
            background_cfg,
            root,
            ffprobe_duration=ffprobe_duration,
        )
        if _bg_align_hint:
            print(f"场景 {i + 1}: {_bg_align_hint}", file=sys.stderr)
        sc["_scene_global_start_sec"] = float(timeline_base)
        sc["_pip_background_cfg"] = background_cfg
        _raw_scene_text = str(sc.get("text", "")).strip()
        _stripped_hooks, _hook_metas = parse_hook_markers(_raw_scene_text)
        sc["_hook_metas"] = _hook_metas
        sc["_text_stripped_hooks"] = _stripped_hooks
        source_text = _stripped_hooks
        tts_raw = sc.get("tts_text")
        tts_override = isinstance(tts_raw, str) and tts_raw.strip() != ""
        scene_tts = merge_tts_for_scene(tts, sc)
        apath_timeline: Path | None = None
        apath_narration_timeline: Path | None = None
        visual_plan: list[dict[str, Any]] | None = None
        speech_dur = 0.0
        dur_total = 0.0
        audio_key = sc.get("audio")
        if audio_key:
            apath_pre = (root / audio_key).resolve()
            if not apath_pre.is_file():
                raise SystemExit(f"场景 {i + 1}: 找不到音频 {apath_pre}")
            spoken_text = source_text
            subtitle_for_scene = source_text
        else:
            narration_in = (
                strip_hook_markers(tts_raw.strip()) if tts_override else source_text
            )
            spoken_text = transform_text_for_tts(narration_in, scene_tts)
            if not spoken_text:
                raise SystemExit(f"场景 {i + 1}: 口语化后文案为空")
            if tts_override:
                subtitle_for_scene = normalize_tts_text(source_text)
            else:
                subtitle_for_scene = transform_text_for_tts(source_text, scene_tts)

        scene_gap_override = sc.get("gap_after_sec")
        br_for_gap = sc.get("bridge_after")
        _trail_bridge = bridge_after_config_resolves_to_file(br_for_gap, root)
        if i < n_scenes - 1 or _trail_bridge:
            if isinstance(br_for_gap, dict) and br_for_gap.get("pause_before_sec") is not None:
                try:
                    gap_after = max(0.0, float(br_for_gap["pause_before_sec"]))
                except (TypeError, ValueError):
                    gap_after = (
                        scene_gap_seconds
                        if scene_gap_override is None
                        else max(0.0, float(scene_gap_override))
                    )
            elif scene_gap_override is None:
                gap_after = scene_gap_seconds
            else:
                gap_after = max(0.0, float(scene_gap_override))
        else:
            gap_after = 0.0

        skip_audio_pipeline = False
        audio_cache_key = ""
        if audio_cache_on:
            fsig: list[str] = []
            for _p in collect_scene_media_paths_for_cache(sc, root):
                fsig.append(file_sig(_p))
            fsig.extend(collect_tts_weight_sigs(tts, root))
            if audio_key:
                fsig.append(file_sig(apath_pre))
            if audio_fx_parsed is not None:
                _tag = resolve_scene_emotion_tag(sc, audio_fx_parsed)
                if _tag != "none":
                    _ovr = sc.get("sfx_override")
                    _ovr_s = str(_ovr).strip() if _ovr else None
                    _sp = resolve_sfx_path(
                        root,
                        audio_fx_parsed["library_dir"],
                        audio_fx_parsed["tag_map"],
                        _tag,
                        _ovr_s,
                    )
                    if _sp is not None:
                        fsig.append(file_sig(_sp))
            for _ev in parse_scene_sfx_events(sc, root, scene_sfx_library):
                fsig.append(file_sig(Path(_ev["path"])))
            _ov_st = resolve_scene_overlay_text_dict(sc)
            if isinstance(_ov_st, dict):
                _rp_st = str(
                    _ov_st.get("sfx", _ov_st.get("sfx_path", _ov_st.get("audio", "")))
                ).strip()
                if _rp_st:
                    _hp_st = (root / _rp_st).resolve()
                    if not _hp_st.is_file():
                        _lp_st = (scene_sfx_library / _rp_st).resolve()
                        if _lp_st.is_file():
                            _hp_st = _lp_st
                    if _hp_st.is_file():
                        fsig.append(file_sig(_hp_st))
            for _item in sc.get("hotwords") or []:
                if not isinstance(_item, dict):
                    continue
                _mg = merge_hotword_item(sc, _item)
                _rp = str(_mg.get("sfx", _mg.get("sfx_path", _mg.get("path", "")))).strip()
                if not _rp:
                    continue
                _hp = (root / _rp).resolve()
                if not _hp.is_file():
                    _lp = (scene_sfx_library / _rp).resolve()
                    if _lp.is_file():
                        _hp = _lp
                if _hp.is_file():
                    fsig.append(file_sig(_hp))
            _root_hooks_m = cfg.get("hooks_defaults")
            for _hdef in list((_root_hooks_m or {}).values()) if isinstance(_root_hooks_m, dict) else []:
                if not isinstance(_hdef, dict):
                    continue
                for _hk in ("image", "img", "video", "path"):
                    _pk = str(_hdef.get(_hk, "")).strip()
                    if not _pk:
                        continue
                    _hp2 = (root / _pk).resolve()
                    if _hp2.is_file():
                        fsig.append(file_sig(_hp2))
            for _hdef in list((sc.get("hooks") or {}).values()):
                if not isinstance(_hdef, dict):
                    continue
                for _hk in ("image", "img", "video", "path"):
                    _pk = str(_hdef.get(_hk, "")).strip()
                    if not _pk:
                        continue
                    _hp2 = (root / _pk).resolve()
                    if _hp2.is_file():
                        fsig.append(file_sig(_hp2))
            _scene_pub_cache = scene_public_dict(sc)
            _scene_pub_cache["text"] = _stripped_hooks
            _hook_layout_fp = hook_layout_for_fingerprint(_hook_metas)
            _afp_blob = None
            if audio_fx_parsed is not None:
                _afp_blob = {
                    "library_dir": str(audio_fx_parsed["library_dir"]),
                    "max_sfx_seconds": audio_fx_parsed.get("max_sfx_seconds"),
                }
            pay_audio = {
                "stamp": pipeline_cache_stamp(cfg),
                "schema": CACHE_SCHEMA_VERSION,
                "scene_idx": i,
                "n_scenes": n_scenes,
                "scene": _scene_pub_cache,
                "scene_title_sfx_token": scene_title_sfx_cache_token(sc),
                "merged_tts": scene_tts,
                "tts": tts,
                "hooks_defaults": cfg.get("hooks_defaults"),
                "hooks": sc.get("hooks"),
                "scene_text_canonical": _stripped_hooks,
                "hook_layout": _hook_layout_fp,
                "hook_span_prev": _hook_span_cache_token(scenes[i - 1]) if i > 0 else [],
                "spoken_text": spoken_text,
                "subtitle_for_scene": subtitle_for_scene,
                "audio_key": str(audio_key) if audio_key else "",
                "gap_after": gap_after,
                "audio_fx": cfg.get("audio_fx"),
                "audio_fx_parsed": _afp_blob,
                "subtitle_timing": {
                    "max_chars": subtitle_max_chars,
                    "min_display_units": subtitle_min_display,
                    "strip_punctuation": subtitle_strip_punctuation,
                    "root_timing_mode": str(
                        (subtitle_cfg.get("timing_mode") if isinstance(subtitle_cfg, dict) else "")
                        or ""
                    ),
                },
            }
            fsig.sort()
            audio_cache_key = fingerprint(pay_audio, fsig)
            _bun = read_audio_cache_bundle(cache_base, audio_cache_key)
            if _bun is not None:
                _meta, _src_m = _bun
                _dest_tl = work / f"scene_{i:03d}_timeline_cached.m4a"
                shutil.copy2(_src_m, _dest_tl)
                _d_probe = ffprobe_duration(_dest_tl)
                if abs(_d_probe - float(_meta.get("dur_total", 0.0))) <= 0.12:
                    apath_timeline = _dest_tl
                    apath_narration_timeline = _dest_tl
                    dur_total = _d_probe
                    sc["_hotword_resolve_duration_sec"] = float(dur_total)
                    speech_dur = float(_meta["speech_dur"])
                    sc["_scene_speech_intro_sec"] = float(_meta.get("scene_speech_intro_sec", 0.0))
                    sc["_scene_title_audio_duration_sec"] = float(
                        _meta.get("_scene_title_audio_duration_sec", 0.0)
                    )
                    sc["_body_narration_duration_sec"] = float(
                        _meta.get("body_narration_duration_sec", 0.0)
                    )
                    _mw = _meta.get("hook_mixin_overlay_windows")
                    if isinstance(_mw, list) and _mw:
                        sc["_hook_mixin_overlay_windows"] = list(_mw)
                    build_hook_overlay_plan(sc, float(dur_total), root, cfg)
                    if i > 0 and (i - 1) not in skipped_render_continue:
                        _pd = scene_hook_visual_dur.get(i - 1)
                        if _pd is not None:
                            _inject_hook_span_continuations_from_previous(
                                scenes[i - 1],
                                sc,
                                float(_pd),
                                float(dur_total),
                                root,
                            )
                    scene_hook_visual_dur[i] = float(dur_total)
                    spoken_text = str(_meta.get("spoken_text", spoken_text))
                    subtitle_for_scene = str(_meta.get("subtitle_for_scene", subtitle_for_scene))
                    visual_plan = visual_plan_from_jsonable(_meta["visual_plan"])
                    sc["_spoken_text_for_timing"] = spoken_text
                    sc["_subtitle_speech_duration"] = speech_dur
                    _sle = _meta.get("subtitle_local_entries")
                    _intro = float(sc.get("_scene_speech_intro_sec", 0.0) or 0.0)
                    _body = float(sc.get("_body_narration_duration_sec", 0.0) or 0.0)
                    if _intro > 1e-6 and _body <= 1e-6:
                        _est = float(speech_dur) - _intro
                        if _est > 0.25:
                            sc["_body_narration_duration_sec"] = _est
                            _body = _est
                    if isinstance(_sle, list) and len(_sle) > 0:
                        sc["_subtitle_local_entries"] = _sle
                    elif _intro > 1e-6 and _body > 1e-6:
                        base_entries = resolve_scene_subtitle_local_entries(
                            sc,
                            subtitle_for_scene,
                            _body,
                            subtitle_max_chars,
                            subtitle_min_display,
                            subtitle_strip_punctuation,
                            subtitle_cfg,
                        )
                        sc["_subtitle_local_entries"] = shift_subtitle_local_entries(
                            base_entries, _intro
                        )
                    else:
                        sc["_subtitle_local_entries"] = resolve_scene_subtitle_local_entries(
                            sc,
                            subtitle_for_scene,
                            speech_dur,
                            subtitle_max_chars,
                            subtitle_min_display,
                            subtitle_strip_punctuation,
                            subtitle_cfg,
                        )
                    skip_audio_pipeline = True
                    n_audio_hit += 1
                else:
                    try:
                        _dest_tl.unlink(missing_ok=True)
                    except OSError:
                        pass

        if not skip_audio_pipeline:
            if audio_cache_on:
                n_audio_miss += 1
            mixin_spec = build_hook_mixin_timeline_spec(sc, root, cfg)
            stripped_sub = str(sc.get("_text_stripped_hooks") or "")
            (
                mixin_vid,
                mixin_model,
                mixin_t2a_sp,
                mixin_t2a_vol,
                mixin_t2a_pitch,
                mixin_t2a_emotion,
                mixin_t2a_pron,
            ) = resolve_minimax_voice_for_hook_mixin(cfg)
            mixin_t2a_cache_on = minimax_cache_enabled(cfg, sys.argv[1:])
            mixin_t2a_mp3_dir = minimax_cache_root(cfg, root) / "mixin_t2a"
            if audio_key and mixin_spec:
                # pipeline_06 写入的 scenes[].audio 为「标题+静音+整段正文」连续 TTS，不含钩位静音；is_mixin_timeline 须重算正文轨
                (
                    apath_body,
                    mixin_wins,
                    _mixin_speech_only,
                    mixin_spans,
                ) = synthesize_hook_mixin_body_m4a(
                    mixin_spec,
                    work,
                    i,
                    root,
                    scene_tts,
                    subtitle_for_scene,
                    stripped_sub,
                    minimax_voice_id=mixin_vid,
                    minimax_model=mixin_model,
                    minimax_speed=mixin_t2a_sp,
                    minimax_vol=mixin_t2a_vol,
                    minimax_pitch=mixin_t2a_pitch,
                    minimax_emotion=mixin_t2a_emotion,
                    minimax_pronunciation_dict=mixin_t2a_pron,
                    minimax_t2a_cache_on=mixin_t2a_cache_on,
                    mixin_t2a_mp3_dir=mixin_t2a_mp3_dir,
                )
                sc["_hook_mixin_overlay_windows"] = mixin_wins
                sc["_hook_mixin_speech_spans"] = mixin_spans
                body_speech_dur = ffprobe_duration(apath_body)
                sc["_body_narration_duration_sec"] = float(body_speech_dur)
                if body_speech_dur < 0.25:
                    raise SystemExit(f"场景 {i + 1}: 正文配音过短（is_mixin_timeline + scenes[].audio）")
                ov_tb = resolve_scene_overlay_text_dict(sc)
                want_title_first = (
                    isinstance(ov_tb, dict)
                    and bool(ov_tb.get("speak_before_body") or ov_tb.get("narrate_title_first"))
                    and str(ov_tb.get("text", "")).strip() != ""
                )
                if want_title_first:
                    title_plain = str(ov_tb.get("text", "")).strip()
                    title_spoken = transform_text_for_tts(title_plain, scene_tts)
                    if not title_spoken:
                        want_title_first = False
                if want_title_first:
                    pause_sec = float(ov_tb.get("pause_after_title_sec", 1.5))
                    pause_sec = max(0.5, min(3.0, pause_sec))
                    gap_extra = pause_before_body_extra_sec(ov_tb)
                    gap_total = pause_sec + gap_extra
                    sr = int(scene_tts.get("sample_rate", 24000))
                    title_sidecar = infer_premerged_title_audio(apath_pre)
                    if title_sidecar.is_file():
                        title_dur = float(ffprobe_duration(title_sidecar))
                        sil_m4a = work / f"scene_{i:03d}_title_gap.m4a"
                        make_silence_m4a(gap_total, sr, sil_m4a)
                        apath = work / f"scene_{i:03d}_title_mixin_body.m4a"
                        concat_m4a_parts_unified_rate(
                            [title_sidecar, sil_m4a, apath_body], apath
                        )
                        sc["_scene_title_audio_duration_sec"] = float(title_dur)
                        sc["_scene_speech_intro_sec"] = float(title_dur + gap_total)
                    else:
                        intro_meta = float(sc.get("_scene_speech_intro_sec", 0.0) or 0.0)
                        if intro_meta > 1e-3:
                            intro_seg = work / f"scene_{i:03d}_prelude_from_merged.m4a"
                            extract_audio_first_seconds(apath_pre, intro_meta, intro_seg)
                            apath = work / f"scene_{i:03d}_title_mixin_body.m4a"
                            concat_m4a_parts_unified_rate([intro_seg, apath_body], apath)
                            intro_dur = float(ffprobe_duration(intro_seg))
                            sc["_scene_speech_intro_sec"] = float(intro_dur)
                            sc["_scene_title_audio_duration_sec"] = max(
                                0.0, float(intro_dur) - float(gap_total)
                            )
                        else:
                            title_m4a = work / f"scene_{i:03d}_title.m4a"
                            synthesize_scene_narration_to_m4a(
                                title_spoken, title_m4a, root, scene_tts
                            )
                            title_dur = float(ffprobe_duration(title_m4a))
                            if title_dur < 0.12:
                                raise SystemExit(f"场景 {i + 1}: 分镜标题配音过短")
                            sil_m4a = work / f"scene_{i:03d}_title_gap.m4a"
                            make_silence_m4a(gap_total, sr, sil_m4a)
                            apath = work / f"scene_{i:03d}_title_body.m4a"
                            concat_m4a_parts_unified_rate(
                                [title_m4a, sil_m4a, apath_body], apath
                            )
                            sc["_scene_title_audio_duration_sec"] = float(title_dur)
                            sc["_scene_speech_intro_sec"] = float(title_dur + gap_total)
                else:
                    apath = apath_body
                    sc["_scene_speech_intro_sec"] = 0.0
                    sc["_scene_title_audio_duration_sec"] = 0.0
            elif audio_key:
                apath = apath_pre
                sc.pop("_hook_mixin_overlay_windows", None)
                sc.pop("_hook_mixin_speech_spans", None)
                intro_pre = float(sc.get("_scene_speech_intro_sec", 0.0) or 0.0)
                body_pre = float(sc.get("_body_narration_duration_sec", 0.0) or 0.0)
                # MiniMax pipeline_06 预拼接「标题 T2A + 静音 + 正文 T2A」时写入；无则视为整段口播
                if not (intro_pre > 1e-6 and body_pre > 1e-6):
                    sc["_scene_speech_intro_sec"] = 0.0
                    sc["_scene_title_audio_duration_sec"] = 0.0
                    sc["_body_narration_duration_sec"] = 0.0
            else:
                apath_body = work / f"scene_{i:03d}.m4a"
                if mixin_spec:
                    (
                        apath_body,
                        mixin_wins,
                        _mixin_speech_only,
                        mixin_spans,
                    ) = synthesize_hook_mixin_body_m4a(
                        mixin_spec,
                        work,
                        i,
                        root,
                        scene_tts,
                        subtitle_for_scene,
                        stripped_sub,
                        minimax_voice_id=mixin_vid,
                        minimax_model=mixin_model,
                        minimax_speed=mixin_t2a_sp,
                        minimax_vol=mixin_t2a_vol,
                        minimax_pitch=mixin_t2a_pitch,
                        minimax_emotion=mixin_t2a_emotion,
                        minimax_pronunciation_dict=mixin_t2a_pron,
                        minimax_t2a_cache_on=mixin_t2a_cache_on,
                        mixin_t2a_mp3_dir=mixin_t2a_mp3_dir,
                    )
                    sc["_hook_mixin_overlay_windows"] = mixin_wins
                    sc["_hook_mixin_speech_spans"] = mixin_spans
                else:
                    synthesize_scene_narration_to_m4a(
                        spoken_text, apath_body, root, scene_tts
                    )
                    sc.pop("_hook_mixin_overlay_windows", None)
                    sc.pop("_hook_mixin_speech_spans", None)
                body_speech_dur = ffprobe_duration(apath_body)
                sc["_body_narration_duration_sec"] = float(body_speech_dur)
                if body_speech_dur < 0.25:
                    raise SystemExit(f"场景 {i + 1}: 正文配音过短")
                ov_tb = resolve_scene_overlay_text_dict(sc)
                want_title_first = (
                    isinstance(ov_tb, dict)
                    and bool(ov_tb.get("speak_before_body") or ov_tb.get("narrate_title_first"))
                    and str(ov_tb.get("text", "")).strip() != ""
                )
                if want_title_first:
                    title_plain = str(ov_tb.get("text", "")).strip()
                    title_spoken = transform_text_for_tts(title_plain, scene_tts)
                    if not title_spoken:
                        want_title_first = False
                if want_title_first:
                    title_m4a = work / f"scene_{i:03d}_title.m4a"
                    synthesize_scene_narration_to_m4a(title_spoken, title_m4a, root, scene_tts)
                    title_dur = ffprobe_duration(title_m4a)
                    if title_dur < 0.12:
                        raise SystemExit(f"场景 {i + 1}: 分镜标题配音过短")
                    pause_sec = float(ov_tb.get("pause_after_title_sec", 1.5))
                    pause_sec = max(0.5, min(3.0, pause_sec))
                    gap_extra = pause_before_body_extra_sec(ov_tb)
                    gap_total = pause_sec + gap_extra
                    sr = int(scene_tts.get("sample_rate", 24000))
                    sil_m4a = work / f"scene_{i:03d}_title_gap.m4a"
                    make_silence_m4a(gap_total, sr, sil_m4a)
                    apath = work / f"scene_{i:03d}_title_body.m4a"
                    concat_m4a_parts_unified_rate([title_m4a, sil_m4a, apath_body], apath)
                    sc["_scene_title_audio_duration_sec"] = title_dur
                    sc["_scene_speech_intro_sec"] = float(title_dur + gap_total)
                else:
                    apath = apath_body
                    sc["_scene_speech_intro_sec"] = 0.0
                    sc["_scene_title_audio_duration_sec"] = 0.0

            apath_narr = apath
            if audio_fx_parsed is not None:
                tag = resolve_scene_emotion_tag(sc, audio_fx_parsed)
                if tag != "none":
                    ovr = sc.get("sfx_override")
                    ovr_str = str(ovr).strip() if ovr else None
                    sfx_p = resolve_sfx_path(
                        root,
                        audio_fx_parsed["library_dir"],
                        audio_fx_parsed["tag_map"],
                        tag,
                        ovr_str,
                    )
                    if sfx_p is not None:
                        apath_mixed = work / f"scene_{i:03d}_narr_sfx.m4a"
                        mix_narration_with_sfx(
                            apath_narr,
                            sfx_p,
                            apath_mixed,
                            sfx_gain_for_scene(sc, audio_fx_parsed),
                            audio_fx_parsed["max_sfx_seconds"],
                        )
                        apath_narr = apath_mixed

            speech_dur = ffprobe_duration(apath_narr)
            if speech_dur < 0.5:
                raise SystemExit(f"场景 {i + 1}: 配音过短")
            sc["_spoken_text_for_timing"] = spoken_text
            intro_sec = scene_title_speak_before_intro_sec(sc)
            body_for_sub = float(sc.get("_body_narration_duration_sec", 0.0) or 0.0)
            stripped_sub = str(sc.get("_text_stripped_hooks") or "")
            _explicit_sub = sc.get("subtitle_segments")
            if (
                not (isinstance(_explicit_sub, list) and len(_explicit_sub) > 0)
                and isinstance(sc.get("_hook_mixin_speech_spans"), list)
                and len(sc["_hook_mixin_speech_spans"]) > 0
            ):
                base_entries = build_hook_mixin_subtitle_local_entries(
                    sc,
                    subtitle_for_scene,
                    stripped_sub,
                    sc["_hook_mixin_speech_spans"],
                    subtitle_max_chars,
                    subtitle_min_display,
                    subtitle_strip_punctuation,
                    subtitle_cfg,
                )
                if intro_sec > 1e-6:
                    sc["_subtitle_local_entries"] = shift_subtitle_local_entries(
                        base_entries, intro_sec
                    )
                else:
                    sc["_subtitle_local_entries"] = base_entries
            elif intro_sec > 1e-6 and body_for_sub > 1e-6:
                base_entries = resolve_scene_subtitle_local_entries(
                    sc,
                    subtitle_for_scene,
                    body_for_sub,
                    subtitle_max_chars,
                    subtitle_min_display,
                    subtitle_strip_punctuation,
                    subtitle_cfg,
                )
                sc["_subtitle_local_entries"] = shift_subtitle_local_entries(
                    base_entries, intro_sec
                )
            else:
                sc["_subtitle_local_entries"] = resolve_scene_subtitle_local_entries(
                    sc,
                    subtitle_for_scene,
                    speech_dur,
                    subtitle_max_chars,
                    subtitle_min_display,
                    subtitle_strip_punctuation,
                    subtitle_cfg,
                )
            sc["_subtitle_speech_duration"] = speech_dur

            if gap_after > 0:
                apath_timeline = work / f"scene_{i:03d}_padded.m4a"
                extend_audio_tail_silence(apath_narr, gap_after, apath_timeline)
            else:
                apath_timeline = apath_narr
            if gap_after > 0:
                apath_narration_timeline = work / f"scene_{i:03d}_narration_padded.m4a"
                extend_audio_tail_silence(apath, gap_after, apath_narration_timeline)
            else:
                apath_narration_timeline = apath

            dur_for_visual = ffprobe_duration(apath_timeline)
            sc["_hotword_resolve_duration_sec"] = float(dur_for_visual)
            build_hook_overlay_plan(sc, float(dur_for_visual), root, cfg)
            if i > 0 and (i - 1) not in skipped_render_continue:
                _pd = scene_hook_visual_dur.get(i - 1)
                if _pd is not None:
                    _inject_hook_span_continuations_from_previous(
                        scenes[i - 1],
                        sc,
                        float(_pd),
                        float(dur_for_visual),
                        root,
                    )
            scene_hook_visual_dur[i] = float(dur_for_visual)
            visual_plan = build_scene_visual_plan(sc, root, dur_for_visual, i, background_cfg)

            if not audio_key:
                amb = build_visual_plan_ambient_m4a(visual_plan, i, work)
                if amb is not None:
                    mixed_amb = work / f"scene_{i:03d}_timeline_amb.m4a"
                    mix_scene_timeline_with_ambient_m4a(apath_timeline, amb, mixed_amb)
                    apath_timeline = mixed_amb

            scene_sfx_events = parse_scene_sfx_events(sc, root, scene_sfx_library)
            scene_sfx_events.extend(
                parse_scene_title_sfx_events(
                    sc, root, scene_sfx_library, dur_for_visual, scene_idx=i
                )
            )
            sc["_hotword_sfx_scene_idx"] = int(i)
            scene_sfx_events.extend(parse_hotword_sfx_events(sc, root, scene_sfx_library))
            scene_sfx_events.extend(
                parse_hotword_timeline_clear_sfx_events(
                    sc, root, scene_sfx_library, i, int(h)
                )
            )
            scene_sfx_events.extend(
                parse_hook_overlay_sfx_events(sc, root, scene_sfx_library, dur_for_visual)
            )
            if scene_sfx_events:
                apath_timeline_fx = work / f"scene_{i:03d}_timeline_sfx.m4a"
                mix_audio_with_sfx_events(apath_timeline, scene_sfx_events, apath_timeline_fx)
                apath_timeline = apath_timeline_fx

            append_hotword_video_audio_mix_items(sc, float(dur_for_visual), scene_idx=i)
            apath_timeline = mix_hook_overlay_audio_into_timeline(
                apath_timeline, sc, work, i
            )

            dur_total = ffprobe_duration(apath_timeline)
            if audio_cache_on and audio_cache_key:
                save_audio_cache(
                    cache_base,
                    audio_cache_key,
                    apath_timeline,
                    {
                        "speech_dur": speech_dur,
                        "dur_total": dur_total,
                        "spoken_text": spoken_text,
                        "subtitle_for_scene": subtitle_for_scene,
                        "visual_plan": visual_plan_to_jsonable(visual_plan),
                        "scene_speech_intro_sec": sc.get("_scene_speech_intro_sec", 0.0),
                        "_scene_title_audio_duration_sec": sc.get(
                            "_scene_title_audio_duration_sec", 0.0
                        ),
                        "body_narration_duration_sec": sc.get("_body_narration_duration_sec", 0.0),
                        "subtitle_local_entries": sc.get("_subtitle_local_entries"),
                        "hook_mixin_overlay_windows": sc.get("_hook_mixin_overlay_windows"),
                        "hook_mixin_speech_spans": sc.get("_hook_mixin_speech_spans"),
                    },
                )

        vp = work / f"part_{i:03d}_v.mp4"
        # 主轨裁切/动效必须参与视频缓存键：仅改 assets.motion / fit_mode 时 plan 路径不变，否则会错误复用旧 part_v（如仍带 Ken Burns 平移）
        _fit_v = str(
            sc.get(
                "fit_mode",
                background_cfg.get("foreground_fit", "cover") if background_cfg else "cover",
            )
        ).strip().lower() or "cover"
        _fgs_v = float(
            sc.get(
                "foreground_scale",
                background_cfg.get("foreground_scale", 1.0) if background_cfg else 1.0,
            )
        )
        if apath_timeline is None or apath_narration_timeline is None:
            raise SystemExit(f"场景 {i + 1}: 音轨生成失败")
        if visual_plan is None:
            raise SystemExit(f"场景 {i + 1}: 画面计划生成失败")
        _align_speech = float(
            sc.get("_body_narration_duration_sec")
            or sc.get("_scene_speech_body_sec")
            or speech_dur
            or 0.0
        )
        _align_intro = float(sc.get("_scene_speech_intro_sec", 0.0) or 0.0)
        _lc_hint = attach_longcat_scene_align(
            sc,
            i,
            background_cfg=background_cfg,
            root=root,
            voice_stem=voice_stem,
            align_speech_sec=_align_speech,
            speech_intro_sec=_align_intro,
            ffprobe_duration=ffprobe_duration,
        )
        if _lc_hint:
            print(f"场景 {i + 1}: {_lc_hint}", file=sys.stderr)
        visual_plan = apply_background_source_offset_to_plan(visual_plan, sc)
        v_payload = {
            "stamp": pipeline_cache_stamp(cfg),
            "schema": CACHE_SCHEMA_VERSION,
            "scene_idx": i,
            "w": w,
            "h": h,
            "fps": fps,
            "fade_seconds": fade_seconds,
            "background": background_cfg,
            "plan": visual_plan_to_jsonable(visual_plan),
            "motion_mode": resolve_assets_motion_mode(sc),
            "fit_mode": _fit_v,
            "foreground_scale": _fgs_v,
            "scene_title": resolve_scene_overlay_text_dict(sc),
            "hotwords": sc.get("hotwords"),
            "hotwords_defaults": sc.get("hotwords_defaults") or sc.get("hotword_defaults"),
            "hooks_defaults": cfg.get("hooks_defaults"),
            "hooks": sc.get("hooks"),
            "scene_text_canonical": _stripped_hooks,
            "hook_layout": hook_layout_for_fingerprint(_hook_metas),
            "hook_span_prev": _hook_span_cache_token(scenes[i - 1]) if i > 0 else [],
        }
        vfs: list[str] = []
        _ff = find_font_file()
        if _ff is not None and _ff.is_file():
            vfs.append(file_sig(Path(_ff)))
        video_cache_key = fingerprint(v_payload, vfs)

        render_jobs.append(
            {
                "scene_idx": i,
                "duration": dur_total,
                "out": vp,
                "audio": apath_timeline,
                "narration_audio": apath_narration_timeline,
                "visual_plan": visual_plan,
                "video_cache_key": video_cache_key,
            }
        )

        scene_subs.append(
            {
                "start": t_cursor,
                "speech_end": t_cursor + speech_dur,
                "end": t_cursor + dur_total,
                "text": subtitle_for_scene,
                "_subtitle_local_entries": sc.get("_subtitle_local_entries"),
                "_hw_scene_idx": int(i),
                "_scene_global_start": float(t_cursor),
                "_hotword_resolve_duration_sec": float(
                    sc.get("_hotword_resolve_duration_sec") or 0.0
                ),
            }
        )
        t_cursor += dur_total
        br = sc.get("bridge_after")
        if isinstance(br, dict):
            rel_b = _bridge_after_video_rel(br)
            if rel_b:
                src_b = (root / rel_b).resolve()
                if src_b.is_file():
                    bdur_core_sub = compute_bridge_core_duration_sec(br, src_b, root)
                    bdur_total = compute_bridge_encoded_duration_sec(br, src_b, root)
                    bridge_cap = strip_hook_markers(
                        str(br.get("subtitle", br.get("text", ""))).strip()
                    )
                    if bridge_cap:
                        scene_subs.append(
                            {
                                "start": t_cursor,
                                "speech_end": t_cursor + bdur_core_sub,
                                "end": t_cursor + bdur_core_sub,
                                "text": bridge_cap,
                                "ass_style": "bridge",
                                "_hw_scene_idx": None,
                                "_scene_global_start": float(t_cursor),
                                "_hotword_resolve_duration_sec": 0.0,
                            }
                        )
                    t_cursor += bdur_total

    if not render_jobs:
        raise SystemExit(
            "无可成片分镜：全部分镜均标记 render_continue，或时间线为空"
        )

    jobs_to_render: list[dict] = []
    for job in render_jobs:
        vk = str(job.get("video_cache_key", ""))
        if cache_on and vk and try_load_video_cache(cache_base, vk, job["out"]):
            n_video_hit += 1
        else:
            jobs_to_render.append(job)
            if cache_on:
                n_video_miss += 1

    with ThreadPoolExecutor(max_workers=max(1, render_workers)) as executor:
        futures = []
        for job in jobs_to_render:
            sc = scenes[job["scene_idx"]]
            sc.setdefault("_pipeline_root", str(root.resolve()))
            futures.append(
                executor.submit(
                    render_scene_visual_plan,
                    job["visual_plan"],
                    job["duration"],
                    job["out"],
                    w,
                    h,
                    fps,
                    fade_seconds,
                    job["scene_idx"],
                    sc,
                    work,
                    background_cfg,
                )
            )
        for future in as_completed(futures):
            future.result()

    print(
        f"[pipeline_07] 分镜画面编码已全部结束（{len(jobs_to_render)} 条），随后 bridge / 拼接 / 烧录字幕",
        flush=True,
    )

    if cache_on:
        for job in jobs_to_render:
            vk = str(job.get("video_cache_key", ""))
            if vk:
                save_video_cache(cache_base, vk, job["out"], float(job["duration"]))

    bridge_by_scene: dict[int, tuple[Path, Path, float]] = {}
    bridge_narration_by_scene: dict[int, Path] = {}
    for i, sc in enumerate(scenes):
        if i in skipped_render_continue:
            continue
        br = sc.get("bridge_after")
        if not isinstance(br, dict):
            continue
        rel = _bridge_after_video_rel(br)
        if not rel:
            continue
        src_bridge = (root / rel).resolve()
        out_v = work / f"bridge_after_{i:03d}_v.mp4"
        out_a = work / f"bridge_after_{i:03d}_a.m4a"
        bdur_total = compute_bridge_encoded_duration_sec(br, src_bridge, root)
        bd_core = compute_bridge_core_duration_sec(br, src_bridge, root)
        br_pay = {
            "stamp": pipeline_cache_stamp(cfg),
            "schema": CACHE_SCHEMA_VERSION,
            "scene_idx": i,
            "bridge": br,
            "w": w,
            "h": h,
            "fps": fps,
            "background": background_cfg,
        }
        br_key = fingerprint(br_pay, [file_sig(src_bridge)])
        loaded = False
        if cache_on and try_load_bridge_cache(cache_base, br_key, out_v, out_a):
            loaded = True
            n_bridge_hit += 1
        if not loaded:
            if cache_on:
                n_bridge_miss += 1
            try:
                bv0, ba0, bd_r = render_bridge_after_segment(
                    br,
                    i,
                    root,
                    work,
                    w,
                    h,
                    fps,
                    background_cfg,
                )
            except RuntimeError as exc:
                raise SystemExit(f"场景 {i + 1} bridge_after 渲染失败: {exc}") from exc
            if cache_on:
                save_bridge_cache(cache_base, br_key, bv0, ba0, bd_r)
        else:
            bv0, ba0 = out_v, out_a
        try:
            bv_fin, ba_fin, _bd_x = append_bridge_pause_after_trailer(
                br,
                bv0,
                ba0,
                bd_core,
                i,
                work,
                w,
                h,
                fps,
                background_cfg,
            )
        except RuntimeError as exc:
            raise SystemExit(f"场景 {i + 1} bridge_after 尾段拼接失败: {exc}") from exc
        bridge_by_scene[i] = (bv_fin, ba_fin, bdur_total)
        bridge_tts_rel = str(br.get("_pipeline_bridge_tts_mp3", "")).strip()
        bridge_tts_path = (root / bridge_tts_rel).resolve() if bridge_tts_rel else None
        bridge_narr = work / f"bridge_after_{i:03d}_narration.m4a"
        if bridge_tts_path is not None and bridge_tts_path.is_file():
            _normalize_bridge_tts_to_m4a(bridge_tts_path, bd_core, bridge_narr)
        else:
            make_silence_m4a(bd_core, 44100, bridge_narr)
        pause_after = bridge_pause_after_sec(br)
        if pause_after > 1e-6:
            bridge_narr_pad = work / f"bridge_after_{i:03d}_narration_padded.m4a"
            make_silence_m4a(pause_after, 44100, work / f"bridge_after_{i:03d}_narration_pause.m4a")
            concat_m4a_parts_unified_rate(
                [
                    bridge_narr,
                    work / f"bridge_after_{i:03d}_narration_pause.m4a",
                ],
                bridge_narr_pad,
            )
            bridge_narr = bridge_narr_pad
        bridge_narration_by_scene[i] = bridge_narr

    concat_video_parts: list[Path] = []
    concat_audio_parts: list[Path] = []
    concat_narration_parts: list[Path] = []
    bgm_segment_scenes: list[dict] = []
    bgm_segment_durs: list[float] = []
    jobs_ordered = sorted(render_jobs, key=lambda j: int(j["scene_idx"]))
    for job in jobs_ordered:
        idx = int(job["scene_idx"])
        sc_seg = scenes[idx]
        concat_video_parts.append(job["out"])
        concat_audio_parts.append(job["audio"])
        if audio_tracks_enabled:
            narr_job = job.get("narration_audio")
            if not narr_job:
                raise SystemExit(f"场景 {idx + 1}: 分轨开启但缺少口播轨")
            concat_narration_parts.append(Path(narr_job))
        bgm_segment_durs.append(float(job["duration"]))
        bgm_segment_scenes.append(sc_seg)
        if idx in bridge_by_scene:
            bv, ba, bd = bridge_by_scene[idx]
            concat_video_parts.append(bv)
            concat_audio_parts.append(ba)
            if audio_tracks_enabled:
                bn = bridge_narration_by_scene.get(idx)
                if bn is None:
                    raise SystemExit(f"场景 {idx + 1}: 分轨开启但缺少过渡口播轨")
                concat_narration_parts.append(bn)
            bgm_segment_durs.append(float(bd))
            bgm_segment_scenes.append(sc_seg)

    timeline_total_sec = float(sum(bgm_segment_durs))
    duration = timeline_total_sec

    merged_v = work / "_merged_video.mp4"
    merged_a = work / "_merged_audio.m4a"
    merged_narration_a = work / "_merged_narration.m4a"
    print(
        f"[pipeline_07] 拼接无字幕画面轨（{len(concat_video_parts)} 段）→ {merged_v.name} …",
        flush=True,
    )
    concat_videos(concat_video_parts, merged_v)
    concat_audios(concat_audio_parts, merged_a)
    if audio_tracks_enabled:
        concat_audios(concat_narration_parts, merged_narration_a)
    final_a = merged_a
    if bgm_parsed is not None:
        mixed_bgm_a = work / "_merged_audio_bgm.m4a"
        mute_iv_global = collect_global_bgm_mute_intervals(
            jobs_ordered,
            scenes,
            bridge_by_scene,
            float(duration),
            root,
        )
        use_stitched = scenes_have_bgm_segment_override(scenes, root) or (
            bgm_parsed.get("path") is None
        )
        if use_stitched:
            stitched_bed = build_stitched_scene_bgm_bed(
                bgm_segment_scenes,
                bgm_segment_durs,
                bgm_parsed,
                root,
                work,
            )
            mix_audio_with_bgm(
                merged_a,
                stitched_bed,
                mixed_bgm_a,
                0.0,
                False,
                0.0,
                0.0,
                bgm_parsed.get("ducking"),
                bgm_mute_intervals=mute_iv_global,
            )
        else:
            mix_audio_with_bgm(
                merged_a,
                bgm_parsed["path"],
                mixed_bgm_a,
                bgm_parsed["gain_db"],
                bgm_parsed["loop"],
                bgm_parsed["fade_in_sec"],
                bgm_parsed["fade_out_sec"],
                bgm_parsed.get("ducking"),
                bgm_mute_intervals=mute_iv_global,
            )
        final_a = mixed_bgm_a

    other_a: Path | None = None
    if audio_tracks_enabled:
        other_a = work / "_merged_other.m4a"
        print("[pipeline_07] 分轨：从口播混音中 derive other 轨（amix）…", flush=True)
        subtract_narration_from_mix(final_a, merged_narration_a, other_a)
        if audio_tracks_export_sidecars:
            ext = audio_tracks_sidecar_format
            export_audio_sidecar(
                merged_narration_a,
                out_path.parent / f"{out_path.stem}_spoken.{ext}",
                audio_tracks_sidecar_format,
            )
            if audio_tracks_sidecar_scope == "all":
                export_audio_sidecar(
                    final_a,
                    out_path.parent / f"{out_path.stem}_full_mix.{ext}",
                    audio_tracks_sidecar_format,
                )
                export_audio_sidecar(
                    other_a,
                    out_path.parent / f"{out_path.stem}_other.{ext}",
                    audio_tracks_sidecar_format,
                )
            else:
                cleanup_non_narration_sidecars(out_path.parent, out_path.stem)

    muxed = work / "_mux.mp4"
    print(f"[pipeline_07] 封装音视频 → {muxed.name}（视频轨复制）…", flush=True)
    if audio_tracks_enabled and audio_tracks_mux_multi and other_a is not None:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(merged_v),
                "-i",
                str(final_a),
                "-i",
                str(merged_narration_a),
                "-i",
                str(other_a),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-map",
                "2:a:0",
                "-map",
                "3:a:0",
                "-disposition:a:0",
                "default",
                "-disposition:a:1",
                "0",
                "-disposition:a:2",
                "0",
                "-metadata:s:a:0",
                "title=full_mix",
                "-metadata:s:a:1",
                "title=spoken",
                "-metadata:s:a:2",
                "title=other",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(muxed),
            ]
        )
    else:
        run(
            [
                ffmpeg_bin(),
                "-y",
                "-i",
                str(merged_v),
                "-i",
                str(final_a),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                str(muxed),
            ]
        )

    subs_path = work / "_burnin.srt"
    ass_path = work / "_burnin.ass"
    subtitle_entries = build_subtitle_entries(
        scene_subs,
        max_chars=subtitle_max_chars,
        min_display_units=subtitle_min_display,
        strip_punctuation=subtitle_strip_punctuation,
    )
    write_srt(subtitle_entries, subs_path)
    sub_font_col = str(subtitle_cfg.get("font_color", "white")).strip() or "white"
    main_sub_bgr = _overlay_font_color_to_ass_primary(sub_font_col)
    br_fc = subtitle_cfg.get("bridge_font_color")
    if br_fc is not None and str(br_fc).strip() != "":
        bridge_sub_bgr = _overlay_font_color_to_ass_primary(str(br_fc).strip())
    else:
        bridge_sub_bgr = main_sub_bgr
    write_ass(
        subtitle_entries,
        ass_path,
        w,
        h,
        subtitle_font,
        subtitle_font_size,
        subtitle_margin_v,
        subtitle_side_margin,
        subtitle_italic,
        bridge_font_name=bridge_sub_font,
        bridge_font_size=bridge_sub_size,
        bridge_margin_v=bridge_sub_margin_v,
        bridge_italic=bridge_sub_italic,
        bridge_underline=bridge_sub_underline,
        main_primary_bgr=main_sub_bgr,
        bridge_primary_bgr=bridge_sub_bgr,
        scenes=scenes,
    )
    srt_sidecar = out_path.parent / f"{out_path.stem}_subtitles.srt"
    shutil.copy2(subs_path, srt_sidecar)
    cfg_copy_target = out_path.parent / cfg_path.name
    if cfg_path.resolve() != cfg_copy_target.resolve():
        shutil.copy2(cfg_path, cfg_copy_target)

    disc_cfg = parse_global_disclaimer_config(cfg)
    brand_cfg = parse_global_brand_config(cfg, root)
    render_cfg = cfg.get("render") if isinstance(cfg.get("render"), dict) else {}
    burn_subtitles = _hook_truthy_config(render_cfg.get("burn_subtitles", True))
    overlay_labels: list[str] = []
    if burn_subtitles:
        overlay_labels.append("ASS 字幕")
    if disc_cfg is not None:
        overlay_labels.append("disclaimer")
    if brand_cfg is not None:
        overlay_labels.append("global_brand")
    overlay_label = " + ".join(overlay_labels) if overlay_labels else "无额外叠层"
    print(
        f"[pipeline_07] 整片叠加：{overlay_label}（"
        + ("整片再编码为 H.264，" if overlay_labels else "无滤镜时 copy，")
        + f"约 {duration:.1f}s，通常比分镜合成更久）…",
        flush=True,
    )
    run_global_burnin_encode(
        muxed,
        out_path,
        ass_path=ass_path,
        work=work,
        canvas_w=w,
        canvas_h=h,
        disc_cfg=disc_cfg,
        brand_cfg=brand_cfg,
        burn_subtitles=burn_subtitles,
        cwd=root,
    )

    poster_path = copy_preview_image_if_configured(cfg, root, out_path)
    preview_src = _resolve_preview_source(cfg, root)
    if preview_src is not None and bool(preview_src[0].get("embed_in_mp4", True)):
        try:
            embed_preview_attached_pic_in_mp4(out_path, preview_src[1])
            print(
                style_tag("[preview] 已写入 MP4 内嵌封面（attached_pic）"),
                file=sys.stderr,
            )
        except RuntimeError as exc:
            print(
                style_warn(
                    f"警告: 写入 MP4 内嵌封面失败（侧栏预览图仍可用）: {exc}"
                ),
                file=sys.stderr,
            )

    def _plog(p: Path | str) -> str:
        return path_for_log(p, root)

    print("", file=sys.stderr)
    print(style_heading("── 成片输出 ──"), file=sys.stderr)
    print(fmt_label_path("  成片:     ", _plog(out_path)), file=sys.stderr)
    if cache_on:
        n_in = len(render_jobs)
        print(
            style_dim(
                f"  渲染缓存: 音频 {n_audio_hit}/{n_in} · 画面 {n_video_hit}/{n_in} · 过渡 {n_bridge_hit}"
                f"（未命中 音{n_audio_miss} 画{n_video_miss} 渡{n_bridge_miss}）"
            ),
            file=sys.stderr,
        )
        print(f"            {style_path(_plog(cache_base))}", file=sys.stderr)
    print(fmt_label_path("  软字幕:   ", _plog(srt_sidecar)), file=sys.stderr)
    if poster_path is not None and poster_path.is_file():
        print(fmt_label_path("  预览图:   ", _plog(poster_path)), file=sys.stderr)
    n_bridge = len(bridge_by_scene)
    print(style_dim("  ── 统计 ──"), file=sys.stderr)
    print(
        style_dim(
            f"    总时长 {duration:.2f}s · 配置分镜 {len(scenes)} · 成片分镜 {len(render_jobs)}"
        ),
        file=sys.stderr,
    )
    print(
        style_dim(
            f"    过渡 {n_bridge} · 字幕条 {len(subtitle_entries)} · 并行 {render_workers} worker"
        ),
        file=sys.stderr,
    )
    print(fmt_label_path("  FFmpeg:   ", _plog(ffmpeg_bin())), file=sys.stderr)


if __name__ == "__main__":
    main()
