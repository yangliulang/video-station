# Agent Workflow

本文件用于指导 agent 在 `video-work/` 中完成“研究报告素材整理 + 分镜配置 + 视频生成”任务。

**流水线入口（文件名即阶段）**：根模板 `scene/pipeline_scene_template.json5`（配套说明：`docs/pipeline_scene_template.usage.md`）→ 起盘 `scripts/topic/pipeline_04_scaffold_topic.py` → 渲染 `scripts/render/pipeline_07_render_video.py`（主题侧配置仍为 `material/日期_主题/config_scenes.json`）。

**Remotion Expert 包装（tzfilm-v7）** 已迁移至 sibling 仓库 **`RemationCat/`**（桌面 `RemationCat`）。本仓库只产出 `output/` 与 `scene/*.json5`；剪辑、预设与渲染见 [`docs/REMOTION.md`](docs/REMOTION.md) 与 RemationCat 内 `README.md`、`.cursor/skills/remotion-governance/SKILL.md`。

## 零、必读规则文档（流程升级）

自动化执行前必须遵守的细则见：

1. [docs/TEXT_SPLITTING_RULES.md](docs/TEXT_SPLITTING_RULES.md) — 文本清洗与分镜拆分  
2. [docs/MATERIAL_DOWNLOAD_RULES.md](docs/MATERIAL_DOWNLOAD_RULES.md) — 关键词与素材下载、`sources.md`  
3. [docs/PREFLIGHT_CHECKS.md](docs/PREFLIGHT_CHECKS.md) — 生成前预检与生成后校验  
4. [docs/TALKING_HEAD_STYLE_RULES.md](docs/TALKING_HEAD_STYLE_RULES.md) — 研究报告改口播拆解稿、talking-head 风格规则  
5. [docs/EMOTION_TAGS_AND_SFX.md](docs/EMOTION_TAGS_AND_SFX.md) — 场景情绪标签与短音效映射（可选，`audio_fx.enabled`）
6. [docs/SHORT_VIDEO_STYLE_RESEARCH.md](docs/SHORT_VIDEO_STYLE_RESEARCH.md) — 短视频风格升级调研交付：语义→音效映射、素材结构化检索、FFmpeg 能力边界、TTS 情绪实验与 M1/M2/M3 实现优先级
7. [voices/README.md](voices/README.md) — 旁白 TTS 选择：默认 `gpt_sovits`（用户个人音色）/ 备选 `edge_tts`

标准流水线（talking-head）：**抽取正文 → 由 Agent 按 `docs/TALKING_HEAD_STYLE_RULES.md` 第十一节合同改写成 `spoken_script.md` → `scripts/topic/pipeline_04_scaffold_topic.py --spoken-file` 拆 scene → 写分镜草稿 → 每 scene 提关键词并下载素材 → 填 `sources.md` →（可选）按 `EMOTION_TAGS_AND_SFX.md` 为每 scene 写入 `emotion_tag` 或依赖脚本关键词回退 → 预检通过 → `scripts/render/pipeline_07_render_video.py` → 成片校验**。

**旁白 TTS**：当前根模板默认 `tts.engine: gpt_sovits`，直接指向用户已训练好的个人音色权重；主题配置通常应在此基础上沿用或微调，不要再退回通用音色。当前渲染链路默认走本地直调推理，不依赖 `9880` 服务。只有在训练、试听或需要浏览器界面/WebUI 时，才单独启动 GPT-SoVITS 服务。若用户明确要求通用机器音色、快速试跑或网络音色对比，再切到 `edge_tts`。

**情绪标签与覆盖规则**：优先在主题 `config_scenes.json` 的 `scenes[]` 中写入 `emotion_tag`（及可选 `emotion_intensity`、`sfx_override`）。若未写且 `audio_fx.infer_from_text` 为 `true`，`scripts/render/pipeline_07_render_video.py` 会用内置保守规则推断；若用户在某 scene 写 `"emotion_tag": "none"`，该段不混音效。启用音效需 `audio_fx.enabled: true` 且在 `audio_fx/library_dir` 下提供 `tag_map` 指向的文件（许可自负）。

**分镜级口播参数**：可选 `scenes[].tts_overrides`（对象），与根级 `tts` 浅合并后再合成该 scene 旁白（如 `speed_factor`、`ref_audio_path`、`prompt_text`、`temperature` 等）；预检见 [`docs/PREFLIGHT_CHECKS.md`](docs/PREFLIGHT_CHECKS.md) 1.2 节；背景见 [`docs/SHORT_VIDEO_STYLE_RESEARCH.md`](docs/SHORT_VIDEO_STYLE_RESEARCH.md) 第四节。

**分镜级叠字**：可选 `scenes[].scene_title`（对象），金句为 `drawtext`，标题可打字机 / 先读口播 / 循环 SFX 等；预检见 [`docs/PREFLIGHT_CHECKS.md`](docs/PREFLIGHT_CHECKS.md) 1.3 节；字段与对齐见 [`docs/pipeline_scene_template.usage.md`](docs/pipeline_scene_template.usage.md) §14、§21.5、[`docs/SHORT_VIDEO_STYLE_RESEARCH.md`](docs/SHORT_VIDEO_STYLE_RESEARCH.md) 第三节。（旧键 `overlay_text` 仍兼容。）

若用户要求“更像知识口播/真人讲解/财经拆解视频”，在不要求逐字保留原文的前提下，**必须**先产出 `spoken_script.md`（模型改写），再交给 `scripts/topic/pipeline_04_scaffold_topic.py`；**不要**依赖脚本内置的 `--style heuristic` 规则替换。
当前默认 talking-head 模板以 `scene/pipeline_scene_template.json5` 为准，但它只作为模板读取，不承载任何具体报告内容。实际执行时必须基于它，在对应主题的素材目录下新建主题配置并运行该新配置。

## 当前默认成片标准

若用户未另行指定，agent 应默认按以下标准执行：

1. 若内容是研究报告或热点解读且走 talking-head 风格，默认先由 Agent 改写成 `spoken_script.md`，再经 `scripts/topic/pipeline_04_scaffold_topic.py --spoken-file` 写入 `scenes[].text`
2. 若用户明确要求“保留原文/逐字报告”，使用 `--report-file` + `--style verbatim`，此时口播即原文分段，不先做模型口语化
3. 成片画布默认使用 `1080x1920`
4. 成片默认使用 `60fps`
5. 字幕默认使用单行联动口播样式，不使用整段滚动字幕
6. 素材切入默认加入明显但克制的动效，如平移、轻推拉、淡入淡出
7. talking-head 风格下，字幕显示默认去标点、控制单行宽度，并保留左右安全边距
8. talking-head 风格下，字幕默认使用 `Source Han Sans CN Heavy`、纯白、斜体、大字号、贴底样式
9. talking-head 风格下，默认应同时准备 `00_cover` 片头封面和单独的平台封面图
10. 后续生成的封面图必须先保存到 `material/日期_主题/00_cover/`，再按需复制到 `output/日期_主题/`

## 一、目标

当用户要求根据某个研究报告制作视频时，agent 必须完成以下事项：

1. 为该主题创建规范化素材目录
2. 下载并整理相关素材
3. 读取根目录模板，并先把报告转成口语化口播稿，再在主题素材目录下新建主题分镜 JSON
4. 用新建的主题 JSON 生成视频与字幕
5. 将输出整理到对应主题目录

若用户只提供研究报告正文且要走 **talking-head**：应先用正文生成 `spoken_script.md`（遵守 `TALKING_HEAD_STYLE_RULES.md` 第十一节），再运行：

`python3 scripts/topic/pipeline_04_scaffold_topic.py --date 日期 --spoken-file material/日期_主题/spoken_script.md --report-text "正文..." --render`

（若已将报告存盘，可把 `--report-text` 换成 `--report-file`。）

若用户明确要求 **原文口播**，可直接：

`python3 scripts/topic/pipeline_04_scaffold_topic.py --date 日期 --report-text "正文..." --style verbatim --render`

由脚本完成主题目录、`report.txt`、`spoken_script.md`（与原文分段一致）、分镜 JSON、分镜草稿、来源说明和占位卡片；`--materials auto` 时默认尝试公共图，失败回退标题卡。

## 二、目录命名规则

主题目录统一命名为：

`日期_主题`

例如：

`2026-04-03_global-crypto-hotspots`

## 三、素材目录规则

所有素材必须放到：

`video-work/material/日期_主题/`

要求：

1. 不要把素材直接丢在 `video-work/material/` 根目录
2. 不要混入其它主题的素材
3. 可按子主题继续分目录，例如：
   - `01_regulation`
   - `02_market_etf`
   - `03_stablecoin_payments`
4. 该目录下必须保留：
   - `sources.md`
   - `config_scenes.json`

## 四、输出目录规则

生成结果必须放到：

`video-work/output/日期_主题/`

该目录至少包含：

1. 最终视频 `.mp4`
2. 字幕文件 `.srt`
3. 一份 `config_scenes.json`

## 五、配置规则

根模板文件使用：

`video-work/scene/pipeline_scene_template.json55`

### 必须满足：

1. `scene/pipeline_scene_template.json5` 只允许作为模板读取，不允许把具体报告内容直接填充进去
2. 实际执行配置必须新建在：

`video-work/material/日期_主题/config_scenes.json`

3. 主题配置中的 `output_name` 必须写成：

`日期_主题/输出文件名.mp4`

例如：

```json
"output_name": "2026-04-03_global-crypto-hotspots/global_crypto_hotspots_2026-04-03.mp4"
```

4. 主题配置中的 `scenes[].video` 必须引用：

`material/日期_主题/...`

例如：

```json
{
  "text": "第一条主线是监管明确化。",
  "video": "material/2026-04-03_global-crypto-hotspots/01_regulation/sec_seal.png"
}
```

5. 新建主题配置时，可以根据报告内容自由增减 `scene` 数量，不必固定 9 段或 10 段
6. 若走 talking-head 风格，仍需保留封面分镜、字幕参数和封面图目录规范
7. 若用户只给研究报告正文，talking-head 路径应 **先** 产出 `spoken_script.md` 再 `scripts/topic/pipeline_04_scaffold_topic.py --spoken-file` 起盘；仅当用户要求原文口播时用 `--style verbatim`
8. `scripts/topic/pipeline_04_scaffold_topic.py` 默认 `--style verbatim`（报告直拆）；`--style heuristic`（或已弃用的 `conversational`）仅为兼容旧流程，**不推荐**用于新主题
9. 若主题配置使用 `tts.engine: gpt_sovits`，默认按本地推理链路渲染；仅当用户明确要求兼容 HTTP 服务时，才改用 `tts.engine: gpt_sovits_api`

## 六、标准执行步骤

### 第 1 步：确定主题名

先根据日期和内容生成主题目录名：

`日期_主题`

### 第 2 步：创建素材目录

创建：

`video-work/material/日期_主题/`

### 第 3 步：下载素材

把与研究报告相关的图片、视频、logo、背景图放入该目录。

同时补充：

- `sources.md`
- `config_scenes.json`

### 第 4 步：读取模板并新建主题配置

读取：

`video-work/scene/pipeline_scene_template.json55`

然后新建：

`video-work/material/日期_主题/config_scenes.json`

确保：

1. 根模板本身不被业务内容覆盖
2. 新建主题配置的 `output_name` 指向正确主题输出目录
3. 每个 `scene` 的 `text` 应优先使用口语化口播稿，而不是直接照搬研究报告原文
4. 每个 `scene` 的 `text` 和 `video` 对应正确
5. `scene` 数量可根据内容自由增减
6. 画布默认应为 `1080x1920`
7. 帧率默认应为 `60fps`
8. 字幕配置应支持单行联动显示
9. 所有素材路径存在
10. 若走 talking-head 模板，需检查封面图路径和 `subtitles` 参数是否完整

### 第 5 步：执行脚本

在 `video-work/` 目录运行：

```bash
python3 scripts/render/pipeline_07_render_video.py material/日期_主题/config_scenes.json
```

若要一步起盘并直接渲染（**推荐**：已有口播稿）：

```bash
python3 scripts/topic/pipeline_04_scaffold_topic.py --date 日期 \
  --spoken-file /path/to/spoken_script.md \
  --report-file /path/to/report.txt \
  --render
```

若用户要求**报告原文**直接上屏、不做口语化：

```bash
python3 scripts/topic/pipeline_04_scaffold_topic.py --date 日期 --report-file /path/to/report.txt --style verbatim --render
```

### 第 6 步：校验结果

检查以下文件是否存在：

`video-work/output/日期_主题/最终视频.mp4`

`video-work/output/日期_主题/最终字幕.srt`

`video-work/output/日期_主题/config_scenes.json`

## 七、Agent 必须遵守的约束

1. 不要把最终视频直接输出到 `video-work/output/` 根目录
2. 不要把无关素材混入当前主题目录
3. 不要覆盖其他主题目录中的文件
4. 不要使用 `svg` 等不受当前脚本稳定支持的素材格式
5. 素材统一优先使用 `png`、`jpg`、`jpeg`、`mp4`
6. 若发现旧测试文件或无关输出，不要擅自删除，除非用户明确要求整理
7. 在执行视频生成前，必须确认主题配置中的素材路径真实存在
8. 不得为了缩短口播自行删减正文
9. 字幕拆分仅用于显示节奏，不得改变 `scenes[].text` 原文
10. 用户未特别要求时，不要改回横屏或低帧率输出
11. 不得把单次报告内容写回 `scene/pipeline_scene_template.json5`

## 八、推荐检查项

执行前检查：

1. `material/日期_主题/` 是否存在
2. `output_name` 是否带主题子目录
3. 主题配置文件是否已创建在 `material/日期_主题/config_scenes.json`
4. `scenes` 是否都有 `text`
5. `scenes` 是否都有可用素材路径
6. `canvas` 是否为 `1080x1920`
7. `fps` 是否为 `60`

执行后检查：

1. 视频是否成功生成
2. 字幕是否成功生成
3. 输出目录是否正确
4. 主题目录下是否有配置备份
5. 字幕是否为单行联动，而非滚动整段
6. 画面切换是否有基础动感
7. 若含封面分镜，检查首屏是否正确显示片头封面
8. 若走 talking-head 风格，检查字幕是否已应用最终样式参数

## 九、推荐工作方式

当用户提出“根据研究报告制作视频”时，agent 推荐按下面顺序工作：

1. 先理解研究报告内容
2. 再收集对应素材
3. 再基于根模板生成主题 `config_scenes.json`
4. 再执行主题配置脚本
5. 最后检查输出目录结构是否符合规范
