# 情绪标签与音效映射（通用）

本文件定义 talking-head **按 scene 选用氛围音效** 的通用约定，与具体口播题材无关。实现见 [`pipeline_07_render_video.py`](../scripts/render/pipeline_07_render_video.py) 对根配置 `audio_fx` 与每场景 `emotion_tag` 的解析。

## 一、设计原则

1. **一镜一主情绪**：每个 `scenes[]` 条目只选一个主标签，不混挂多标签。
2. **先 Agent、后可覆盖**：默认由 Agent/作者根据口播句意写入 `emotion_tag`；未写且开启 `infer_from_text` 时，由脚本做**保守关键词**回退（宁可偏中性）。
3. **音效不抢人声**：SFX 仅在场景开头短窗口内、以较低电平混入；文件缺失时**跳过该场景 SFX**，不中断成片。
4. **映射可换库**：`tag_map` 指向 `library_dir` 下相对路径；换主题只需换素材，不改标签名。

## 二、七种场景情绪标签

| 标签 ID | 适用口播气质 | 典型语境（示例） |
|---------|--------------|------------------|
| `neutral_explainer` | 中性讲解、铺背景 | 概念说明、流程梳理、无强情绪 |
| `important_signal` | 重要、克制 | 政策/监管/官方动作、关键数据发布 |
| `urgent_alert` | 紧迫提醒 | 突发、需立刻留意、强时效 |
| `warning_risk` | 警惕、风险 | 下行、避坑、负面预警、勿误判 |
| `positive_bullish` | 积极、利好 | 突破、增长、乐观预期 |
| `reassuring_calm` | 安抚、稳预期 | 定心丸、纠偏、缓和语气 |
| `suspense_transition` | 转折、悬念 | 「但真正…」「关键在…」类过桥 |

**跳过音效**：该场景写 `"emotion_tag": "none"`（或不启用 `audio_fx`）。

## 三、标签 → 音效风格包（根模板默认映射）

音效为**短采样**（建议 0.3s～2s）。当前仓库将 `audio_fx.library_dir` 设为 **`audio`**（与 `video-work/audio/` 对齐），素材按 Mixkit 分类落在 `interface/`、`notification/`、`alert/` 等子目录下。`tag_map` 可为**字符串**（单文件）或**字符串数组**（按顺序选**第一个存在的文件**）。

根模板 [`scene/pipeline_scene_template.json5`](../scene/pipeline_scene_template.json5) 中的默认候选（均相对 `library_dir`）如下，可自行替换为同目录下其它 wav：

| 标签 | 默认候选（相对 `audio/`） |
|------|---------------------------|
| `neutral_explainer` | `interface/mixkit-page-turn-chime-1106.wav`，`click/mixkit-classic-click-1117.wav` |
| `important_signal` | `notification/mixkit-interface-hint-notification-911.wav`，`notification/mixkit-correct-answer-reward-952.wav` |
| `urgent_alert` | `alert/mixkit-game-quick-warning-notification-268.wav`，`alert/mixkit-alert-bells-echo-765.wav` |
| `warning_risk` | `horror/mixkit-horror-impact-773.wav`，`tension/mixkit-horror-synth-tension-648.wav` |
| `positive_bullish` | `positive/mixkit-correct-positive-notification-957.wav`，`success/mixkit-fairy-cartoon-success-voice-344.wav` |
| `reassuring_calm` | `interface/mixkit-page-back-chime-1108.wav`，`interface/mixkit-page-forward-single-chime-1107.wav` |
| `suspense_transition` | `transition/mixkit-short-transition-sweep-175.wav`，`cinematic/mixkit-cinematic-glass-hit-suspense-677.wav` |

实际文件名可与上表不同，只要在主题配置的 `tag_map` 里写对路径即可。完整清单见 `audio/manifest.json`。

## 四、根配置 `audio_fx`（字段说明）

| 字段 | 说明 |
|------|------|
| `enabled` | `true` 时按标签混 SFX；`false` 关闭整轨逻辑 |
| `library_dir` | 音效库根目录，相对 `video-work/` |
| `infer_from_text` | 未写 `emotion_tag` 时是否用内置关键词推断 |
| `max_sfx_seconds` | 每场景从 SFX 开头最多取多长（秒）再混入 |
| `default_gain_db` | `emotion_intensity` 为 `mid` 时 SFX 增益（分贝，通常为负） |
| `intensity_gain_db` | `low` / `mid` / `high` 三档覆盖（见根模板示例） |
| `tag_map` | 标签 → 相对路径或路径数组 |

## 五、场景级字段

| 字段 | 说明 |
|------|------|
| `emotion_tag` | 上表之一，或 `none` |
| `emotion_intensity` | 可选：`low` / `mid` / `high` |
| `sfx_override` | 可选：相对 `video-work/` 的音频文件，**优先于** `tag_map` |

## 六、Agent 判定提示（可复用）

对每段 `scenes[].text` 自问一句：**这段话主要在完成什么传播任务？** 再选唯一标签。不确定时选 `neutral_explainer`。政策/官宣但语气安抚时，可优先 `reassuring_calm` 而非 `important_signal`（按句意取舍）。

## 七、许可与预检

自行准备音效时请确认**商用许可**；预检清单见 [`PREFLIGHT_CHECKS.md`](PREFLIGHT_CHECKS.md) 中与 `audio_fx` 相关的条目。
