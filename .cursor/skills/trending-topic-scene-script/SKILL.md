---
name: trending-topic-scene-script
description: Researches hot topics from the past week, asks the user to confirm a topic, gathers positive and negative coverage, then writes a 6-10 minute oral script and project-compatible JSON5 scene file directly under scene/. Use when the user asks for trending topic selection, current hot-topic commentary, oral scripts, short-video scripts, or scene JSON5 for pipeline_scene_template.json5.
---

# Trending Topic Scene Script

Use this skill to produce a current-affairs short-video topic, write the oral script under `scene/`, and save the organized scene JSON5 under `scene/`.

## Required Workflow

1. Search the web for hot topics discussed across the past 7 days.
   - Use up-to-date web search.
   - Cover multiple platforms or source types when possible: mainstream news, finance/tech media, social discussion, official statements, and international coverage.
   - Return 6-10 candidate topics with one-line reasons, heat signals, and potential conflict angles.

2. Ask the user to confirm one topic before writing the script.
   - Use a structured choice question when available.
   - Do not continue into reporting collection or script writing until the user chooses a topic.

3. After the user confirms the topic, collect related reporting from across the web.
   - Gather both positive/supportive coverage and negative/critical coverage.
   - Prefer primary or high-authority sources when available.
   - Record source title, publisher, URL, date, stance, and the specific claim being used.
   - Separate confirmed facts from interpretation. Do not invent data, quotes, or causality.

4. Synthesize the reporting into a 6-10 minute oral script.
   - Target total Chinese length: about 1,800-3,000 Chinese characters, adjusted for speech speed.
   - Start with a 5-second hook that compresses the full story premise: what happened, why it matters, what conflict will be unpacked, and why viewers should keep watching. Avoid generic openings like "最近有一个新闻".
   - Gradually expand: hook -> background -> positive side -> negative side -> deeper logic -> balanced judgment -> closing takeaway.
   - Style must be spoken Chinese: short sentences, natural transitions, direct phrasing, and clear opinions grounded in sources.
   - Use media reporting as source support, but do not repeatedly say "某媒体报道", "外媒提到", "CNBC提到", or similar source-attribution phrases in the spoken script. Convert sourced facts into natural narration unless the source identity itself is part of the story.
   - Avoid formal report language such as "综上所述", "具有重要意义", "本报告认为", "由此可见".

5. Convert the script into scene content based on `scene/pipeline_scene_template.json5`.
   - Read `scene/pipeline_scene_template.json5` before producing final JSON5.
   - Never overwrite the root template.
   - Write the full oral script directly to `scene/YYYY-MM-DD_topic_slug_spoken_script.md`.
   - Write the organized JSON5 scene file directly to `scene/YYYY-MM-DD_topic_slug.json5`.
   - The JSON5 should be a ready-to-use topic config or a clearly usable `scenes[]` document, depending on the user's request. Default to a full topic config when enough template context is available.
   - Do not copy or generate the standard template's hotword or hook configuration. Exclude root-level `hotwords_defaults`, `hooks_defaults`, scene-level `hotwords`, scene-level `hooks`, and inline `<hook>` tags unless the user explicitly asks for them.
   - When referencing the standard template, only use it for root-level rendering, subtitle, background, BGM, disclaimer, brand, and TTS settings.
   - Do not copy the template's root-level `scene_transition` block. Scene pacing should be controlled by each generated scene's `gap_after_sec`.
   - Do not copy fields from the template's existing sample scenes. Normal generated `scenes[]` objects should only contain the new narration `text` and a context-aware `gap_after_sec` pause.
   - Exception: the first scene and final scene must include the standard `bridge_after` block defined in "Bridge Rules".
   - Keep each scene's narration under 2 minutes. As a practical limit, keep each `scenes[].text` under about 480 Chinese characters; prefer 180-360 characters per scene.
   - For a 6-10 minute script, usually create 8-12 narration scenes plus an optional closing scene.

## Scene Writing Rules

- First scene must carry the hook and the full-story gist. The first 5 seconds should summarize the whole episode's core story in a high-attention way, not just mention the topic.
- First scene should quickly answer: "这期到底讲什么？冲突在哪里？看完能得到什么判断？"
- Put the strongest contradiction, consequence, or conclusion in the first 1-2 sentences, then use the rest of the first scene to preview the main arc.
- Each scene advances exactly one point: background, positive evidence, criticism, market reaction, stakeholder interest, hidden variable, future risk, or final judgment.
- The final scene must sound like the video is approaching its ending. Do not end abruptly after the last argument.
- After the main conclusion, add a natural closing line thanking viewers and prompting follow, repost/share, comments, and "下期再见".
- Do not make narration sound like reading a source ledger. Avoid phrases such as "据某某媒体报道", "某媒体提到", "外媒报道称", "CNBC提到", "BBC报道里也提到" unless attribution is legally or contextually necessary. Prefer direct oral phrasing: "现在能确认的是...", "更关键的是...", "市场真正关心的是...".
- If reporting contains uncertainty, say it plainly: "现在能确认的是...", "争议点在于...", "还不能直接推成...".
- If the topic involves policy, finance, markets, health, safety, conflict, or legal issues, keep the disclaimer in the template enabled.

## Bridge Rules

Add this `bridge_after` block to both the first scene and the final scene:

```json5
"bridge_after": {
  "video": "brand/poster_video.mp4",
  "mix_video_gain_db": 1,
  "fit_mode": "contain",
  "motion": "none",
  "pause_before_sec": 0.2
}
```

Keep `pause_before_sec` at `0.2` unless the user explicitly asks to change it.

## Pause Rules

Generate `gap_after_sec` for each scene according to natural conversational rhythm:

- `0.08-0.12`: tight continuation, same argument continues, or the next scene answers the previous question.
- `0.14-0.18`: normal spoken transition between related points.
- `0.20-0.28`: clear turn, contrast, "but/however", or moving from fact to interpretation.
- `0.30-0.45`: major section break, conclusion setup, emotional landing, or final closing pause.

Avoid using one fixed value for every scene. The pause should match the local context and how a person would naturally breathe between paragraphs.

## Source Balance

When summarizing coverage, keep a compact source ledger:

```markdown
## Sources
- Positive/supportive: [publisher] [title] [date] [URL] - claim used
- Negative/critical: [publisher] [title] [date] [URL] - claim used
- Neutral/background: [publisher] [title] [date] [URL] - fact used
```

Aim for at least:

- 3 positive/supportive or optimistic sources
- 3 negative/critical or skeptical sources
- 2 neutral/background sources

If the web results do not support that balance, tell the user what is missing instead of forcing symmetry.

## Output Contract

After topic confirmation and research, provide:

1. `topic_brief`: the topic, core conflict, why it is hot now, and the balanced thesis.
2. `source_ledger`: positive, negative, and neutral reporting used.
3. `spoken_script_path`: the written file path under `scene/`.
4. `scene_json5_path`: the written JSON5 file path under `scene/`.
5. A short summary of the generated script and scene count.

Use this JSON5 scene shape as the default:

Normal scenes:

```json5
{
  "text": "口语化口播内容，单个分镜控制在2分钟内。",
  "gap_after_sec": 0.16
}
```

First and final scenes:

```json5
{
  "text": "口语化口播内容，单个分镜控制在2分钟内。",
  "gap_after_sec": 0.28,
  "bridge_after": {
    "video": "brand/poster_video.mp4",
    "mix_video_gain_db": 1,
    "fit_mode": "contain",
    "motion": "none",
    "pause_before_sec": 0.2
  }
}
```

## Quality Checks

Before finalizing:

- Verify the user confirmed the topic.
- Verify positive and negative reporting are both represented.
- Verify the opening 5 seconds has a clear hook.
- Verify the whole script is 6-10 minutes by character estimate.
- Verify no single scene exceeds the 2-minute limit.
- Verify no hotword or hook fields were copied from the standard template unless explicitly requested.
- Verify the generated JSON5 does not include the root-level `scene_transition` block unless explicitly requested.
- Verify generated normal scenes do not copy template sample-scene fields such as `scene_title`, `assets`, `hooks`, `hotwords`, or `render_continue` unless explicitly requested.
- Verify the first scene and final scene include the required `bridge_after` block with `pause_before_sec: 0.2`.
- Verify the final scene includes a non-abrupt ending, thanks viewers, asks for follow/share/comment, and says "下期再见".
- Verify `gap_after_sec` values vary with conversational context instead of using one fixed pause everywhere.
- Verify the oral script file and JSON5 file were created under `scene/`.
- Verify the output follows `scene/pipeline_scene_template.json5` conventions.
