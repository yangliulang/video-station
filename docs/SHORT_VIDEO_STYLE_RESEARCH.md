# 短视频风格升级研究（交付文档）

本文档落实「短视频风格升级」调研结论，供后续实现与实验使用。实现入口代码见 [`pipeline_07_render_video.py`](../scripts/render/pipeline_07_render_video.py)、[`pipeline_04_scaffold_topic.py`](../scripts/topic/pipeline_04_scaffold_topic.py)；既有约定见 [`EMOTION_TAGS_AND_SFX.md`](EMOTION_TAGS_AND_SFX.md)、[`MATERIAL_DOWNLOAD_RULES.md`](MATERIAL_DOWNLOAD_RULES.md)、[`TALKING_HEAD_STYLE_RULES.md`](TALKING_HEAD_STYLE_RULES.md)。

---

## 一、内容语义 → 音效策略（扩展映射）

### 1.1 当前实现约束（必须对齐代码）

- `pipeline_07_render_video.py` 中 **`VALID_EMOTION_TAGS` 仅 7 种**，`emotion_tag` 若不在集合内会回退为 `neutral_explainer`。
- SFX 混音为 **场景开头短窗口**（`max_sfx_seconds`，默认约 1.2s），与旁白 **amix**，**不按句内时间点打点**。
- `infer_emotion_tag_from_text()` 关键词偏 **财经/政策**（监管、央行、利好、风险等），非该语料多数落到 `neutral_explainer`。

因此：**「短视频语义层」建议先作为 Agent/策划的决策表，再映射到现有 7 标签 + `sfx_override`**；若要新增标签 ID，需同步改 `VALID_EMOTION_TAGS` 与 `tag_map`。

### 1.2 短视频语义层（策划用）

| 语义 ID | 传播任务 | 听感目标 | 建议映射到现有 `emotion_tag` | 建议 `max_sfx_seconds` | 建议增益倾向（相对 `default_gain_db`） |
|---------|----------|----------|------------------------------|-------------------------|----------------------------------------|
| `hook` | 打破认知、抓注意力 | 轻冲击、悬念 | `suspense_transition` 或 `urgent_alert`（勿过响） | 0.4～0.8 | low～mid |
| `reveal` | 抛出核心事实/结论 | 清晰落点 | `important_signal` | 0.5～1.0 | mid |
| `proof` | 数据、案例、证据 | 可信、略提亮 | `positive_bullish`（偏庆祝感慎用）或 `neutral_explainer` + 更短 tick | 0.3～0.6 | low |
| `breaking` | 突发、时效 | 紧、但不廉价 | `urgent_alert` | 0.5～1.0 | mid～high |
| `warning` | 风险、误区 | 下沉、警惕 | `warning_risk` | 0.6～1.2 | mid |
| `uplift` | 利好、胜利、里程碑 | 上扬 | `positive_bullish` | 0.5～1.0 | mid～high |
| `drop` | 冷水、纠偏 | 收一收 | `reassuring_calm` 或 `warning_risk`（看是否安抚） | 0.4～0.8 | low～mid |
| `turn` | 转折、但是、关键在 | 过桥 | `suspense_transition` | 0.4～0.8 | low～mid |
| `cta` | 关注/下期/总结行动 | 轻收尾 | `neutral_explainer` 或 `important_signal` | 0.3～0.5 | low |

**实践建议**：同一视频里 **强标签（urgent/positive/warning）不要连续堆叠**，中间用 `neutral_explainer` 或 `none` 透气。

### 1.3 超出固定库的音效

- 当前机制已支持 **`sfx_override`**：指向 `video-work/` 下任意 ffmpeg 可读音频，**优先于** `tag_map`。
- 扩展库时：在 `audio/<分类>/` 下放入 wav（或经 `_incoming` 下载后归类），并在主题或根配置 `audio_fx.tag_map` 中为**现有 7 标签**增加候选路径；`library_dir` 默认为 `audio`（数组内按顺序取第一个存在的文件）。
- 若未来要 **句级/时间轴音效**，需要新配置结构（例如 `sfx_events: [{t_rel, file, gain_db}]`）与 `pipeline_07_render_video.py` 中新的 filtergraph，**不在当前实现范围内**。

### 1.4 实现路线对比

| 路线 | 优点 | 缺点 |
|------|------|------|
| **显式（推荐先做）** | 可控、可复盘；适合短视频节奏 | 依赖 Agent 或人工标 `emotion_tag` / `sfx_override` |
| **规则扩展** | 全自动化成本低 | 易误触发；跨题材难泛化 |
| **模型分类** | 泛化潜力大 | 需数据、评测与回退策略 |

### 1.5 建议优先做的 2～3 个实验主题

1. **财经/政策短讯**：验证现有 `infer_emotion_tag_from_text` 与手写标签差异。
2. **赛事/品牌里程碑**（如机车、体育）：验证 `uplift` 映射 `positive_bullish` + 强度档。
3. **辟谣/风险提示**：验证 `warning` + `drop` 与 `warning_risk` / `reassuring_calm` 的听感边界。

---

## 二、段落到素材：结构化搜索与匹配

### 2.1 当前自动化行为摘要

- `pipeline_04_scaffold_topic.py` 中 `extract_search_keywords()` + `maybe_fetch_public_image()`：**维基百科 pageimages / Wikimedia Commons**，失败则保留 **ffmpeg 生成的标题卡**。
- 关键词为启发式（英文 slug、缩写、少量 CJK），**不保证与段落语义一致**，易出现「维基配图但不对题」。

### 2.2 推荐结构化检索模型（每 scene 一份）

在落盘 `sources.md` 或内部中间 JSON 时，建议至少抽取：

| 字段 | 说明 | 示例 |
|------|------|------|
| `primary_entity` | 主体 | 张雪机车、WSBK、Circle |
| `action` | 动作/事件 | 夺冠、发布、攻击、回流 |
| `time` | 时间锚点 | 2026-03、4 月初 |
| `place` | 地点 | 葡萄牙站 |
| `evidence_type` | 证据类型 | 现场视频、新闻配图、logo、数据图、人物 |
| `queries` | 多语种检索串 | 中英各 2～4 条，避免整段正文当 query |

### 2.3 素材类型与匹配优先级（短视频向）

| 段落意图 | 优先素材 | 次选 | 最后手段 |
|----------|----------|------|----------|
| 钩子/总览 | 强符号图、赛事/产品主视觉 | 品牌/赛事 logo + 底图 | 大字标题卡 |
| 时间线/历史 | 年代感照片、档案图、老产品 | 地图、时间轴自制图 | 标题卡 |
| 数据/规模 | 简单图表、信息图 | 新闻截图（需版权说明） | 数字大字卡 |
| 突发/安全 | 新闻站配图、官方通报截图 | 中性警示底图 | 标题卡 |
| 人物/品牌 | 官方肖像、发布会 | Wikimedia 需谨慎核对 | 剪影+logo |

### 2.4 回退链路（建议写进 Agent 流程）

1. **强相关短视频/动图 B-roll**（若来源与许可允许）  
2. **新闻/官方页面配图**（记录 URL 与许可说明）  
3. **品牌开放资源 / Wikimedia**（人工复核）  
4. **自制简单图表或时间线**（标注「自制」）  
5. **标题卡**（[`MATERIAL_DOWNLOAD_RULES.md`](MATERIAL_DOWNLOAD_RULES.md) 已列为最后手段）

### 2.5 与 `config_scenes.json` 的衔接

- 每个 `scenes[].video` 仍指向 `material/日期_主题/...` 下单文件；**多镜头短视频**若需同 scene 内切换，需未来扩展 schema（多 clip 或子时间轴），当前为 **一 scene 一素材**。

---

## 三、FFmpeg：短视频风格能力评估

### 3.1 当前 `pipeline_07_render_video.py` 已用能力

- 视频：`scale` + `crop` + 时间参数化平移（类 Ken Burns）+ `fade`；竖屏 `1080x1920`、`fps` 可配。
- 音频：分段 TTS → 拼接；可选 SFX 与旁白 `amix`；场景尾静音 `apad`。
- 字幕：生成 SRT + ASS，`subtitles`/`ass` 烧录。

### 3.2 官方滤镜中值得纳入「下一版短视频」的能力

参考 [FFmpeg Filters Documentation](https://ffmpeg.org/ffmpeg-filters.html) 中与短视频强相关的条目：

| 能力 | 典型滤镜 | 短视频用途 |
|------|----------|------------|
| 缩放平移镜头 | `zoompan` | 比纯 `crop` 表达式更直观的 Ken Burns |
| 片段转场 | `xfade` | clip 间淡入淡出、滑动等（需多输入时间线） |
| 叠层 | `overlay` | logo、画中画、贴纸、新闻框 |
| 花字/标题 | `drawtext`（可 `enable='between(t,...)'`） | _hook 金句、数据弹出 |
| 字幕 | `subtitles` / `ass` | 已有；可加强 ASS 样式与动效（需谨慎性能） |
| 音频过渡 | `acrossfade` | BGM 轨拼接、段间更顺 |
| 多路混音 | `amix` | BGM + 人声 + SFX（需权重与 ducking 策略） |

**边界**：复杂 MG 动画、精细 UI 动效、自动抠像质量，往往 **AE/设计工具 + 导出序列帧/透明视频** 更高效；FFmpeg 适合 **合成、批处理、稳定流水线**。

### 3.3 建议优先做的 3 个视觉实验（低成本）

1. **实验 A（已实现）**：[`pipeline_07_render_video.py`](../scripts/render/pipeline_07_render_video.py) 中 `append_overlay_text_vf`；在 `scenes[]` 里写 **`scene_title`** 即可在**该分镜画面**上叠文案（旧键 `overlay_text` 仍兼容）。普通金句为 `drawtext` + 时间窗；**打字机**标题为 ASS 逐字，避免多层 drawtext 叠影。标题先读、循环 SFX、与 `*_title.mp3` 对齐等见 [`pipeline_scene_template.usage.md`](pipeline_scene_template.usage.md) **§14、§21.5**。  
2. **实验 B**：两段 `part_*.mp4` 之间用 `xfade` 替代硬切（可先离线拼两条测试片段），验证转场是否拖慢整体渲染。  
3. **实验 C**：右下角 `overlay` 固定 logo + 主轨 Ken Burns，验证 9:16 安全区与 `h264_videotoolbox` 兼容性（与现有编码参数一致）。

**`scene_title` 字段（实验 A；旧键 `overlay_text` 仍兼容）**

| 字段 | 说明 |
|------|------|
| `text` | 必填，支持 `\\n` 换行多行 |
| `start` / `start_sec` | 显示起点（秒），默认 `0` |
| `end` / `end_sec` | 显示终点（秒），默认约 `min(3, duration*0.32)`，并夹在 `(0, duration]`；`speak_before_body` 时还会裁到标题 TTS 实际时长 |
| `font_size` | 默认随画布高度估算 |
| `font_color` | 默认 `white` |
| `y` | 纵轴表达式，默认 `(h-text_h)*0.72`；打字机居中时可不写 |
| `box` | 是否半透明底框，默认 `true` |
| `border_w` | 描边宽度，默认 `2` |
| `typewriter` / `animate_typewriter` | 为 `true` 时 ASS 打字机；可选 `typewriter_step_sec`、`typewriter_center` |
| `speak_before_body` | 标题先 TTS，再停顿，再正文；配合 `pause_after_title_sec`（0.5～3s）、`hold_assets_until_body` |
| `sfx`、`sfx_loop`、`sfx_start_sec`、`sfx_atempo`、`sfx_gain_db` | 标题段短音效；循环时长与标题口播对齐，详见 `pipeline_scene_template.usage.md` §21.5 |

---

## 四、口播情绪与语气（TTS）

### 4.1 当前代码事实

- `tts` 块在配置 **根级**；各 scene 可选 **`tts_overrides`**（对象），与根级 `tts` **浅合并**后再调用 `transform_text_for_tts` / `synthesize_scene_narration_to_m4a`（实现见 [`pipeline_07_render_video.py`](../scripts/render/pipeline_07_render_video.py) 中 `merge_tts_for_scene`）。未写 `tts_overrides` 时行为与原先一致。
- **`emotion_tag` 不驱动 TTS**，只驱动 SFX。
- `transform_text_for_tts()` 受合并后 `tts.rewrite_style` 控制；口播稿已定稿时根级建议 **`rewrite_style: none`**，单 scene 可用 `tts_overrides` 临时改 `rewrite_style`（一般不推荐混用）。

### 4.2 GPT-SoVITS 侧现实路径（调研结论）

- **音色与韵律**强依赖 **参考音频 `ref_audio_path` + `prompt_text` 对齐**；情绪感往往来自「参考段的情绪纯度」而非单独 magic 参数。
- 全局参数 **`speed_factor`、`fragment_interval`、`temperature`、`top_p`、`top_k`** 可微调整体松紧与随机性，但 **难以单独表达「这一句惊讶、下一句沉稳」**，除非 **分 scene 换参或换参考音频**。

### 4.3 口播实验矩阵（建议）

| 实验 | 变量 | 听感目标 | 成功判据 |
|------|------|----------|----------|
| E1 | 同一文案，换 3 段不同情绪参考音频（激动/平静/严肃） | 情绪可辨 | 盲听能区分且不失真 |
| E2 | 固定参考，扫 `speed_factor` 0.95 / 1.0 / 1.08 | 节奏 | 不吞字、不机械 |
| E3 | 固定参考，扫 `temperature` / `top_p` 保守区间 | 稳定 vs 生动 | 口误率可接受 |
| E4 | 长 scene 拆两句，中间依赖 `fragment_interval` | 惊讶→收束 | 停顿自然 |

**已实现**：`scenes[].tts_overrides` 与根 `tts` 浅合并。常用覆盖键示例：`speed_factor`、`fragment_interval`、`temperature`、`top_p`、`top_k`、`ref_audio_path`、`prompt_text`、`prompt_lang`、`text_lang`、`engine`（慎用，混引擎时逐 scene 检查权重与依赖）。

---

## 五、实现优先级与路线图（摘要）

### 5.1 阶段 M1：不改或极少改代码（最快见效）

- 口播：严格执行 [`TALKING_HEAD_STYLE_RULES.md`](TALKING_HEAD_STYLE_RULES.md) 第十一节 + `rewrite_style: none`。
- 音效：主题里 `audio_fx.enabled: true`，**手写** `emotion_tag`，关键镜用 `sfx_override`；按本文 **第一节映射表** 选标签。
- 素材：按第二节结构化关键词 **人工/Agent 下载** 替换 `video`，完善 `sources.md`。

### 5.2 阶段 M2：小改 `pipeline_07_render_video.py` / 配置 schema

- `scenes[].tts_overrides` 合并逻辑。
- 扩展 `infer_emotion_tag_from_text` 词表（可选）或增加题材 `infer_profile` 配置键。
- 可选：BGM 轨 + `amix` 权重（注意 ducking）。

### 5.3 阶段 M3：流水线级

- 素材：接入可控图搜/新闻 API（许可与合规前置）。
- 视觉：`xfade` / `overlay` / `drawtext` 模板化 filter 片段。
- 音频：句级或时间轴 SFX 事件表 + 新 filtergraph。

---

## 六、文档与代码索引

| 内容 | 路径 |
|------|------|
| SFX 标签与字段 | [`docs/EMOTION_TAGS_AND_SFX.md`](EMOTION_TAGS_AND_SFX.md) |
| 素材与 sources 规范 | [`docs/MATERIAL_DOWNLOAD_RULES.md`](MATERIAL_DOWNLOAD_RULES.md) |
| 口播合同 | [`docs/TALKING_HEAD_STYLE_RULES.md`](TALKING_HEAD_STYLE_RULES.md) |
| 预检 | [`docs/PREFLIGHT_CHECKS.md`](PREFLIGHT_CHECKS.md) |
| 渲染与推断实现 | [`pipeline_07_render_video.py`](../scripts/render/pipeline_07_render_video.py) |
| 自动起盘与维基拉素材 | [`pipeline_04_scaffold_topic.py`](../scripts/topic/pipeline_04_scaffold_topic.py) |

---

*文档版本：与仓库调研同步；实现以当时 `pipeline_07_render_video.py` 行为为准。*
