# pipeline_scene_template.json5 使用说明

本文档以 `scene/pipeline_scene_template.json5` 为**标准模版**，用表格列出其中出现的参数及配置方式。文件格式为 **JSON5**（支持 `//` 与 `/* */` 注释），读取需 `pip install json5`（见 `requirements.txt`）。

**可视化编辑同一类模版（分镜口播、热词、钩子、预览与渲染）可使用本地 Web Studio**（`gui/web-studio`），操作说明见：[CONFIG_STUDIO.md](./CONFIG_STUDIO.md)。

**常用命令（在 `video-work/` 下）：**

| 用途 | 命令 |
|------|------|
| 全流程（MiniMax 复刻 + 分镜 T2A + 渲染） | `python3 scripts/render_from_template.py scene/pipeline_scene_template.json5` |
| 同义入口 | `python3 scripts/minimax/pipeline_06_minimax_tts_render.py scene/pipeline_scene_template.json5` |
| 仅渲染（各镜已有 `scenes[].audio`） | `python3 scripts/render/pipeline_07_render_video.py scene/<stem>.pipeline.json` |

路径类字段一般为相对 **`video-work/` 根目录** 的相对路径（绝对路径也可用）。

### 近期与代码对齐的变更（摘要）

- **`background.media`（推荐）**：全片底板除 `color` 外，可填**一张静图或一段视频**（相对项目根的路径）。静图循环铺满镜长；视频短于镜长时自动 **stream 循环** 再铺满，与前景合成规则不变。**`background.image` / `image_path` 仍可读**，新配置请统一写 `media`。
- **`background.media_playback_speed`**（可选，默认 `1`）：**仅视频底**可调相对倍速（`setpts`）；静图/纯色底忽略。同义 **`playback_speed`**。
- **`local_tts_debug: true`**：`pipeline_06` 跳过 MiniMax 时，**未写 `tts.engine` 默认 `edge_tts`**（与未开 debug 一致；纯离线请显式 `say`）（与 `pipeline_07` 一致）。
- 模版示例里热词布局已包含 **`bottom_stack_center`** 等键；根级 `scene_title_defaults` 中的 **`pause_before_body_extra_sec`** 可与成片 `_scene_speech_intro_sec`、热词起始对齐（见 §14）。

---

## 1. 根级参数一览

| 参数 | 类型 | 说明 |
|------|------|------|
| `output_name` | string | 成片输出路径，相对 `output/`，例如 `2026-04-12/主题名/video.mp4`。 |
| `local_tts_debug` | boolean | `true` 时 `pipeline_06` **跳过 MiniMax** 复刻与 T2A，按根级 `tts` 本机合成（与成片一致）；**未写 `tts.engine` 时默认 `edge_tts`**，纯离线可显式 `say`。本机 TTS 有增量缓存（与 `minimax.cache` 同一开关，与成片 `render.cache` 无关）。省钱调画面/节奏，定稿后改 `false` 再走远程。 |
| `render_debug` | boolean | `true` 时不使用增量渲染缓存（等同 `RENDER_CACHE=0` / `--no-cache`），便于调热词、滤镜；日常合成可 `false`。 |
| `canvas` | object | 画布分辨率与帧率，见下表。 |
| `minimax` | object | MiniMax TTS / 声线相关，见下表。 |
| `subtitles` | object | 烧录字幕（ASS Main 样式），见下表。 |
| `disclaimer` | object | 全局免责声明（默认左上小字），见下表。 |
| `global_brand` | object | 全片角标（默认左下），见下表。 |
| `scene_transition` | object | 分镜间过渡与镜尾静音，见下表。 |
| `render` | object | 渲染并行与缓存，见下表。 |
| `preview` | object | 成片侧栏预览图与 MP4 内嵌封面，见下表。 |
| `bgm` | object | 全局配乐、ducking、镜间 BGM 衔接，见下表。 |
| `background` | object | 全片底板（**色** + 可选 **`media` 图或视频**）；无主轨素材时画面铺此层。详见 §11。 |
| `default_assets` | object | 分镜未写主素材时的兜底，与 `scenes[].assets` 合并，分镜覆盖根级。 |
| `hotwords_defaults` | object | 全片热词默认；可与 `scenes[].hotwords_defaults` 浅合并（分镜覆盖）。 |
| `hooks_defaults` | object | 全片内联钩子默认；与 `scenes[].hooks` 浅合并（分镜覆盖）。见 §20。 |
| `scene_title_defaults` | object | 全片分镜标题叠字默认（除每镜必异的 `text`）；与 `scenes[].scene_title` 浅合并（分镜覆盖）。旧名 `overlay_text_defaults` 仍可读。 |
| `scenes` | array | 分镜列表，顺序即时间线顺序。 |

---

## 2. `canvas`

| 参数 | 类型 | 说明 |
|------|------|------|
| `width` | number | 像素宽度，如 `1280`。 |
| `height` | number | 像素高度，如 `720`。 |
| `fps` | number | 帧率，如 `30`。 |

---

## 3. `minimax`

| 参数 | 类型 | 说明 |
|------|------|------|
| `model` | string | 语音模型 id，如 `speech-2.8-hd`。 |
| `voice_id` | string | 可选。MiniMax 音色 ID；亦可设环境变量 `MINIMAX_TTS_VOICE_ID` 或写入 `account/minimax.env`（`--voice-id` 优先级最高）。 |
| `cache.enabled` | boolean | 是否启用 MiniMax 相关缓存。 |
| `cache.dir` | string | 缓存目录，如 `voice/_cache`。 |

---

## 4. `subtitles`

| 参数 | 类型 | 说明 |
|------|------|------|
| `font_name` | string | 主字幕字体名（ASS Main）。 |
| `font_size` | number | 主字幕字号。 |
| `font_color` | string | 主字幕填充色（如 `white`、`#E8E8E8`）；烧录 ASS Main 的 PrimaryColour，且为纯文案热词 **`ink_progress`** 的**起始色**。 |
| `margin_v` | number | 主字幕垂直边距（底对齐相关）。 |
| `side_margin` | number | 左右安全边距。 |
| `italic` | boolean | 主字幕是否斜体。 |
| `strip_punctuation` | boolean | **已废弃**；标点始终出现在烧录字幕中，该键读取后忽略。 |
| `min_display_units` | number | 合并过短字幕行的阈值（减少「一字一行」）。 |
| `bridge_font_name` | string | `bridge_after` 过渡段字幕字体（Bridge 样式）。 |
| `bridge_font_size` | number | 过渡段字幕字号。 |
| `bridge_margin_v` | number | 过渡段垂直边距。 |
| `bridge_italic` | boolean | 过渡段是否斜体。 |
| `bridge_underline` | boolean | 过渡段是否下划线。 |
| `bridge_font_color` | string | 可选；过渡段 Bridge 字幕色及该段上 **`ink_progress`** 的起始色；未写则与 **`font_color`** 相同。 |

未在模版中出现的常用键（流水线支持）：`max_chars`（单行宽度预算）、`timing_mode`、`scenes[].subtitle_timing_mode`、`scenes[].subtitle_segments` 等，见 `scripts/render/pipeline_07_render_video.py` 文档串。

---

## 5. `disclaimer`

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否叠加免责声明。 |
| `text` | string | 文案内容。 |
| `position` | string | 如 `top_left`（亦可 `top_right` 等，见实现）。 |
| `font_size` | number | 字号。 |
| `font_color` | string | 颜色，支持 FFmpeg 形式如 `white@0.72`。 |
| `margin_h` | number | 水平边距。 |
| `margin_v` | number | 垂直边距。 |

根级也可把 `disclaimer` 写成**字符串**，等价于只填 `text`。

---

## 6. `global_brand`

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否叠加全片角标。 |
| `image` | string | 图片或短视频路径（如 `material/brand/logo.mp4`）。 |
| `shape` | string | 如 `circle` 圆形裁切。 |
| `circle_feather_px` | number | 圆形边缘羽化像素。 |
| `margin_h` | number | 水平边距。 |
| `margin_v` | number | 垂直边距。 |
| `scale` | number | 相对画布的缩放系数。 |
| `opacity` | number | 不透明度 `0～1`。 |

亦可使用文字角标等（见 `parse_global_brand_config`），模版以图片/视频为主。

---

## 7. `scene_transition`

| 参数 | 类型 | 说明 |
|------|------|------|
| `crossfade_seconds` | number | 镜尾淡出与**第二镜起**片头淡入的 xfade 时长；首镜不切片头淡入。旧名 `animation.fade_seconds`。 |
| `inter_scene_gap_seconds` | number | 非尾镜：口播结束后追加的静音，再接下一镜。旧名 `animation.scene_gap_seconds`。 |

---

## 8. `render`

| 参数 | 类型 | 说明 |
|------|------|------|
| `workers` | number | 分镜画面编码并行数。 |
| `cache.enabled` | boolean | 增量渲染缓存开关。 |
| `cache.dir` | string | 缓存目录，默认如 `.render_cache`。 |

---

## 9. `preview`

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否生成侧栏预览图等逻辑。 |
| `image` | string | 静态图路径，作为 poster 来源。 |
| `filename_suffix` | string | 侧栏复制文件名后缀，如 `_poster`。 |
| `embed_in_mp4` | boolean | 是否将同图以 mjpeg `attached_pic` 封进 MP4。 |

---

## 10. `bgm`

### 10.1 根级结构

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否混入全局配乐。 |
| `global` | object | 全局 bed，见下表。 |
| `ducking` | object | 侧链压缩（人声duck BGM），见下表。 |
| `segment_crossfade_sec` | number | 分镜间 BGM 轨 acrossfade 默认时长；`0` 表示关闭该衔接。 |

### 10.2 `bgm.global`

| 参数 | 类型 | 说明 |
|------|------|------|
| `path` | string | 音频文件路径。 |
| `gain_db` | number |  bed 音量（dB，越大越响）。 |
| `boost_db` | number | 叠加到 `gain_db` 上的微调（同义 `gain_boost_db`）。 |
| `loop` | boolean | 是否循环铺轨。 |
| `fade_in_sec` | number | 全片 bed 淡入。 |
| `fade_out_sec` | number | 全片 bed 淡出。 |

### 10.3 `bgm.ducking`（FFmpeg sidechaincompress）

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否启用人声侧链压 BGM。 |
| `threshold` | number | 阈值。 |
| `ratio` | number | 压缩比。 |
| `attack_ms` | number | 启动时间。 |
| `release_ms` | number | 释放时间。 |
| `makeup` | number | Makeup 增益。 |
| `knee` | number | 膝部宽度。 |

分镜可写 `scenes[].bgm_segment` 仅替换本镜 bed（§10、§21.7；细节见 `pipeline_07_render_video.py` 文档串）。

---

## 11. `background`

全片底板层：`enabled` 为 `true` 时参与合成。某分镜**无主轨图片/视频**（或仅靠 `default_assets` 的 `mute_video`、`motion` 等）时，整镜画面以 **`color` + 可选 `media`** 铺满；**intro hold** 铺底与主分镜合成使用同一套逻辑（色底 / 静图循环 / 视频循环 + 裁切）。

| 参数 | 类型 | 说明 |
|------|------|------|
| `enabled` | boolean | 是否启用全片底板层。 |
| `color` | string | 无 `media` 时整镜为该纯色；与 `media` 同时配置时以 **`media` 铺满画布**（`color` 可保留为文档备忘，常见深底 `#081018`）。 |
| `media` | string | **推荐**。相对 `video-work/` 的**底图或底视频**路径。静图（含 GIF）：`-loop 1` 铺满本分镜时长；视频：若素材时长 **短于** 分镜时长，使用 **`-stream_loop -1`** 循环后再与前景叠加，输出侧用 `-t` 截到镜长。铺满方式：按画布 **scale（`force_original_aspect_ratio=increase`）+ 居中 crop**，与旧版仅底图时一致。 |
| `media_playback_speed` | number | 可选，默认 `1.0`。**仅当 `media` 为视频**时生效：相对正常播放的倍速（如 `2.0` 约为二倍速、`0.5` 约为半速）。实现为 FFmpeg `setpts`；有效范围约 `0.05`～`20`（流水线会钳制）。**纯色底或静图底忽略**。同义键名 **`playback_speed`**。 |
| `image` / `image_path` | string | **兼容旧配置**，语义与 `media` 相同，仍可读；新稿请只写 `media`。 |
| `foreground_fit` | string | 前景相对底板的填充模式，默认 `cover`（分镜可再写 `fit_mode` 覆盖，见 §15）。 |
| `foreground_scale` | number | 前景额外缩放系数，默认 `1.0`。 |

**格式限制**：不支持 **SVG**（需先导出为 PNG/JPG 等）；扩展名须在流水线允许的**图片或视频**集合内（与主轨素材一致：如 PNG/JPG/JPEG/WEBP/GIF/BMP；MP4/MOV/M4V/AVI/MKV/WEBM）。

主轨无素材或 `default_assets` 未提供 `image`/`video` 时，整镜画面可退化为该底板（`default_assets` 中的 `mute_video`、`motion` 等仍参与逻辑时，画面也可能以底板为主）。

---

## 12. `default_assets`

分镜**未**提供主素材（无 `assets.image` / `assets.video` 等）时，与 `scenes[].assets` 合并，**分镜字段覆盖根级**。

| 参数 | 类型 | 说明 |
|------|------|------|
| `image` | string | 可选；兜底主轨静图。 |
| `video` | string | 可选；兜底主轨视频。 |
| `mute_video` | boolean | 主轨及 broll 中视频是否静音；`false` 时抽素材音轨与口播混音（多段 fade 时有限制，见流水线说明）。 |
| `motion` | string | 主轨动效：`pan` 为 Ken Burns 类平移；`static` / `none` / `still` 为无动画居中裁切。 |

---

## 13. `hotwords_defaults`

根级默认会被合并进各分镜的 `hotwords_defaults`（分镜可覆盖）。与每条 `hotwords[]` 条目再**浅合并**，**条目内字段优先**。

### 13.1 时间轴与布局

| 参数 | 类型 | 说明 |
|------|------|------|
| `timing_mode` | string | `spoken_text`：按口播稿中词出现时刻对齐；`array_order` / `list_order` / `script_order`：按 `hotwords[]` 数组顺序在正文时间窗内顺排。 |
| `layout` | string | 如 `left_stack_center`（左右列纸条）、`bottom_stack_center`（底部横向居中条带；总宽超过「画布宽 × `bottom_stack_max_width_fraction`」时从最左淘汰旧条，逻辑同左列限高）、`spider_web`（同义 `ripple`/`spiral`，中心外扩）。 |
| `media_placement` | string | `center`（默认，画中）或 `left_stack`（左列小图）。 |

### 13.2 底部横条 `bottom_stack_center` 专用

| 参数 | 类型 | 说明 |
|------|------|------|
| `bottom_stack_margin_px` | number | 条带距底边像素（相对 720p 高度基准缩放）。 |
| `bottom_stack_max_width_fraction` | number | 与画布宽度相乘得条带最大总宽比例（模版默认约 `0.75`）。 |
| `bottom_stack_width_cap_enabled` | boolean | 超宽时从最左淘汰（默认同左列 `left_stack_height_cap` 行为）。 |

### 13.3 左列纸条 `left_stack_center` 专用

| 参数 | 类型 | 说明 |
|------|------|------|
| `left_stack_margin_px` | number | 左右边距（相对 720p 高度基准缩放）。 |
| `left_stack_v_margin_px` | number | 列垂直可用区上下留白。 |
| `stack_gap_px` | number | 条间距。 |
| `stack_vertical_transition_sec` | number | 整列垂直重居中过渡时长（秒）。 |
| `left_stack_height_cap_enabled` | boolean | 口播时间线上左列堆叠总高超过阈值时从顶淘汰旧条（默认 `true`）。 |
| `left_stack_max_height_fraction` | number | 与画布高度相乘得左列最大堆叠高度比例（默认约 `0.75`）。 |

### 13.4 视觉与纸条样式

| 参数 | 类型 | 说明 |
|------|------|------|
| `font_size` | number | 基础字号。 |
| `uniform_font_size` | number | 与 `font_size` 在 `left_stack_center` 下统一字号。 |
| `paper_slip` | boolean | 彩色纸条底 + 字影等（同义 `box_style: paper_slip`）。 |
| `paper_fill_alpha` | number | 纸条底色不透明度 `0～1`。 |
| `ink_color` | string | 文字颜色，如 `#FFFFFF`。 |
| `emphasis_scale` | number | 烧录字幕热词相对本行字号的倍数，默认 **1.1**（见 §17.1）。 |
| `emphasis_boost_px` | number | 按比例后再加的像素，见 §17.1。 |
| `ink_progress` | bool / string | 仅**无 media**、走烧录字幕高亮时：KTV 逐字/渐变染色，见 §17.1。 |
| `ink_progress_duration_sec` | number | 染色扫过时长上限（秒），见 §17.1。 |
| `paper_rotation_deg_max` | number | 配置占位（常见实现不做文字旋转）。 |
| `randomize_visual` | boolean | `true` 时对字号/颜色等做**确定性**伪随机（同配置可复现）。 |
| `random_font_size_min` / `random_font_size_max` | number | 随机字号范围（非左列统一字号模式时）。 |
| `random_palette` | string[] | 随机配色表（十六进制颜色字符串数组）。 |

### 13.5 入场与显示时长

| 参数 | 类型 | 说明 |
|------|------|------|
| `enter_preset` | string | 如 `paste`（贴附）、`fade_up`、`pop_in` 等。 |
| `enter_duration_sec` | number | 入场动画时长。 |
| `duration_sec` | number | 默认可见时长（条目可覆盖）。 |

### 13.6 画中媒体（`media` / `media_group`）

| 参数 | 类型 | 说明 |
|------|------|------|
| `media_fill_canvas` | boolean | `true`：画中媒体铺满画布且先于左列纸条，且不叠默认点击 `sfx`；`false`：小框居中，可播默认点击音。 |
| `hotword_center_media_max_w_px` / `hotword_center_media_max_h_px` | number | 小框最大外接框（相对 720p 缩放）；单条可用 `center_media_max_w_px` / `center_media_max_h_px` 覆盖。 |
| `media_debug_frame` | boolean | `true` 时为画中媒体画白描边便于对齐（成片前建议关掉）。 |
| `clear_center_media_timeline_exit_pendulum` | boolean | 画中媒体被互斥截断退场时是否做摆动+下落 overlay（默认 `true`）。 |
| `media_group_gap_px` | number | `media_group` 格间间隙。 |
| `media_group_stagger_sec` | number | 错开入场间隔。 |
| `media_group_enter_duration_sec` | number | 入场时长。 |
| `media_group_entry_slide_strength` | number | 滑入强度（`0～0.62` 量级，见模版注释）。 |
| `media_group_entry_anim_enabled` | boolean | `false` 时多格回退为 hstack 等旧行为。 |

### 13.7 音效（默认点击与截断退场）

| 参数 | 类型 | 说明 |
|------|------|------|
| `sfx` | string | 热词出现时的短音效路径（相对项目根，或经 `audio_fx` 音效库解析）；**所指文件须存在**，否则管线在 stderr 打出警告并**跳过**该条音效。 |
| `sfx_gain_db` | number | 音效增益（dB）。 |
| `sfx_max_duration_sec` | number | 单次音效上限时长。 |
| `clear_timeline_exit_sfx` | string | 下游画中媒体导致时间线截断退场时，在退场窗起点叠的短音效；空则静音。 |
| `clear_timeline_exit_sfx_gain_db` | number | 上述音效增益。 |
| `clear_timeline_exit_sfx_max_duration_sec` | number | 上述音效最长播放时间。 |

单条 `hotwords[]` 可写同名键覆盖 `hotwords_defaults`。

更多键（`restrict_to_body_after_title`、`clear_text_when_follow_media`、`persist_until_scene_end` 等）见 `pipeline_07_render_video.py` 文档串与源码注释。

---

## 14. `scene_title_defaults`

与 `scenes[].scene_title` 浅合并，**分镜覆盖根级**。模版中通常根级写全默认，各镜只写 `text`。

| 参数 | 类型 | 说明 |
|------|------|------|
| `speak_before_body` | boolean | `true` 时先 TTS 读标题文案，再静音，再读正文 `text`。 |
| `hold_assets_until_body` | boolean | `true` 时标题段只铺全局 `background`，不展示本镜 `assets` 主轨与 broll。 |
| `pause_after_title_sec` | number | 标题口播与正文之间的静音（有效范围通常 clamp 在约 `0.5～3s`）。 |
| `pause_before_body_extra_sec` | number | 在 `pause_after_title` 之后再追加的静音（秒）。 |
| `typewriter` | boolean | 是否用 ASS 打字机效果显示标题。 |
| `typewriter_anim_fraction` | number | 打字机动画占时间窗比例。 |
| `typewriter_step_sec` | number | 字间间隔（秒）。 |
| `typewriter_center` | boolean | 是否水平垂直居中打字。 |
| `start` / `end` | number | 叠字时间窗（秒，相对本镜 `t=0`）；`speak_before_body` 时 `end` 可能被裁到真实标题 TTS 时长内。 |
| `font_size` | number | 标题字号。 |
| `font_color` | string | 标题颜色。 |
| `border_w` | number | 描边宽度。 |
| `box` | boolean | 是否带背景框。 |
| `sfx_typewriter_boost_db` | number | 打字机模式下音效增益加成。 |
| `sfx` | string | 标题段短音效（非打字机时可循环等，见 notes §0d）。 |
| `sfx_start_sec` | number | 音效起点（秒）。 |
| `sfx_gain_db` | number | 音效音量（dB）。 |

---

## 15. `scenes[]` 分镜级参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `text` | string | 口播正文；默认兼字幕与 TTS。 |
| `tts_text` | string | 可选；仅用于朗读，字幕仍以 `text` 为准（未在模版示例中展开）。 |
| `audio` | string | 可选；预录旁白，存在则本镜不做 TTS（未在模版示例中展开）。 |
| `scene_title` | object | 本分镜标题叠字；字段与 `scene_title_defaults` 相同，通常只写 `text`，需要时覆写 `font_size` 等。 |
| `assets` | object | 本镜画面素材，见 §16。 |
| `hotwords` | array | 热词条目列表，见 §17。 |
| `hotwords_defaults` | object | 本分镜热词默认（与根级浅合并，本分镜覆盖根级）。 |
| `gap_after_sec` | number | 本镜口播结束后的静音：再接**下一镜**，或再接本镜有效的 `bridge_after` 过渡素材（最后一镜仅在后一种情况下使用本字段；无过渡时管线通常为 0）。覆盖全局 `scene_transition.inter_scene_gap_seconds` 的语义层（实际优先级以流水线为准）。 |
| `render_break` | boolean | `true` 时成片只保留从首镜到**本镜（含）**，其后分镜丢弃；多镜标记时取**最先出现**的分镜。 |
| `render_continue` | boolean | `true` 时**跳过本镜**（不参与 T2A/成片）；须至少一镜未标记。勿与 `render_break` 误用导致成片为空。 |
| `tts_overrides` | object | 与根级 `tts` 浅合并，如 `speed_factor`、`fragment_interval`。 |
| `fit_mode` | string | 本镜前景相对根级 `background` 的填充模式（如 `contain`，模版中为注释示例）。 |
| `foreground_scale` | number | 前景额外缩放（注释示例）。 |
| `emotion_tag` / `emotion_intensity` | string | 配合根级 `audio_fx` 的情绪短音效（模版中为注释）。 |
| `bridge_after` | object | 写在**哪一镜**即在该**镜片尾**（口播与主画面结束后）插入过渡视频；**最后一镜也可写**，过渡接在全片末尾。详见 §21.4。 |
| `bgm_segment` | object | 仅本镜替换 bed（模版未展开）。 |

---

## 16. `scenes[].assets`

| 参数 | 类型 | 说明 |
|------|------|------|
| `image` / `video` / `primary` / `main` | string | 主轨素材，择一；解析优先级见 `resolve_scene_media_key`。 |
| `broll` | array | 同镜多段素材：字符串路径，或带 `path`、`start_sec`、`duration_sec`、`transition` 等的对象。 |
| `broll[].transition` | string | 相邻素材衔接：`cut`（默认）或 `fade`（xfade，时长受 `scene_transition.crossfade_seconds` 约束）。 |
| `mute_video` | boolean | 见 §12；`broll[]` 单项可单独覆盖。 |
| `motion` | string | 见 §12。 |

`assets` 内 `text` 仅作人类备注，**渲染不读**；口播与字幕用分镜根级 `text`。

---

## 17. `scenes[].hotwords[]` 单条参数

条目分三类典型形态：**文字条**、**画中单条 `media`**、**画中多格 `media_group`**。父级与根级 `hotwords_defaults` 浅合并后解析。

### 17.1 通用文字条

| 参数 | 类型 | 说明 |
|------|------|------|
| `text` | string | 显示文案。 |
| `subtitle_match` | string | 与口播/字幕对齐的匹配串；用于估算出现时刻或兜底对齐。 |
| `duration_sec` | number | 显示时长。 |
| `offset_sec` | number | 相对估算时刻的微调（秒）。 |
| `font_size` / `border_w` / `font_color` 等 | various | 覆盖默认样式。 |
| `emphasis_scale` | number | 仅**烧录字幕**纯文案热词：相对**本行**字幕字号的倍数，与 `font_size` 合并为 `max(显式字号, base×scale+boost)`；不写时管线默认 **1.1**。同义 `subtitle_emphasis_scale`。 |
| `emphasis_boost_px` | number | 按比例放大后再加的像素（≥0）。同义 `subtitle_emphasis_boost_px`。 |
| `sfx` / `sfx_gain_db` / `sfx_max_duration_sec` | various | 覆盖默认音效；`sfx` 路径须能解析到真实文件（见 §13.7）。 |
| `ink_progress` | bool / string | 纯文案烧录字幕：从 **`subtitles.font_color`**（Bridge 行为 **`subtitles.bridge_font_color`**，未写则同主字幕）**过渡到** **`ink_color`**。省略 / `instant` 为整段瞬时变色；`true` / `karaoke` / `step` / `ktv` 为从左到右**逐字**、每字结束时切到目标色；`smooth` / `karaoke_smooth` / `gradient` 为每字内线性质变。同义键 `subtitle_ink_progress`。 |
| `ink_progress_duration_sec` | number | 可选；KTV 染色从左到右扫过的**最长**秒数，默认与本行字幕时长一致（不超过该行）。 |
| `enter_preset` | string | 覆盖入场预设。 |
| `subtitle_match_occurrence` | number | 同一 `subtitle_match` 多次出现时取第几次（见模版注释）。 |

### 17.2 画中单条 `media`

| 参数 | 类型 | 说明 |
|------|------|------|
| `media` | string | 图片或视频路径。 |
| `subtitle_match` | string | 时间窗对齐用。 |
| `media_fill_canvas` | boolean | 是否全幅铺满。 |
| `center_media_max_w_px` / `center_media_max_h_px` | number | 小框最大宽高（相对 720p 缩放）。 |

### 17.3 画中 `media_group`

| 参数 | 类型 | 说明 |
|------|------|------|
| `media_group` | array | 多格对象列表，每项含 `path`、`subtitle_match`（可选）、`center_media_max_w_px` / `center_media_max_h_px` 等。 |
| `subtitle_match` | string | 写在**父级**时：整组同一时间窗 stagger；写在**子项**时：按口播为每格单独解窗（行为见模版内注释）。 |
| `media_fill_canvas` | boolean | 通常为 `false` 使用小框/多格布局。 |

---

## 18. 合并与覆盖规则（摘要）

| 层级 | 规则 |
|------|------|
| `scene_title_defaults` ← `scenes[].scene_title` | 浅合并，分镜覆盖根级。未写分镜 `scene_title` 则不注入标题。 |
| `hotwords_defaults`（根 ← 分镜） | 浅合并，分镜覆盖根级。 |
| `hotwords_defaults` ← `hotwords[]` 每条 | 浅合并，**条目优先**。 |
| `default_assets` ← `scenes[].assets` | 分镜未给主素材时合并，分镜覆盖。 |

---

## 19. 延伸阅读

- **实现与全量键**：`scripts/render/pipeline_07_render_video.py` 文件头文档串（预录 `audio`、`subtitle_segments`、`audio_fx`、`bridge_after` 细节等，与本文互补）。
- **热词/滤镜边界**：同上源码与注释；口播风格与画面节奏见 `docs/SHORT_VIDEO_STYLE_RESEARCH.md` 第三节。

---

## 20. 正文内联钩子 `hooks`（`<hook id="…">…</hook>`）

分镜 `text` 中可写 `<hook id="hook_1">钩内可选展示文案</hook>`（`id` 须与配置键一致）。

- **口播与烧录字幕**：整段**去掉**钩子标签及钩内字；TTS 与 `pipeline_06_minimax_tts_render` 同步使用去钩稿。
- **热词**：`timing_mode=spoken_text` 等仅匹配**去钩后**正文。
- **叠层**：在热词之后叠 `drawtext` / 图 / 视频；时间窗按正文声部内字数比例钉在本镜时间轴上（**不**拉长单镜口播总时长）。根级 `hooks_defaults` 与分镜 `hooks` 浅合并（分镜覆盖），键为钩子 id。单钩可写 `text`（叠层文案，缺省可用钩内字）、`image` / `img`、`video` / `path`、`duration_sec`（叠层窗口时长；有视频素材时亦可与 `ffprobe` 时长等配合）。图/视频会对齐主时间轴（`setpts`），避免叠层从滤镜 t=0 起播、到显示窗口时已错帧或像「不播放」。
- **口播小窗 `narration_pip`**：`position` 仅为 **`left`** / **`center`** / **`right`**（默认 `left`）。`left` / `right` 为上沿区域（默认距顶 `margin_top_px` 60、距左/右各 `margin_left_px` / `margin_right_px` 22）；`center` 为**水平居中**，距顶仍用 `margin_top_px`（默认 60）。旧写法 `top_left`、`top_right`、四角名读入时会映射到左/右/中（详见 `pipeline_07_render_video.py` 中 `_canonical_narration_pip_position`）。Web Studio 不提供边距表单；需在 JSON 手写 `margin_px` / `margin_*_px` 才会覆盖管线内置默认。

实现：`scripts/common/hook_markers.py`，`build_hook_overlay_plan` / `append_scene_hooks_to_visual_bundle`（`pipeline_07_render_video.py`）。

---

## 21. 附录（原独立长文归档条目）

### 21.1 冒烟配置

`scene/_tts_text_smoke.json`、`scene/_bridge_smoke.json` 须由 `python3 scripts/smoke/pipeline_08_generate_smoke_configs.py` 从模板派生（完整根键 + 仅覆盖分镜与输出路径），勿手写精简版以免与模板脱节。

### 21.2 兼容键名

| 新/推荐 | 旧名（仍可读） |
|---------|----------------|
| `background.media` | `background.image`、`background.image_path` |
| `scene_title` | `overlay_text` |
| `scene_title_defaults` | `overlay_text_defaults` |
| `scene_transition.crossfade_seconds` | `animation.fade_seconds` |
| `scene_transition.inter_scene_gap_seconds` | `animation.scene_gap_seconds` |
| `hooks.*.narration_pip.position`「四角」旧值 | 成片规范为 `left` / `center` / `right`（见 `_canonical_narration_pip_position`） |

### 21.3 `preview` 与 macOS 访达

根级 `preview`：侧栏 `{stem}{filename_suffix}` 复制；`embed_in_mp4` 为 mjpeg `attached_pic`。访达图标缩略图**多数仍从主视频轨采样**，不一定等于 poster；首帧偏暗时可从画面上调亮首镜或缩短片头淡入。

### 21.4 `scenes[].bridge_after`（该镜片尾过渡）

写在**哪一镜**就在**该镜**口播与主画面段结束后接一段过渡视频，再进入下一镜；**最后一镜**也可配置，过渡接在**全片末尾**（其后无分镜）。`pipeline_06_minimax_tts_render.py` 对任意分镜（含最后一镜）上 `bridge_after` 的口播文案均可 T2A，并写入 `_pipeline_bridge_tts_mp3`。

| 子键 | 说明 |
|------|------|
| `video` / `path` | 素材路径（相对 `video-work`），必填且文件须存在。 |
| `use_video_audio` | 默认 `true` 抽素材音轨；`false` 则过渡段不叠素材音（若仅有 TTS 仍可播口播）。 |
| `mix_tts_with_video_audio` | 默认 `true`：当同时存在 `pipeline_06` 写的 `_pipeline_bridge_tts_mp3` 且素材有音轨时，**复刻口播与素材原声 amix 同播**。设 `false` 则仅保留复刻口播（旧行为）。 |
| `mix_tts_gain_db` | 叠播时复刻口播增益（分贝），默认 **+9**（仍可按素材响度再调大，如 `12`）。 |
| `mix_video_gain_db` | 叠播时素材音增益（分贝），默认 **-3**（略压低 bed，突出口播）。 |
| `max_duration_sec` | 截断时长（最短约 0.12s）。 |
| `source_start_sec` | 素材内偏移起剪。 |
| `fade_seconds` / `fit_mode` / `foreground_scale` | 与主分镜类似。`fit_mode`：`cover` 裁切铺满（默认）、`contain` 完整可见可留黑边、`stretch` 或 `fill` **拉伸**至画布（不保留宽高比、无裁切放大）。 |
| `motion` | 可选，默认 `static`；过渡段不宜用主轨式 `pan`。 |
| `subtitle` / `text` / `scene_title.text` | 过渡段整段烧录字幕（须手写；无 ASR）。优先级：`subtitle` > `text` > `scene_title.text`。填写任一口播时，`pipeline_06_minimax_tts_render.py` 会额外 T2A，并写入 `_pipeline_bridge_tts_mp3`；成片在有素材音且 `mix_tts_with_video_audio` 为 true（默认）时 **amix 叠播** 复刻与素材；无 TTS 文件时仍按 `use_video_audio` 抽轨。仅跑 `pipeline_07` 无 TTS 时回退抽轨/静音。 |

成片 concat 顺序：分镜 N（含 `gap_after_sec` 等）→ 过渡 → 分镜 N+1；若 N 为最后一镜，则为分镜 N → 过渡 → 结束。全局字幕时间线会加上过渡编码时长。`pause_after_sec` 在最后一镜时表示过渡核心画面结束后的黑场/静音，仍接在全片末尾。过渡段 BGM 与**当前分镜**的 `bgm_segment`/全局 bed 连续。专项冒烟由 `pipeline_08` 派生 `scene/_bridge_smoke.json`。

### 21.5 `scene_title` 标题段音效（补充）

与 §14 基础字段配合；实现见 `pipeline_07_render_video.py` 中 `append_overlay_text_vf`、`parse_scene_title_sfx_events` 等。

**打字机**（`typewriter: true`）：逐字触发 `sfx`，**忽略** `sfx_loop` / `sfx_atempo`；单次时长约 `min(素材时长, 步长×0.92)`。

**非打字机**时标题段音效：

| 字段 | 说明 |
|------|------|
| `sfx` / `sfx_path` / `audio` | 短音效路径。 |
| `sfx_loop` / `loop_sfx` | `true` 时在标题口播时长内循环叠入，读完即停。 |
| `sfx_start_sec` / `t_sec` / `sfx_at` | 起点秒；循环时默认 `0` 对齐标题口播起点。 |
| `sfx_gain_db` | 音量（dB）。 |
| `sfx_atempo` / `sfx_speed` / `atempo` | 叠入前变速（`>1` 更快）。 |
| `sfx_max_duration_sec` | 非循环时单次最长。 |

标题口播真实时长优先取与 `scenes[].audio` **同目录**的 `*_title.mp3`（ffprobe），用于截断循环 SFX。改叠字/音效后若开 `render.cache`，建议 `--no-cache` 避免旧时间线。完整实验见 `scene/test_hotwords_video.json5`。

### 21.6 策划用元数据（渲染器忽略）

根配置中的 `broadcast_structure` 大块 JSON、以及仅作「字段说明归档」的 schema 片段：**当前 `pipeline_07_render_video` 不读取**，可删可留，供人与 Agent 对齐版式用。

### 21.7 BGM 备注

- 可无 `bgm.global.path`，只要至少一镜写了 `bgm_segment.path`。
- `bed_gain_when_voice_db` 等为历史占位，渲染器不读取；ducking 以 `bgm.ducking` 为准。
