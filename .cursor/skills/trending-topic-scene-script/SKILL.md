---
name: trending-topic-scene-script
description: Researches hot topics from the past week, asks the user to confirm a topic, gathers positive and negative coverage, then writes an oral script (typically ~6–10 minutes, cap ~10 minutes when read aloud) and project-compatible JSON5 scene file directly under scene/. Scenes are narrative beats (often ~20–60s each when read aloud; split only for pacing—not a 20s hard cap); only first and final scenes carry bridge_after. Use when the user asks for trending topic selection, current hot-topic commentary, oral scripts, short-video scripts, or scene JSON5 for pipeline_scene_template.json5.
---

# Trending Topic Scene Script

Use this skill to produce a current-affairs short-video topic, write the oral script under `scene/`, and save the organized scene JSON5 under `scene/`.

## Douyin compliance (read before writing)

Before drafting or revising any spoken script or scene text intended for Douyin distribution, align topic framing and wording with the platform’s official rules. Current-affairs, national-policy, and geopolitical angles are especially likely to trigger reduced reach or promotion restrictions if the content violates community or creator guidelines.

Official references (plain URLs for copy-paste):

1. [抖音社区自律公约](https://www.douyin.com/rule/policy?activeId=self_decipline)
2. [社区自律公约全文](https://lf3-cdn-tos.draftstatic.com/obj/ies-hotsoon-draft/douyin_creator/40db1b96-0eb0-4754-a052-16e8325af350.html)
3. [短视频创作者管理规范](https://developer.open-douyin.com/docs/resource/zh-CN/mini-app/operation/platform-capabilities/video/video-creator-promote-mount-mgmt-spec)
4. [抖音合规创作指南](https://school.jinritemai.com/doudian/web/article/aJgesJDXZCkP)
5. [新作者创作行为规范](https://school.jinritemai.com/doudian/wap/course-series/cHVPEHxaSLoX/cHVPEHxaSLoXlHVnnzN1V3CY)
6. [抖音违规规则百科](https://www.douyin.com/rule/encyclopedia?type=1)
7. [原创内容保护规则](https://www.iesdouyin.com/share/video/7369515816062110991)

Operational requirement:

- After the user confirms a topic and before step 4 (oral script synthesis), briefly note whether the angle sits in higher-risk categories (e.g. policy, sovereignty, military, elections, cross-strait or international relations). When in doubt, prefer factual, measured narration and avoid sensationalism, speculation presented as fact, or hostile labeling.
- When the user supplies a **short bullet checklist** distilled from the links above, append or merge it under this section as a quick self-review list for future runs.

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

4. Synthesize the reporting into an oral script whose **total read-aloud time does not exceed about 10 minutes** (typical target remains roughly **6–10 minutes** unless the user asks for shorter).
   - **Compliance gate:** Apply [Douyin compliance (read before writing)](#douyin-compliance-read-before-writing). Do not start this step until the topic angle and planned claims are compatible with those official guidelines (or flag conflicts to the user and adjust).
   - Target total Chinese length: about **1,800–3,000 characters** as a rough band for a full episode; scale down for shorter videos. Sanity-check by reading aloud—**hard cap ~10 minutes** total at a natural pace (~280–320 characters/minute is a rough guide, not a mandate).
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
   - Do not copy the template's root-level `scene_transition` block.
   - Do not add `gap_after_sec` to generated scenes. Scene pacing should be handled by the narration text and renderer defaults.
   - Do not copy fields from the template's existing sample scenes. Normal generated `scenes[]` objects should only contain the new narration `text` (and optional `tts_text` when TTS pronunciation must differ from on-screen subtitles).
   - **Per scene (duration):** each mirror is **one narrative beat**, not one sentence. **Do not hard-cap at 20 seconds.** At a natural Chinese pace (~280–320 characters/minute), a comfortable band is roughly **80–320 characters** per `scenes[].text` (about **15–60 seconds** read aloud). Longer mirrors (**up to ~90 seconds / ~450 characters**) are OK when one beat needs a full argument block—prefer a natural pause over artificial splitting.
   - **LongCat batch note:** Web Studio 批量 LongCat 每镜在**完整句末**截取对口型：优先 20s 内最后一句（可短于 20s），否则略超 20s（上限约 30s）；按 `tts_text`/`text` 字数比例估时；本地拼接尾帧补齐。不必为对口型碎镜；句末用 `。！？` 便于对齐。
   - **When to split:** split adjacent mirrors at a natural pause when a beat would exceed ~90s, feel monotonous for viewers, or mix two unrelated beats—not merely because the mirror crossed 20s.
   - **Scene count scales with total duration:** longer episodes need more total narration, but mirrors may be **fewer and longer** than the old ≤20s rule implied. Example bands at natural pace: ~5 minutes ≈ **8–14** narration mirrors; ~8 minutes ≈ **12–20**; cap ~10 minutes total. Prefer **complete paragraphs per mirror** over fragmenting into many tiny scenes.
   - Do **not** merge unrelated beats into one mirror just to reduce scene count when that would blur pacing or exceed ~90s without a pause.
   - **Mandatory `bridge_after`:** only the **first scene** (index 0) and **final scene** must include the standard `bridge_after` block defined in [Bridge Rules](#bridge-rules). Middle scenes do **not** get `bridge_after`.

## Scene Writing Rules

- First scene must carry the hook and the full-story gist. The first 5 seconds should summarize the whole episode's core story in a high-attention way, not just mention the topic.
- First scene should quickly answer: "这期到底讲什么？冲突在哪里？看完能得到什么判断？"
- Put the strongest contradiction, consequence, or conclusion in the first 1-2 sentences, then use the rest of the first scene to preview the main arc.
- Each scene advances **one main beat** (background, positive evidence, criticism, market reaction, stakeholder angle, hidden variable, future risk, or final judgment). If one beat runs long, keep it in one mirror when it still reads as one thought; split only when there is a clear sub-beat or a natural pause (~90s soft ceiling).
- The final scene must sound like the video is approaching its ending. Do not end abruptly after the last argument.
- After the main conclusion, add a natural closing line thanking viewers and prompting follow, repost/share, comments, and "下期再见".
- Do not make narration sound like reading a source ledger. Avoid phrases such as "据某某媒体报道", "某媒体提到", "外媒报道称", "CNBC提到", "BBC报道里也提到" unless attribution is legally or contextually necessary. Prefer direct oral phrasing: "现在能确认的是...", "更关键的是...", "市场真正关心的是...".
- If reporting contains uncertainty, say it plainly: "现在能确认的是...", "争议点在于...", "还不能直接推成...".
- If the topic involves policy, finance, markets, health, safety, conflict, or legal issues, keep the disclaimer in the template enabled.

## Bridge Rules

Add this `bridge_after` block to the **first scene** and the **final scene** only (middle scenes omit it):

```json5
"bridge_after": {
  "video": "brand/poster_video.mp4",
  "mix_video_gain_db": 1,
  "fit_mode": "contain",
  "motion": "none"
}
```

Do not add `pause_before_sec` inside `bridge_after`.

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
  "text": "口语化口播内容，单镜一个完整叙事 beat，按节奏可约 15–60 秒，不必压到 20 秒内。"
}
```

First and final scenes only:

```json5
{
  "text": "口语化口播内容，单镜一个完整叙事 beat，按节奏可约 15–60 秒，不必压到 20 秒内。",
  "bridge_after": {
    "video": "brand/poster_video.mp4",
    "mix_video_gain_db": 1,
    "fit_mode": "contain",
    "motion": "none"
  }
}
```

## Quality Checks

Before finalizing:

- Verify Douyin-facing scripts were checked against the compliance section and that high-risk topics were handled with measured, source-grounded wording.
- Verify the user confirmed the topic.
- Verify positive and negative reporting are both represented.
- Verify the opening 5 seconds has a clear hook.
- Verify the whole script stays **within ~10 minutes** when read aloud (and meets any shorter target the user gave).
- Verify each scene is **one clear beat**; no mirror should feel like two unrelated topics jammed together. Soft ceiling ~90s read aloud—split only when pacing or clarity needs it, **not** because of a 20s lip-sync limit.
- Verify scene count fits episode length (longer total narration → more mirrors, but mirrors may be longer than 20s).
- Verify no hotword or hook fields were copied from the standard template unless explicitly requested.
- Verify the generated JSON5 does not include the root-level `scene_transition` block unless explicitly requested.
- Verify generated normal scenes do not copy template sample-scene fields such as `scene_title`, `assets`, `hooks`, `hotwords`, or `render_continue` unless explicitly requested.
- Verify the **first scene** and **final scene** include the required `bridge_after` block without `pause_before_sec`; verify middle scenes do **not** include `bridge_after`.
- Verify the final scene includes a non-abrupt ending, thanks viewers, asks for follow/share/comment, and says "下期再见".
- Verify generated scenes do not include `gap_after_sec`.
- Verify the oral script file and JSON5 file were created under `scene/`.
- Verify the output follows `scene/pipeline_scene_template.json5` conventions.
