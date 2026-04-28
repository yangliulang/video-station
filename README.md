# 视频生成流程说明

本目录用于管理“研究报告 -> 素材整理 -> 分镜配置 -> 自动生成视频”的完整流程。

后续无论是人工操作，还是交给 agent 执行，都建议严格按照下面的目录规范和步骤来进行。

### 流水线入口（命名与职责）

| 文件 | 阶段 | 职责 |
|------|------|------|
| `scene/pipeline_scene_template.json5` | 模板 | `scene/` 下**唯一**分镜配置模板（JSON5，可写注释）；只作拷贝源，不填具体报告正文。字段说明见 `docs/pipeline_scene_template.usage.md`。依赖 `pip install json5`。 |
| `scene/_tmp_bgm_smoke.json` | 示例配置 | BGM/分镜冒烟测试用；运行：`python3 scripts/render/pipeline_07_render_video.py scene/_tmp_bgm_smoke.json`。 |
| `scripts/smoke/pipeline_08_generate_smoke_configs.py` | 冒烟派生 | 从 `pipeline_scene_template.json5` **完整结构**生成 `scene/_tts_text_smoke.json`、`scene/_bridge_smoke.json`；模板更新后请先运行再提交。 |
| `scripts/topic/pipeline_04_scaffold_topic.py` | 起盘 | 从模板生成 `material/日期_主题/`、主题内 `config_scenes.json`、分镜草稿与素材占位（可选维基图）。 |
| `scripts/render/pipeline_07_render_video.py` | 渲染 | 读取**主题** `material/日期_主题/config_scenes.json`，合成 TTS、画面、字幕与成片。 |

主题目录里的配置文件仍固定名为 `config_scenes.json`，便于与模板区分。

**`scripts/` 目录结构（按功能分子文件夹；数字前缀仍表示推荐顺序）**：

| 路径 | 说明 |
|------|------|
| `scripts/render_from_template.py` | 入口：模版 → MiniMax 复刻 + T2A + 成片（封装 `minimax/pipeline_06_…`） |
| `scripts/common/` | `load_json_config.py`、路径辅助等共享代码 |
| `scripts/library/` | `pipeline_01`～`03` Mixkit 音效库下载与整理 |
| `scripts/topic/` | `pipeline_04_scaffold_topic.py` 起盘 |
| `scripts/minimax/` | `pipeline_05` / `06`、`minimax_voice_cache.py` |
| `scripts/render/` | `pipeline_07_render_video.py`、`render_cache.py` |
| `scripts/smoke/` | `pipeline_08_generate_smoke_configs.py` |

| 脚本 | 顺序 |
|------|------|
| `scripts/library/pipeline_01_library_mixkit_download.py` | 可选：音效/音乐库离线下载 |
| `scripts/library/pipeline_02_library_mixkit_classify.py` | 可选：Mixkit 入库到 `audio/<tag>/` |
| `scripts/library/pipeline_03_library_mixkit_organize.py` | 可选：下载文件重命名与 manifest |
| `scripts/topic/pipeline_04_scaffold_topic.py` | 起盘：主题目录与 `config_scenes.json` |
| `scripts/minimax/pipeline_05_minimax_voice.py` | MiniMax 复刻/T2A CLI 与库函数 |
| `scripts/minimax/pipeline_06_minimax_tts_render.py` | MiniMax 分镜口播 + 调用成片渲染 |
| `scripts/render/pipeline_07_render_video.py` | 成片渲染（FFmpeg 合成） |
| `scripts/smoke/pipeline_08_generate_smoke_configs.py` | 从模板派生冒烟配置（开发/CI） |

**Python 依赖**：读取 `pipeline_scene_template.json5` 需安装 `json5`（`pip install -r requirements.txt` 或 `pip install json5`）。渲染/起盘脚本从 `scripts/common/` 导入 `load_json_config`。

## 流程升级：分规则文档

以下文档把「文本拆分 → 素材下载 → 预检成片」写成可执行规则，**Agent 应优先阅读**：

| 文档 | 内容 |
|------|------|
| [docs/pipeline_scene_template.usage.md](docs/pipeline_scene_template.usage.md) | 根模板 JSON5 全参数表、合并规则、`background.media`、`bridge_after`（写在哪镜即该镜片尾，**含最后一镜**）/ `scene_title` 附录 |
| [docs/TEXT_SPLITTING_RULES.md](docs/TEXT_SPLITTING_RULES.md) | 文本清洗、按自然段分镜、长段拆分、过短合并 |
| [docs/MATERIAL_DOWNLOAD_RULES.md](docs/MATERIAL_DOWNLOAD_RULES.md) | 关键词提取、网络素材下载、`sources.md` 模板、回退策略 |
| [docs/PREFLIGHT_CHECKS.md](docs/PREFLIGHT_CHECKS.md) | 执行 `scripts/render/pipeline_07_render_video.py` 前预检、成片后校验清单 |
| [docs/EMOTION_TAGS_AND_SFX.md](docs/EMOTION_TAGS_AND_SFX.md) | 场景情绪标签与短音效映射（`audio_fx`，可选） |
| [docs/SHORT_VIDEO_STYLE_RESEARCH.md](docs/SHORT_VIDEO_STYLE_RESEARCH.md) | 短视频风格升级调研：语义→音效、素材管线、FFmpeg 能力、TTS 情绪与实现优先级 |
| [voices/README.md](voices/README.md) | 自然口播：Edge TTS 安装、`tts.engine: edge_tts`、音色与语速配置 |

推荐顺序：**先文本与分镜草稿 → 再关键词与素材 → 预检通过 → 再跑脚本**。

## 当前成片标准

后续默认按以下标准执行，除非用户明确提出其它要求：

- **Talking-head / 知识口播**：默认由 Agent 先将报告改写成 `spoken_script.md`（见 `docs/TALKING_HEAD_STYLE_RULES.md` 第十一节），再经 `scripts/topic/pipeline_04_scaffold_topic.py --spoken-file` 写入 `scenes[].text`；**不**把「未改写的报告正文」当作默认口播。
- **用户明确要求保留报告原文**：使用 `scripts/topic/pipeline_04_scaffold_topic.py --style verbatim`，此时 `scenes[].text` 与报告分段一致，**不得**擅自润色、删字、改写。
- 成片默认使用 **手机竖屏**：`1080x1920`
- 成片默认使用 **60fps**
- 字幕默认使用 **单行联动口播字幕**，不使用整段横向滚动字幕
- 字幕允许为了跟读效果做**短句拆分**；拆分仅用于字幕显示层，**不得改变**各 scene 配置的口播正文（`scenes[].text`）所依据的稿本含义；verbatim 模式下口播正文即原文
- 素材切换应带**明显但不过度的动感**，至少包含方向性平移、轻微推拉或淡入淡出中的一种

## 一、目录规范

### 1. 素材目录

研究报告相关素材统一放在：

`video-work/material/日期_主题/`

例如：

`video-work/material/2026-04-03_global-crypto-hotspots/`

这个目录下建议包含：

- 各类图片、视频、logo、背景素材
- `sources.md`：素材来源说明
- `config_scenes.json`：该主题对应的分镜配置备份

### 2. 输出目录

生成结果统一放在：

`video-work/output/日期_主题/`

例如：

`video-work/output/2026-04-03_global-crypto-hotspots/`

这个目录下通常会包含：

- 最终视频文件 `.mp4`
- 对应字幕文件 `.srt`
- 一份执行时使用的 `config_scenes.json`
- `_scenes_work/`：中间产物目录，便于排查问题

## 二、配置文件规则

根模板文件使用：

`video-work/scene/pipeline_scene_template.json5`

其中最重要的字段有两个：

### 1. `output_name`

必须写成“主题子目录/文件名”的形式，例如：

```json
"output_name": "2026-04-03_global-crypto-hotspots/global_crypto_hotspots_2026-04-03.mp4"
```

这样脚本会自动把结果输出到对应主题文件夹中。

### 2. `scenes`

每个场景包含：

- `text`：该段旁白/字幕文案
- `video`：该段使用的素材路径

素材路径统一使用相对路径，并指向 `material/日期_主题/` 下的文件，例如：

```json
{
  "text": "第一条主线是监管明确化。",
  "video": "material/2026-04-03_global-crypto-hotspots/01_regulation/sec_seal.png"
}
```

### 3. 推荐的画布、字幕与动画配置

如无特殊说明，推荐在 `config_scenes.json` 中保留：

```json
"canvas": {
  "width": 1080,
  "height": 1920,
  "fps": 60
},
"subtitles": {
  "font_name": "PingFang SC",
  "font_size": 52,
  "margin_v": 180
},
"animation": {
  "fade_seconds": 0.5
}
```

## 三、标准执行步骤

### 第 1 步：准备研究报告

先完成研究报告内容，明确主题、日期和视频结构。

### 第 2 步：下载素材

把与研究报告相关的素材放进：

`video-work/material/日期_主题/`

建议按子主题继续分目录，例如：

- `01_regulation`
- `02_market_etf`
- `03_stablecoin_payments`

### 第 3 步：读取根模板并新建主题配置

`scene/pipeline_scene_template.json5` 只作为模板读取，不直接填入具体报告内容。

实际执行配置应新建到：

`video-work/material/日期_主题/config_scenes.json`

需要确认：

- 根模板未被业务内容覆盖
- 主题配置的 `output_name` 是否指向正确主题目录
- `scenes` 数量是否根据内容合理增减，而不是机械固定
- `scenes` 中每段文案是否匹配对应素材
- 素材路径是否都存在
- 画布是否为 `1080x1920`
- 帧率是否为 `60fps`

### 第 4 步：自动起盘小流程

**推荐（talking-head）**：先把报告改写成口播稿 `spoken_script.md`（Agent + `docs/TALKING_HEAD_STYLE_RULES.md` 第十一节），再起盘：

```bash
python3 scripts/topic/pipeline_04_scaffold_topic.py \
  --date 2026-04-03 \
  --spoken-file /path/to/spoken_script.md \
  --report-file /path/to/report.txt \
  --render
```

这个脚本会自动完成：

- 读取根模板 `scene/pipeline_scene_template.json5`
- 新建 `material/日期_主题/`
- 备份 `report.txt`（原始报告），并以口播稿为**唯一**拆 scene 依据
- 写入规范化 `spoken_script.md`（由口播段落生成，与 `### Scene` 块一致）
- 自动生成 `scene_draft.md`、`sources.md`
- 自动生成封面图和每个 scene 的占位标题卡
- 默认优先尝试为每个 scene 抓取公共素材图，失败则自动回退到标题卡
- 自动写入 `material/日期_主题/config_scenes.json`
- 如带 `--render`，会继续运行新建的主题配置

若暂无单独口播文件、仅传报告且要**原文口播**：

```bash
python3 scripts/topic/pipeline_04_scaffold_topic.py \
  --date 2026-04-03 \
  --report-text "研究报告正文..." \
  --style verbatim \
  --render
```

如需只用标题卡，不尝试公共素材，可加 `--materials cards`。

**兼容说明**：`--style heuristic`（或已弃用的 `conversational`）会启用旧版规则替换口语化，易带特定报告结构偏见，**新主题请勿默认使用**。

### 第 5 步：备份主题配置

主题配置默认直接生成在：

`video-work/material/日期_主题/config_scenes.json`

这样后续复盘、复用或交给 agent 接手时更方便。

### 第 6 步：执行生成脚本

进入 `video-work/` 目录后执行：

```bash
python3 scripts/render/pipeline_07_render_video.py material/日期_主题/config_scenes.json
```

### 第 7 步：检查输出结果

生成完成后，到：

`video-work/output/日期_主题/`

检查以下文件：

- 最终视频 `.mp4`
- 字幕文件 `.srt`
- 配置文件 `config_scenes.json`
- 确认字幕为**单行联动口播**，不是整段滚动
- 确认画面为**竖屏**
- 确认切入动画有基本动感，不是全片静止硬切

如需排查问题，可查看：

`video-work/output/日期_主题/_scenes_work/`

## 四、脚本当前能力

当前 `scripts/render/pipeline_07_render_video.py` 支持：

- 每段文案单独生成旁白：未写 `tts.engine` 时默认 **Microsoft Edge TTS**（`edge_tts`，见 [voices/README.md](voices/README.md)）；显式 `say` 时用 macOS `say`；`edge_tts` 失败时回退 `say`
- 可选 `scenes[].tts_overrides`：与根级 `tts` 浅合并后再合成该段旁白（便于分镜级语速、参考音频、采样参数等），详见 [docs/SHORT_VIDEO_STYLE_RESEARCH.md](docs/SHORT_VIDEO_STYLE_RESEARCH.md) 第四节
- 可选 `scenes[].scene_title`：分镜叠字（金句 `drawtext` 或标题打字机 ASS、标题先读、循环 SFX 等），详见 [docs/SHORT_VIDEO_STYLE_RESEARCH.md](docs/SHORT_VIDEO_STYLE_RESEARCH.md) 第三节与 [docs/pipeline_scene_template.usage.md](docs/pipeline_scene_template.usage.md) §14、§21.5（旧键 `overlay_text` 仍兼容）
- 也可为某 scene 提供 `audio` 字段指向已录制旁白，跳过 TTS
- 可选 `audio_fx`：按 `scenes[].emotion_tag`（或关键词回退）从 `audio_fx/library_dir` 混入短 SFX，详见 [docs/EMOTION_TAGS_AND_SFX.md](docs/EMOTION_TAGS_AND_SFX.md)（默认关闭）
- 每段素材按旁白时长自动裁切或静态铺满
- 图片素材直接转成对应时长的视频片段
- 自动拼接全部场景
- 自动生成字幕文件
- 竖屏 `1080x1920` 输出
- `60fps` 输出
- 单行逐字联动字幕
- 素材平移/推拉/淡入淡出动效
- 自动将输出放入对应主题目录

当前 `scripts/topic/pipeline_04_scaffold_topic.py` 支持：

- 只读取根模板 `scene/pipeline_scene_template.json5`
- **`--spoken-file`**：读取 Agent 口播稿并拆 scene（推荐）
- 根据研究报告正文自动创建主题目录（`--style verbatim` 直拆原文；`--style heuristic` 为旧版规则口语化）
- 自动生成主题分镜 JSON
- 根据正文长度自动增减 scene 数量
- 自动生成封面图和每个 scene 的占位卡片
- 默认优先尝试补公共素材图，失败自动回退标题卡
- 自动写入 `spoken_script.md`、`scene_draft.md`、`sources.md`、`report.txt`
- 可选直接触发渲染

## 五、推荐给 Agent 的执行要求

后续如果交给 agent 自动执行，建议要求它遵守以下规范：

1. 先读取根模板 `scene/pipeline_scene_template.json5`（路径相对 `video-work/`）
2. 不要把报告内容直接写回根模板；若启用情绪音效（`audio_fx.enabled`），遵守 [`docs/EMOTION_TAGS_AND_SFX.md`](docs/EMOTION_TAGS_AND_SFX.md) 并预检音效路径与许可
3. 在 `video-work/material/日期_主题/` 下新建主题配置
4. `scenes` 数量可以根据内容自由增减
5. 执行 `python3 scripts/render/pipeline_07_render_video.py material/日期_主题/config_scenes.json`
6. 确认输出文件出现在 `video-work/output/日期_主题/`
7. 不要把最终视频直接输出到 `output/` 根目录
8. 不要把无关测试素材混入当前主题目录
9. 字幕默认做单行联动，不使用滚动整段字幕
10. 默认使用 `1080x1920`、`60fps`

## 六、补充建议

- 图片素材优先使用 `png`、`jpg`
- 不要使用 `svg` 等脚本/ffmpeg 可能不稳定或不支持的素材格式
- 素材统一优先使用 `png`、`jpg`、`jpeg`、`mp4`
- 每个主题最好保留 `sources.md`，方便追溯素材来源
- 成片确认没问题后，可按需清理 `_scenes_work/` 中间文件
