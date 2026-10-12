---
name: trending-topic-scene-script
description: Researches hot topics from the past week, asks the user to confirm a topic, gathers positive and negative coverage, then writes an oral script (typically ~6–10 minutes, cap ~10 minutes when read aloud) and project-compatible JSON5 scene file directly under scene/. Optimizes for spread data (comments/shares), not just surface engagement—埋雷, 树敌, 递刀. Scenes are consolidated narrative beats (often ~30–90s each when read aloud; preserve content but merge adjacent related beats, about 5–7 mirrors for ~5-minute scripts); only first and final scenes carry bridge_after. Use when the user asks for trending topic selection, current hot-topic commentary, oral scripts, short-video scripts, or scene JSON5 for pipeline_scene_template.json5.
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

## Spread data (扩散数据) — read before writing

Playback stalls are often **not** shadowbanning. Many videos earn only **polite engagement** (completion, likes) while failing to trigger **spread data** (comments, reposts, shares). The platform weights spread signals more because they signal propagation potential.

| Data layer | Viewer behavior | Algorithm read |
|------------|-----------------|----------------|
| **Surface** (完播/点赞) | Watch quietly, polite applause | OK content, but missing a spark |
| **Spread** (评论/转发/分享) | Must discuss, must share | Has a hook worth pushing |

**Core takeaway:** Content that only gets quiet watches dies after a day. Content that makes people speak up and share gets sustained recommendation.

### Three spread strategies (apply in step 4)

1. **埋雷 — plant a mine in the干货**
   - Pure干货 reads like plain water; add one **extreme, debatable** take so viewers feel "stung" and comment.
   - Flow: identify the core claim → push it to an edge (without breaking compliance) → **detonate in the middle** of the script, not only in the hook.

2. **树敌 — create a debate arena**
   - Always-correct monologues stay silent in comments. Name an opposing camp or view so supporters argue **for** you.
   - Before drafting: ask **「我要反对谁？」**
   - Prefer **「那些说…的人都错了」** over vague **「我觉得」** when the stance is clear and sourced.
   - Do not invent strawmen; anchor opposition in real positions from the source ledger. Let comments disagree—do not resolve every fight in the narration.

3. **递刀 / 弹药库 — make the video shareable ammunition**
   - People share to **attack**, **defend**, or **say the quiet part out loud**—not because the video was "good."
   - Before drafting: ask **「观众会想发给谁？」**
   - Include at least one **嘴替句** (a line viewers wish they could post themselves).
   - Title or hook can signal "this is a weapon" without clickbait that violates compliance.

### Spread self-check (mandatory before finalize)

Answer **yes** to all three before saving the script or JSON5:

1. **埋雷:** Is there at least one line that could **split the comment section** (without fake controversy)?
2. **树敌:** Does the script **clearly oppose** a named view, habit, or group tied to the topic?
3. **递刀:** After watching, would someone **@ a friend** or forward this to a specific person?

If any answer is **no**, revise the script before publish—do not treat polite completeness as done.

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
   - Apply [Spread data (扩散数据)](#spread-data-扩散数据--read-before-writing): plan **埋雷** (mid-script detonation), **树敌** (named opposition), and **递刀** (shareable 嘴替句) before drafting paragraphs.
   - Gradually expand: hook -> background -> positive side -> negative side -> **mid-script spread detonation (埋雷)** -> deeper logic -> balanced judgment -> closing takeaway with share/comment intent.
   - Style must be spoken Chinese: short sentences, natural transitions, direct phrasing, and clear opinions grounded in sources.
   - Use media reporting as source support, but do not repeatedly say "某媒体报道", "外媒提到", "CNBC提到", or similar source-attribution phrases in the spoken script. Convert sourced facts into natural narration unless the source identity itself is part of the story.
   - Avoid formal report language such as "综上所述", "具有重要意义", "本报告认为", "由此可见".
   - **Humanizer pass:** Before saving the oral script or converting it into `scenes[]`, apply the `humanizer-zh` editing pass to the full narration. Remove obvious AI-writing patterns: formulaic three-part summaries, slogan-like "not X but Y" lines, vague grand claims, over-neat transitions, generic positive closings, and stiff report language. Keep the meaning and sourced facts, but make it sound like a real person speaking on camera: varied sentence lengths, some personal judgment when appropriate, concrete work/life images, and fewer abstract nouns. Do not make the script messy for its own sake; preserve clarity and Douyin compliance.
   - **Project oral voice:** After humanizer, apply [口语起稿风格（定稿样本）](#口语起稿风格定稿样本). Prefer these patterns over generic「干货口播」or compressed AI prose. When `oral-script-style` conflicts on openings, follow the project sample below for this repo's talking-head scripts.

## 口语起稿风格（定稿样本）

Calibrated from user-approved edits (e.g. `scene/2026-06-16_fde_ai_enterprise.json5`). Use as the default voice for step 4—not a second humanizer pass, but the **target register** the first draft should already aim for.

### 开场与预告

- **软开场可以，空铺垫不行：** 可用「今天我们聊聊 X」「这期把 X 说清楚」，紧接话题与卖点；禁止无信息量的「今天我们来聊聊」「最近有个新闻」。
- **时间要落地：** 用「这一年来」「今年 5 月」等具体锚点，少用空泛的「这波」「这个浪潮下」。
- **岗位/概念先中文后缩写：** 「AI 前沿部署工程师，业内也叫 FDE」；解释英文全称时加「叫」——「业内缩写叫 FDE」。
- **预告用第三人称视角列举：** 「看看他们平时干什么、能帮企业带来什么、都会哪些本事」，比「得会哪些本事」更像对着观众讲一群人。
- **机构动作用完整口语句：** 「成立了一家部署公司」，避免「单独立了家」这类压缩写法。

### 句式与语气

- **判断加缓冲：** 「通常是演示的时候很惊艳」，比直接「演示很惊艳」更像亲历者口吻。
- **任务说完整：** 「要干的就是解决 AI 落地的最后一公里」，比「干的就是这档子事」更清楚（保留「最后一公里」等行业说法即可）。
- **主语补齐：** 企业视角段落用「他们要的是，……」「同时，他们还得……」，别省略主语让句子飘起来。
- **「缺的是」结构：** 「说穿了就是算力和模型都不缺了，缺的是能把技术搬进……的人」。
- **结果要落地：** 「是要对切切实实的结果负责」，比「对结果得负责」更有分量。
- **语气词和「了」：** 「够吓人的了」「信任上来了」「成本就会下来」——句末适当加「了」，但别每句都加。

### 解释与列举

- **问句先展开再回答：** 「到底要具备什么样的能力，或者说是技能？」→「说白了，他们要具备……」；少用「硬的说 / 软的说」对仗。
- **能力用「像……啊」枚举：** 「像写代码啊、查数据库啊、还有接云端接口都是基本能力」；列举末可加「等等这些能力」收束。
- **连接词偏好：** 「逻辑都差不多，都是……」「交付那些能进工作流的……」——允许口语冗余，不必刻意简练。
- **段内转折：** 软技能入口用「再一个就是，……」；警示用「那就是别……」，少用冒号直挂判断（❌「幻觉：把 FDE」→ ✅「幻觉，那就是别把 FDE」）。
- **信号/条件用口头编号：** 「那得看三个信号，第一、……，第二、……，第三、……」——用顿号编号 + 逗号停顿，不用书面分号。

### 标点与数字格式

口播 `scenes[].text` 定稿前通篇排查：**不要出现中文冒号（：）和分号（；）**；四位数年份**前后不加空格**。

#### 冒号 → 口语承接

| ❌ 书面 | ✅ 口播 |
|--------|--------|
| 访谈里说过：企业缺的不是… | 访谈里说过，企业缺的不是… |
| 打法就是这样：头一回… | 打法就是这样，头一回… / 说白了工程师不进总部… |
| 三个问题：我们第一个… | 三个问题，我们第一个… |
| 有三种信号：AI 试点… | 那得看三个信号，第一、AI 试点… |

#### 分号 → 逗号

分号在口播里像文章列举，一律改逗号或拆句：

- ❌ `基本能力；AI 方向还得懂…` → ✅ `基本能力，AI 方向还得懂…`
- ❌ `第一、…；第二、…；第三、…` → ✅ `第一、…，第二、…，第三、…`
- ❌ `起点；用错了` → ✅ `起点，用错了`

#### 年份与日期（四位数年份）

- **规则：** 年份数字与「年」紧写，**年份前后不加空格**；机构名、介词与年份之间也不加空格。
- ✅ `上海创智学院2025年开了…` `Palantir在2026年把…` / `在2026年把…`（英文专名后的空格保留，如 `Palantir 在2026年`）
- ❌ `上海创智学院 2025 年` `在 2026 年` `2025 年开了`
- **月份（可选统一）：** 若出现「今年 5 月」，可写 `今年5月`；与年份规则同理，数字与量词紧写。

**定稿 grep 自检（agent 必做）：** 保存 JSON5 前对全部 `scenes[].text` 搜索 `[：；]` 以及 `\d{4}\s+年|\s+\d{4}\s*年`——有命中则改完再交付。


| 优先 | 少用 |
|------|------|
| 岗位 | 活儿（概念介绍段） |
| 客户需求 | 客户政治（除非话题就是办公室政治） |
| 一起设计同一套技术方案 | 过同一套技术面（太卷面语） |
| 成立了一家 X | 单独立了家 X |
| 看看他们 / 他们都会 | 得会 / 你要会（预告段） |

### 结尾与在场感

- **结论段加创作者在场：** 可用「这段时间，我也在时刻关注着这个新兴岗位的变化，接下来……」，再接判断；比单跳「我琢磨下来」更有跟更感。
- **保留互动口播：** 关注 / 评论 / 转发 / 「咱们下期再见」——措辞随话题变，结构可复用。

### 与 humanizer-zh 的分工

1. **起稿（step 4）** 按本节样本写第一版，尽量少英文术语（见 Scene Writing Rules）。
2. **humanizer-zh** 去 AI 痕迹（破折号堆砌、金句、三段式、报告腔）。
3. **定稿自检** 对照本节：有没有冒号/分号、年份空格（`2025 年`）、省略主语、过短压缩句、缺少「啊/了/说白了/再一个就是」等口语标记。

Reference diff (FDE  episode, scene 1 hook):

- ❌ AI 版：`AI 前沿部署工程师，业内叫 FDE，是这波 AI 热里刚冒出来的新活儿……单独立了家部署公司……这数字够吓人……得会哪些本事`
- ✅ 定稿：`今天我们聊聊 AI 前沿部署工程师，业内也叫 FDE，是这一年来 AI 热里刚冒出来的新岗位……成立了一家部署公司……这数字够吓人的了……看看他们……都会哪些本事`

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
   - **Per scene (duration):** each mirror is **one narrative beat**, not one sentence. **Do not hard-cap at 20 seconds.** At a natural Chinese pace (~280–320 characters/minute), a comfortable band is roughly **150–450 characters** per `scenes[].text` (about **30–90 seconds** read aloud). Shorter mirrors are OK for the first hook or final closing, but normal middle mirrors should prefer complete paragraphs over sentence fragments.
   - **LongCat batch note:** Web Studio 批量 LongCat 每镜在**完整句末**截取对口型：优先 20s 内最后一句（可短于 20s），否则略超 20s（上限约 30s）；按 `tts_text`/`text` 字数比例估时；本地拼接尾帧补齐。不必为对口型碎镜；句末用 `。！？` 便于对齐。
   - **When to split:** split adjacent mirrors at a natural pause when a beat would exceed ~90s, feel monotonous for viewers, or mix two unrelated beats—not merely because the mirror crossed 20s. If two adjacent mirrors are part of the same argument, merge them **without deleting substance**.
   - **Scene count scales with total duration:** longer episodes need more total narration, but mirrors should be **fewer and longer** than the old ≤20s rule implied. Default bands at natural pace: ~4–6 minutes ≈ **5–7** narration mirrors; ~6–8 minutes ≈ **7–10**; ~8–10 minutes ≈ **9–12**. Prefer **complete paragraphs per mirror** over fragmenting into many tiny scenes. Reducing mirror count means merging adjacent narration, not compressing or removing the script unless the user explicitly asks to shorten it.
   - Do **not** merge unrelated beats into one mirror just to reduce scene count when that would blur pacing or exceed ~90s without a pause.
   - **Mandatory `bridge_after`:** only the **first scene** (index 0) and **final scene** must include the standard `bridge_after` block defined in [Bridge Rules](#bridge-rules). Middle scenes do **not** get `bridge_after`.

## Scene Writing Rules

- First scene must carry the hook and the full-story gist. The first 5 seconds should summarize the whole episode's core story in a high-attention way, not just mention the topic.
- First scene should quickly answer: "这期到底讲什么？冲突在哪里？看完能得到什么判断？"
- Put the strongest contradiction, consequence, or conclusion in the first 1-2 sentences, then use the rest of the first scene to preview the main arc.
- If the first scene includes a follow/subscribe CTA, keep the intent but rewrite the expression for the specific topic. Do **not** reuse a fixed template like "如果你也想把 X 这条线看深一点，可以先点个关注..." across episodes. The CTA should connect to the current story's unique promise, e.g. what future videos will unpack, what hidden logic viewers will learn, or what decision lens this topic opens.
- Each scene advances **one main beat** (background, positive evidence, criticism, market reaction, stakeholder angle, hidden variable, **spread detonation / 埋雷**, future risk, or final judgment). Place the strongest **树敌** or **嘴替** line in a middle mirror where comment/share impulse peaks—not buried only in the closing CTA.
- If one beat runs long, keep it in one mirror when it still reads as one thought; split only when there is a clear sub-beat or a natural pause (~90s soft ceiling).
- The final scene must sound like the video is approaching its ending. Do not end abruptly after the last argument.
- After the main conclusion, add a natural closing line thanking viewers and prompting follow, repost/share, comments, and "下期再见". The closing CTA should vary its wording and match the episode: finance topics can ask viewers to save a判断框架, tech topics can invite them to follow a技术线索, career topics can ask them to compare their own work. Avoid copy-pasting the same follow/collect/share sentence.
- Do not make narration sound like reading a source ledger. Avoid phrases such as "据某某媒体报道", "某媒体提到", "外媒报道称", "CNBC提到", "BBC报道里也提到" unless attribution is legally or contextually necessary. Prefer direct oral phrasing: "现在能确认的是...", "更关键的是...", "市场真正关心的是...".
- If reporting contains uncertainty, say it plainly: "现在能确认的是...", "争议点在于...", "还不能直接推成...".
- **Punctuation & years:** No Chinese colons (`：`) or semicolons (`；`) in narration text; write years as `2025年` / `2026年` with no spaces around the four digits. See [标点与数字格式](#标点与数字格式).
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

1. `topic_brief`: the topic, core conflict, why it is hot now, the balanced thesis, and a one-line note on planned **埋雷 / 树敌 / 递刀** (who is opposed, what line may split comments, who viewers might forward to).
2. `source_ledger`: positive, negative, and neutral reporting used.
3. `spoken_script_path`: the written file path under `scene/`.
4. `scene_json5_path`: the written JSON5 file path under `scene/`.
5. A short summary of the generated script and scene count.

Use this JSON5 scene shape as the default:

Normal scenes:

```json5
{
  "text": "口语化口播内容，单镜一个完整叙事 beat，按节奏通常约 30–90 秒，不必压到 20 秒内。"
}
```

First and final scenes only:

```json5
{
  "text": "口语化口播内容，单镜一个完整叙事 beat，按节奏通常约 30–90 秒，不必压到 20 秒内。",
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
- Verify [Spread self-check](#spread-self-check-mandatory-before-finalize): **埋雷** (comment-splitting line), **树敌** (named opposition), **递刀** (forward/@ intent)—all three yes; spread tactics stay source-grounded and compliance-safe, not fabricated outrage.
- Verify the user confirmed the topic.
- Verify positive and negative reporting are both represented.
- Verify the opening 5 seconds has a clear hook.
- Verify any follow/subscribe/collect CTA is topic-specific and not a reused generic sentence from earlier scripts.
- Verify the whole script stays **within ~10 minutes** when read aloud (and meets any shorter target the user gave).
- Verify the full oral script and generated `scenes[].text` have passed the `humanizer-zh` standard: no obvious AI-writing residue, no stiff report phrasing, no formulaic three-part wrap-up unless the structure genuinely serves the argument, and no generic "deep dive / important significance / changing landscape" filler.
- Verify [口语起稿风格（定稿样本）](#口语起稿风格定稿样本): soft open with topic anchor, spoken enumerations（像…啊 / 第一、第二、）、subject-complete sentences（他们要的是 / 缺的是）、creator presence in closing where appropriate, **no `：` or `；` in any `scenes[].text`**, **years written as `2025年` / `2026年` with no spaces around the digits**.
- Verify each scene is **one clear beat**; no mirror should feel like two unrelated topics jammed together. Soft ceiling ~90s read aloud—split only when pacing or clarity needs it, **not** because of a 20s lip-sync limit.
- Verify scene count is intentionally compact for the episode length: ~4–6 minutes should usually be **5–7** mirrors, not 10+ fragmented mirrors.
- Verify no hotword or hook fields were copied from the standard template unless explicitly requested.
- Verify the generated JSON5 does not include the root-level `scene_transition` block unless explicitly requested.
- Verify generated normal scenes do not copy template sample-scene fields such as `scene_title`, `assets`, `hooks`, `hotwords`, or `render_continue` unless explicitly requested.
- Verify the **first scene** and **final scene** include the required `bridge_after` block without `pause_before_sec`; verify middle scenes do **not** include `bridge_after`.
- Verify the final scene includes a non-abrupt ending, thanks viewers, asks for follow/share/comment, and says "下期再见".
- Verify generated scenes do not include `gap_after_sec`.
- Verify the oral script file and JSON5 file were created under `scene/`.
- Verify the output follows `scene/pipeline_scene_template.json5` conventions.
