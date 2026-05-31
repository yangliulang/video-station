---
name: scene-material-search
description: Extracts per-scene key information, visual concepts, and searchable keywords from project scene JSON5 files or scene templates. Use when the user wants keywords, search terms, B-roll ideas, stock footage queries, or video material retrieval prompts from `scenes[].text`.
---

# Scene Material Search

Use this skill to turn narration scenes into practical search terms for finding related video素材/B-roll.

## Scope

Apply this skill when the user asks to:

- 从分镜、scene JSON5、模板、口播场景中提取素材关键词。
- 给每个分镜生成可检索的视频素材关键词。
- 为 `scenes[].text` 生成 B-roll / stock footage / 实拍素材搜索词。
- 把抽象叙事拆成可搜索的画面信息。

If the input is a project JSON5 scene file, review only `scenes[].text` unless the user explicitly asks to inspect config, assets, hooks, hotwords, or rendering fields.

## Method

1. Read the full scene file or supplied template first.
2. Extract each scene's narration text in order.
3. For each scene, identify:
   - The scene's one-sentence summary.
   - The concrete people, places, objects, companies, institutions, events, technologies, charts, or actions mentioned.
   - Abstract ideas that need visual translation, such as "争议", "风险", "效率提升", "科研突破".
4. Convert abstract ideas into searchable visual concepts:
   - "科研突破" -> 实验室、科学家、白板公式、论文、算法可视化。
   - "AI训练提速" -> 数据中心、GPU服务器、代码界面、模型训练仪表盘。
   - "市场反应" -> 股票曲线、新闻屏幕、交易员、财经图表。
5. Generate keywords for retrieval. Prefer concrete nouns and visual phrases over rhetorical claims.
6. Do not invent source claims or add new facts. The goal is material retrieval, not script rewriting.
7. Do not modify the scene file unless the user explicitly asks for edits.
8. Write the material-search result to a Markdown file by default.
   - If the input is `scene/foo.json5`, write `scene/foo_material_keywords.md`.
   - If the input is `scene/foo_spoken_script.md`, write `scene/foo_material_keywords.md`.
   - If the user gives a custom output path, use that path.
   - After writing the file, reply with the output path and a short summary.

## Output Format

Return the result in this order:

1. `global_material_theme`: 3-6 overall visual themes for the whole video.
2. `public_keyword_pool`: a reusable cross-scene keyword池 (中英双语) that can be dropped into any scene. List the recurring母题词 that appear across multiple scenes so the user can batch-search shared/公共素材 once and reuse it. Place this right after `global_material_theme` (it can be a subsection of it).
3. `scene_material_keywords`: one block per scene.
4. `search_tips`: short advice on which query terms are likely to find useful footage.

This content must be saved as a Markdown file, not only printed in chat. Use this filename convention unless the user specifies another path:

```text
<input_basename>_material_keywords.md
```

For example:

```text
scene/2026-05-17_alphaevolve-ai-scientist.json5
-> scene/2026-05-17_alphaevolve-ai-scientist_material_keywords.md
```

Use this structure for each scene:

```markdown
### Scene [N]
- summary: [一句话概括这一镜讲什么]
- visual_direction: [这一镜适合找什么类型画面]
- key_entities: [人物/机构/公司/技术/地点]
- zh_keywords: [中文关键词，8-15个]
- en_keywords: [英文关键词，5-10个，适合搜海外素材库]
- search_queries:
  - [中文可直接搜索短语]
  - [中文可直接搜索短语]
  - [English stock footage query]
- avoid: [容易搜偏或不建议用的词，可省略]
```

## Keyword Rules

- Prefer visible things: 数据中心、芯片、实验室、白板、程序员、论文、服务器、财经图表、新闻发布会。
- For companies or systems, include both brand/entity keywords and generic alternatives:
  - "Google DeepMind" plus "AI research lab", "machine learning research".
  - "AlphaEvolve" plus "AI coding agent", "algorithm discovery".
- For abstract claims, provide visual proxies:
  - "自动验证" -> 代码测试、单元测试、绿色通过界面、评估仪表盘。
  - "数学证明" -> 数学公式、黑板推导、数学家讨论。
  - "工程落地" -> 工厂、服务器机房、芯片设计、云计算中心。
- Keep keywords neutral and searchable. Avoid overlong sentences, emotional labels, or full narration fragments.
- Provide both Chinese and English search terms when useful, because stock footage libraries often work better with English. Recommend searching the same concept in both languages to fill gaps.
- Prefer brand-safe footage: 中性画面、无明显品牌 logo、无清晰可读文字，避免版权风险与文字干扰。
- Identify recurring母题镜头 (e.g. 一个人 + 多屏工作台、节点连线动画) and surface them in the `public_keyword_pool` so they can be reused across scenes.
- When the project uses hooks / 画中画 / 叠加, recommend UI motion assets with alpha or overlay-friendly footage (聊天框、代码、仪表盘、节点动画) that can be composited.
- When the scene file declares a `background.color` or strong color tone, advise selecting footage matching that调性 (e.g. 深色背景 -> 偏冷色调/科技蓝) for visual consistency.

## Quality Checklist

Before finalizing:

- Every scene has a clear summary and at least 2 direct search queries.
- Keywords are visual and searchable, not just abstract arguments.
- A `public_keyword_pool` of reusable cross-scene母题词 (中英) is included.
- The output preserves scene order.
- The output does not rewrite the script or change the JSON5.
- The output does not include unsupported new facts.
- The Markdown result file was written to disk and its path is included in the final reply.
