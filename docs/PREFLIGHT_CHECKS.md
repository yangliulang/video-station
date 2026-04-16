# 生成前预检与生成后校验

本文档定义在执行 `scripts/render/pipeline_07_render_video.py` **之前**与**之后**的强制检查项，用于减少自动化中途失败与成片质量问题。

## 一、生成前预检（必须通过才能执行脚本）

在 `video-work/` 下运行 `python3 scripts/render/pipeline_07_render_video.py material/日期_主题/config_scenes.json` 之前，逐项确认：

### 1. 目录与配置

| 检查项 | 要求 |
|--------|------|
| 主题目录 | `material/日期_主题/` 已存在 |
| 输出路径 | `output_name` 形如 `日期_主题/xxx.mp4`，不得仅为文件名落在 `output/` 根下 |
| 配置备份 | 主题配置位于 `material/日期_主题/config_scenes.json`；`scene/pipeline_scene_template.json5` 仅作为模板读取 |
| 画布参数 | 默认应为 `width=1080`、`height=1920`、`fps=60` |
| 字幕参数 | 应存在 `subtitles` 配置，适配单行联动字幕显示 |
| 动画参数 | 应存在 `animation` 配置，至少有基础淡入淡出时长 |

### 1.1 情绪音效 `audio_fx`（仅当 `audio_fx.enabled` 为 `true` 时必检）

| 检查项 | 要求 |
|--------|------|
| 音效库目录 | `audio_fx.library_dir`（相对 `video-work/`）存在 |
| 映射完整 | `audio_fx.tag_map` 覆盖文档约定的标签 ID，或主题为缺失标签显式写 `emotion_tag` / `sfx_override` |
| 文件存在 | `tag_map` 中每条路径（或 `sfx_override`）在磁盘上真实存在，且为 `ffmpeg` 可读音频 |
| 商用许可 | 音效素材授权与主题一致，必要时写入 `sources.md` 或单独说明 |

若 `enabled` 为 `false`（根模板默认），可跳过本节。

### 1.2 分镜 TTS 覆盖 `tts_overrides`（仅当某 scene 写了该字段时必检）

| 检查项 | 要求 |
|--------|------|
| 类型 | `tts_overrides` 为 JSON 对象，不得为字符串 |
| 路径类字段 | 若覆盖 `ref_audio_path`（或 `gpt_weights` / `sovits_weights` 等），路径在磁盘上存在且可读 |
| 引擎切换 | 若某 scene 将 `engine` 改为 `edge_tts` / `gpt_sovits` 等与根级不同，确认该 scene 具备对应依赖与参数，避免半片失败 |

### 1.3 画面叠字 `scene_title`（仅当某 scene 写了叠字必检；旧键 `overlay_text` 仍兼容）

| 检查项 | 要求 |
|--------|------|
| 类型 | `scene_title` 为 JSON 对象（推荐；勿再使用已弃用的 `overlay_text`） |
| 文案 | `text` 非空字符串；`start`/`end`（或 `start_sec`/`end_sec`）在合理范围内且 `end` 大于 `start`（`speak_before_body` 时 `end` 还会被裁到标题口播时长） |
| 时间窗 | `end` 不宜超过该 scene 时长（脚本会自动夹到 `duration` 内，但过短会几乎不可见） |
| 音效路径 | 若写 `sfx` / `sfx_loop` 等，路径相对 `audio/` 或项目根且文件存在；详见 [pipeline_scene_template.usage.md](pipeline_scene_template.usage.md) §21.5 |

### 2. `scenes` 结构

| 检查项 | 要求 |
|--------|------|
| 非空 | `scenes` 数组长度 ≥ 1 |
| 字段完整 | 每个元素含非空 `text` |
| 素材字段 | 每个元素含 `video`（或脚本约定的 `media`），且路径非空 |
| 正文保真 | `scenes[].text` 与原文一致，不得漏字、润色、改写 |

### 3. 素材文件

| 检查项 | 要求 |
|--------|------|
| 路径存在 | `video-work/` + 配置中的相对路径，文件真实存在 |
| 扩展名 | 符合 `scripts/render/pipeline_07_render_video.py` 中允许的图片/视频后缀；**不得为 `.svg`** |
| 可读性 | 图片能打开、视频能被 `ffprobe` 读出时长（可选快速执行） |

### 4. 文案与素材一致性（人工或 Agent 快速审）

| 检查项 | 要求 |
|--------|------|
| 明显错配 | 本段讲 A，画面却是完全无关的 B（如文字讲监管、画面为无关风景）→ 必须更换素材或改文案 |
| 敏感/错误信息 | 人物、机构、赛事名称与公开事实明显矛盾 → 修正文案或换素材 |
| 竖屏适配 | 素材主体在 `1080x1920` 裁切下仍清晰可用 |
| 动感空间 | 素材具备平移、推拉或切入动画的可操作空间 |

**任一预检失败**：不执行成片脚本，先修复主题 `config_scenes.json` 或素材文件。

---

## 二、生成后校验（成片产出后）

脚本成功结束后，检查输出目录：

`video-work/output/日期_主题/`

### 1. 文件存在性

| 文件 | 说明 |
|------|------|
| `*.mp4` | 与 `output_name`  basename 一致 |
| `*_subtitles.srt` | 与成片同名 stem 的字幕侧车文件 |
| `config_scenes.json` | 脚本拷贝的本次使用的配置（若脚本实现包含拷贝） |

### 2. 时长与音画

| 检查项 | 说明 |
|--------|------|
| 可播放 | 用播放器打开 MP4，无黑屏、无仅音频无画面（除非刻意） |
| 总时长 | 与预期「各段旁白之和」大致一致；明显过短可能表示某段失败或跳过 |
| 画布 | 成片应为竖屏 `1080x1920` |
| 帧率 | 成片应为 `60fps` 或配置中约定值 |

### 3. 字幕与口播一致性

| 检查项 | 要求 |
|--------|------|
| 条数 | 字幕条目数应覆盖完整口播时间轴，允许为单个 scene 拆成多条短句字幕 |
| 文本 | 字幕文本必须来自原文，不得删字改写 |
| 显示方式 | 默认应为单行联动口播样式，不应为整段滚动字幕 |
| 节奏 | 字幕切换或逐字高亮应与口播基本同步 |

### 4. 旁白完整性

| 检查项 | 要求 |
|--------|------|
| 无截断 | 每段旁白念完对应 `text`，无中途静音过长或明显吞字（依赖 TTS 质量） |
| 音量 | 各段音量无明显突变（可选） |

### 5. 画面动效

| 检查项 | 要求 |
|--------|------|
| 切入动效 | 场景切入不应长期保持全片静止硬切 |
| 动感 | 至少可见平移、轻推拉、淡入淡出中的一种 |
| 观感 | 动效应服务阅读节奏，避免过快、过晃、喧宾夺主 |

### 6. 中间产物（可选）

若存在 `output/日期_主题/_scenes_work/`：

- 用于排查：分段 `part_*.mp4`、`scene_*.m4a` 是否存在且数量与 scenes 一致。
- 确认成片无误后，可按用户要求删除以节省空间。

---

## 三、失败时的回退步骤

1. 阅读终端/脚本报错（如缺少文件、ffmpeg 错误、不支持格式）。
2. 对照 [TEXT_SPLITTING_RULES.md](./TEXT_SPLITTING_RULES.md) 与 [MATERIAL_DOWNLOAD_RULES.md](./MATERIAL_DOWNLOAD_RULES.md) 修正文案或素材。
3. 重新通过**生成前预检**后再执行脚本。

---

## 四、预检快速清单（可复制）

**执行前：**

- [ ] `material/日期_主题/` 存在  
- [ ] `output_name` = `日期_主题/xxx.mp4`  
- [ ] 每个 scene 有 `text` + `video`  
- [ ] 所有 `video` 路径文件存在且非 svg  
- [ ] `scenes.length >= 1`  
- [ ] `scenes[].text` 与原文一致，无漏字改写  
- [ ] `canvas` = `1080x1920`，`fps` = `60`  
- [ ] 文案与画面无明显错配  
- [ ] 素材适合竖屏裁切，且可做基础动效  

**执行后：**

- [ ] `output/日期_主题/*.mp4` 存在且可播放  
- [ ] 同目录 `*_subtitles.srt` 存在  
- [ ] 成片为竖屏 `1080x1920`、`60fps`  
- [ ] 字幕为单行联动口播，非滚动整段  
- [ ] 字幕文案来自原文，无漏字改写  
- [ ] 画面切入具备基础动感  
