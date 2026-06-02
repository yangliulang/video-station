---
name: spoken-script-review
description: Reviews Chinese oral short-video scripts for contextual flow, logical consistency, argument gaps, abrupt transitions, non-spoken written phrasing, and Douyin algorithm optimization (3-second hook, completion rate structure, engagement design). Use when checking, polishing, reviewing, or diagnosing a 口播稿, spoken_script.md, scene text, or short-video narration draft for Douyin traffic performance.
---

# Spoken Script Review

Use this skill to review a Chinese oral narration script before turning it into scenes or rendering video.

## Review Scope

Check the script for:

### 基础质量
- Overall contextual flow: whether each paragraph naturally follows the previous one.
- Logical consistency: whether claims, causes, conclusions, and examples line up.
- Missing links: whether the audience needs an extra sentence to understand a turn.
- Abrupt opening or ending: whether the first scene hooks clearly and the final scene closes naturally.
- Spoken style: whether the wording sounds like someone talking, not reading an article or report.
- Repetition: whether the same point is restated without adding value.
- Source-ledger leakage: whether phrases like "某媒体报道", "外媒提到", "CNBC提到" make the narration sound like notes instead of口播.

### 抖音流量优化（Douyin Algorithm Optimization）

抖音算法核心指标：**3秒完播率** > **整体完播率** > **互动率（点赞/评论/转发）**

#### 前3秒钩子审查
- [ ] 开头3秒内是否有明确的「信息炸点」或「反常识判断」？
- [ ] 是否避免了铺垫型开场（"今天我们来聊聊"/"最近有个新闻"）？
- [ ] 首句是否直接给出最大卖点，而非背景介绍？

#### 完播率结构审查
- [ ] 内容是否有明确的「节奏卡点」（每10-15秒一个小高潮/转折）？
- [ ] 是否在40秒左右给出核心干货（防止用户在中段流失）？
- [ ] 结尾前是否设置了「价值强化」让用户觉得"看完值得"？

#### 互动率设计审查
- [ ] 是否埋了至少1个「争议点」（"你可能不同意"/"但问题来了"）？
- [ ] 是否埋了「互动钩子」（明确让观众评论/选择的问句）？
- [ ] 结尾是否有明确的「行动指令」（"点赞"/"关注"/"评论区告诉我"）？
- [ ] 互动引导是否具体（不仅是"欢迎留言"，而是"你会选A还是B"）？

#### 字幕与视觉适配审查
- [ ] 关键数字和核心结论是否适合「字幕高亮强调」？
- [ ] 是否有适合「静音观看」的字幕承载关键信息？
- [ ] 长段落是否适合剪辑分段（是否有自然的停顿/转折点）？

## Review Method

1. Read the full script first before commenting.
2. Identify the intended central thesis in one sentence.
3. Map the script's structure: hook -> background -> main arguments -> contrast/risk -> judgment -> closing.
4. Review paragraph by paragraph for context, logic, and oral delivery.
5. Separate serious logic problems from style improvements.
6. If the script is scene JSON5, review only `scenes[].text` unless the user asks about config.
7. **Ask before editing**: After presenting the review findings, explicitly ask the user "是否需要我根据上述建议修改脚本？" (or similar). Only proceed with edits after the user confirms. Do not auto-apply changes unless the user gives explicit approval.

### 抖音流量专项审查流程

针对抖音算法优化的额外审查步骤：

1. **3秒测试**：只读前3句，判断是否想继续听？如果不能，钩子需要加强。
2. **静音测试**：假设没有声音只看字幕，能否get到核心信息？
3. **中段留存测试**：第30-40秒是否有足够强的「价值密度」防止划走？
4. **互动可行性测试**：结尾的互动引导是否足够具体，观众知道该怎么评论？

## Output Format

Return the review in this order:

1. `overall_judgment`: one short paragraph on whether the script is usable.
2. `main_issues`: prioritized findings, each with the original phrase or paragraph summary and why it hurts the script.
3. `oral_style_fixes`: sentences that sound written, plus口播化 rewrite suggestions.
4. `logic_and_flow_fixes`: where to add transitions, clarify causality, or reorder paragraphs.
5. `suggested_revision`: only provide a full rewritten version if the user asks, or if the script is short enough to rewrite without overwhelming the response.

## Severity Guide

- `must_fix`: logical contradiction, unsupported leap, misleading claim, abrupt ending, missing key context.
- `should_fix`: stiff written phrasing, weak transition, unclear subject, unnecessary source attribution.
- `nice_to_fix`: rhythm, punchiness, repeated words, sentence length.

## Oral Style Rules

Prefer:

- Short sentences.
- Clear subjects.
- Conversational turns: "问题就在这", "更关键的是", "换句话说", "所以你会发现".
- Direct judgments backed by facts.
- Natural uncertainty: "现在能确认的是", "还不能直接说", "真正的争议在于".

Avoid:

- "综上所述", "由此可见", "本报告认为", "具有重要意义".
- Frequent media attribution inside narration.
- Long nested clauses.
- Abstract nouns piled together.
- Ending immediately after a hard conclusion without thanking viewers or giving a final landing.

## Quality Checklist

Before finalizing the review, verify:

### 基础质量
- The opening 5 seconds contains a clear story gist, not just a topic label.
- The middle paragraphs do not jump from fact to conclusion without explanation.
- Positive and negative sides are both represented if the topic is controversial.
- The ending has a clear收束感 and does not stop suddenly.
- The language can be spoken aloud smoothly in one breath per sentence.

### 抖音流量专项清单
- [ ] **3秒钩子**：前3秒有强卖点/悬念/反常识，无铺垫
- [ ] **完播率结构**：每10-15秒有节奏变化/小高潮
- [ ] **中段价值**：40秒前有核心干货输出
- [ ] **互动埋点**：至少1处引发评论的设计（争议/选择/提问）
- [ ] **行动指令**：结尾有明确的点赞/关注/评论引导
- [ ] **字幕适配**：关键信息适合静音观看和字幕高亮
