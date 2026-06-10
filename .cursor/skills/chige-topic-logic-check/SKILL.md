---
name: chige-topic-logic-check
description: Checks whether a Chinese oral short-video script fully covers Chi Ge's viral short-video topic-selection logic, including traffic funnel, low understanding threshold, emotion penetration, three topic revision methods, three pre-publish test questions, and the conclusion that topic choice is the core of viral content. Use when final-checking 口播稿, scene JSON5, spoken_script.md, or narration drafts about 池哥、爆款短视频、选题逻辑、流量漏斗、私事公办、痛点嫁接、一度反差、选题检测.
---

# Chi Ge Topic Logic Check

Use this skill for final review of Chinese oral short-video narration about 自媒体人池哥讲解打造爆款短视频的选题逻辑与实操方案.

## Review Target

If the input is:

- A normal script: review the full spoken text.
- A scene JSON5 file: review only `scenes[].text`; ignore rendering config, assets, hooks, and media metadata.
- Text with hook tags such as `<hook id="...">`: mentally strip the tags and review the narration itself.

Do not rewrite the script unless the user explicitly asks. This skill is for final content coverage and logic checking.

## Required Content Points

Check against these points verbatim:

自媒体人池哥讲解打造爆款短视频的选题逻辑与实操方案。

流量漏斗逻辑：短视频流量比作漏斗，漏斗开口大小决定流量多少，开口大小由选题决定，受众广的选题能扩大流量入口。
好选题核心标准：一是理解门槛极低，契合观众刷视频的 “大脑省电模式”，无需动脑子就能接收；二是必须击穿情绪，剥离垂直内容圈层限制，用共通情绪穿透受众壁垒。
选题修改三方法：私事公办，将个人经历转化为大众共通观点；痛点嫁接，把垂直技能内容绑定大众焦虑情绪；一度反差，打破常识认知制造情绪冲击。
选题检测三问题：发视频前需自问三个问题，分别是选题覆盖度、与观众关联度、情绪唤起度，任一不达标都需修改。

选对选题是打造爆款的核心，自媒体创作切勿本末倒置。

## Pass Criteria

The script passes only if it satisfies all six modules:

- `topic_identity`: clearly states this is about 池哥讲解爆款短视频的选题逻辑与实操方案.
- `traffic_funnel`: explains the funnel metaphor and the causal chain: 选题 -> 漏斗开口 -> 流量入口.
- `good_topic_standard`: includes both low understanding threshold and emotion penetration, not just one.
- `revision_methods`: names and explains all three methods: 私事公办, 痛点嫁接, 一度反差.
- `pre_publish_tests`: includes all three questions: 选题覆盖度, 与观众关联度, 情绪唤起度, and says any failed item requires revision.
- `final_thesis`: lands on the conclusion that topic selection is the core of viral short-video creation and creators should not put the cart before the horse.

## Scoring

Mark each module:

- `pass`: present, accurate, and understandable in口播.
- `weak`: present but vague, too abstract, too written, or missing the causal connection.
- `missing`: absent or replaced by an unrelated idea.
- `wrong`: contradicts the required point.

Overall judgment:

- `可发布`: all modules pass, with at most one weak phrasing issue.
- `需小改`: no missing/wrong modules, but two or more weak modules.
- `需重改`: any required module is missing or wrong.

## Common Failure Patterns

- Only says “选题很重要” but does not explain the funnel logic.
- Talks about垂直领域技巧 but does not translate them into大众情绪.
- Mentions emotion but forgets “理解门槛极低 / 大脑省电模式”.
- Lists the three methods without explaining what each method does.
- Gives examples but never names the three pre-publish test questions.
- Turns the conclusion into generic努力、内容质量、剪辑技巧, weakening “选题是核心”.

## Output Format

Return the review in Chinese:

```markdown
## 终检结论

**结论**：可发布 / 需小改 / 需重改

**一句话判断**：[这条口播是否完整讲清池哥的选题逻辑]

## 要点覆盖检查

| 模块 | 状态 | 说明 |
|---|---|---|
| 话题身份 | pass/weak/missing/wrong | [说明] |
| 流量漏斗逻辑 | pass/weak/missing/wrong | [说明] |
| 好选题核心标准 | pass/weak/missing/wrong | [说明] |
| 选题修改三方法 | pass/weak/missing/wrong | [说明] |
| 选题检测三问题 | pass/weak/missing/wrong | [说明] |
| 最终主旨 | pass/weak/missing/wrong | [说明] |

## 必改问题

- [只列 missing/wrong/严重 weak 的问题；没有就写“无”]

## 建议补强

- [列具体可执行的补句或调整方向；不要泛泛而谈]
```

## Review Style

Be direct. If a required point is missing, say it is missing. Do not soften a failed content check into “可以优化”. This is a final content checklist, not a creative brainstorm.
