---
name: spoken-script-review
description: Reviews Chinese oral short-video scripts for contextual flow, logical consistency, argument gaps, abrupt transitions, and non-spoken written phrasing. Use when checking, polishing, reviewing, or diagnosing a 口播稿, spoken_script.md, scene text, or short-video narration draft.
---

# Spoken Script Review

Use this skill to review a Chinese oral narration script before turning it into scenes or rendering video.

## Review Scope

Check the script for:

- Overall contextual flow: whether each paragraph naturally follows the previous one.
- Logical consistency: whether claims, causes, conclusions, and examples line up.
- Missing links: whether the audience needs an extra sentence to understand a turn.
- Abrupt opening or ending: whether the first scene hooks clearly and the final scene closes naturally.
- Spoken style: whether the wording sounds like someone talking, not reading an article or report.
- Repetition: whether the same point is restated without adding value.
- Source-ledger leakage: whether phrases like "某媒体报道", "外媒提到", "CNBC提到" make the narration sound like notes instead of口播.

## Review Method

1. Read the full script first before commenting.
2. Identify the intended central thesis in one sentence.
3. Map the script's structure: hook -> background -> main arguments -> contrast/risk -> judgment -> closing.
4. Review paragraph by paragraph for context, logic, and oral delivery.
5. Separate serious logic problems from style improvements.
6. If the script is scene JSON5, review only `scenes[].text` unless the user asks about config.
7. **Ask before editing**: After presenting the review findings, explicitly ask the user "是否需要我根据上述建议修改脚本？" (or similar). Only proceed with edits after the user confirms. Do not auto-apply changes unless the user gives explicit approval.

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

- The opening 5 seconds contains a clear story gist, not just a topic label.
- The middle paragraphs do not jump from fact to conclusion without explanation.
- Positive and negative sides are both represented if the topic is controversial.
- The ending has a clear收束感 and does not stop suddenly.
- The language can be spoken aloud smoothly in one breath per sentence.
