---
name: scene-material-search
description: Analyzes each scene's narration text, creates confirmable visual briefs and precise search queries, searches the web for relevant image/video materials, selects 2-5 assets per scene, and saves them into a material folder named by scene index. Use when gathering visual materials, B-roll, news screenshots, public images, or video/image assets for scene JSON5 narration.
---

# Scene Material Search

Use this skill to gather visual materials for a `video-work` scene JSON5 or spoken script.

## Input

Accept any of:

- `scene/<topic>.json5` with `scenes[].text`
- `scene/<topic>_spoken_script.md`
- pasted口播稿 or分镜文案

If both JSON5 and Markdown exist, prefer JSON5 because it already has scene boundaries.

## Workflow

1. Read the scene file.
   - For JSON5, analyze only `scenes[].text`.
   - Ignore config fields such as subtitles, BGM, bridge, render, preview, and canvas.

2. For each scene, extract a visual brief. Do not search with the full narration sentence.
   - `scene_index`: zero-padded index, starting from `s000`.
   - `summary`: one-sentence content概要.
   - `subject`: who/what is visually central, such as `Nvidia H200`, `中美会谈`, `稀土矿`, `数据中心`.
   - `action_or_scene`: what is happening, such as `会谈`, `出口管制`, `算力部署`, `供应链审查`.
   - `visual_type`: preferred material type, such as `official meeting photo`, `chip close-up`, `data center B-roll`, `news screenshot`, `symbolic title card`.
   - `mood_or_use`: why the visual is used, such as `紧张博弈`, `稳定预期`, `供应链风险`, `规则制定权`.
   - `queries`: precise short queries, grouped as Chinese, English, and visual-generalized queries.

3. Present the visual brief for confirmation before downloading when possible.
   - Show a compact table or bullet list of `scene_index`, `summary`, `subject`, `visual_type`, and best 3 queries.
   - Ask the user to confirm or adjust if the task is interactive.
   - If the user explicitly asks to proceed directly, continue without confirmation.

4. Create the material root:
   - If the input is `scene/<topic>.json5`, use `material/<topic>/`.
   - If the input is `scene/<topic>_spoken_script.md`, remove `_spoken_script` and use `material/<topic>/`.
   - Each scene gets a subfolder: `material/<topic>/s000/`, `material/<topic>/s001/`, etc.

5. Search the web for relevant images and videos.
   - For image materials, use [Baidu Images](https://image.baidu.com/) as the primary search surface because it is usually more precise for Chinese current-affairs and concept matching.
   - Prefer source types in this order:
     1. Baidu Images results that visually match the scene brief; open the source/original page when possible and record it.
     2. Official pages, press kits, government/company pages.
     3. Wikimedia Commons or clearly reusable public materials.
     4. News article images/screenshots when needed for current affairs, with source recorded.
     5. Public stock/B-roll sites if they match the concept.
     6. Generated title cards only if no usable external material is found.
   - For each scene, select 2-5 useful materials total, mixing image/video when possible.
   - Do not bulk-download low-signal assets. Quality beats quantity.

6. Save selected materials.
   - Use deterministic names:
     - `material/<topic>/s000/s000_01_<short_slug>.<ext>`
     - `material/<topic>/s000/s000_02_<short_slug>.<ext>`
   - Keep extensions accurate.
   - If a direct download is blocked, save a small `.url.txt` sidecar with the source URL and explain the blocker.
   - Do not save assets outside the topic material folder.

7. Write a source ledger:
   - Create or update `material/<topic>/sources.md`.
   - Record one entry per selected asset:
     - scene index
     - local file path
     - source title
     - source URL
     - publisher/owner
     - license or usage note
     - why this asset matches the scene

## Selection Rules

- Each scene should have 2-5 selected assets.
- Prioritize visual relevance to the scene's specific claim, not just the overall topic.
- Prefer one highly specific asset and one broader B-roll/symbolic asset per scene.
- For abstract scenes, use symbolic B-roll: data centers, chip wafers, boardrooms, ports, maps, markets, supply chains.
- For current-affairs scenes, prefer recognizable but not misleading visuals: official meeting photos, company logos, product photos, news screenshots with recorded source.
- Avoid copyrighted random social media reposts unless the user explicitly asks and accepts the risk.
- Avoid watermarked thumbnails when better sources exist.
- Avoid images that imply a fact not stated in the script.

## Query Rules

Never use a full narration paragraph as a search query. Build short queries from the visual brief:

- Chinese query: `主体 + 动作/场景 + 画面类型`
- English query: `subject + action/scene + visual type`
- Visual-generalized query: `symbolic concept + B-roll type`
- For Baidu Images, start with the Chinese query and visual-generalized Chinese query first. Use English query only when looking for foreign company/product imagery, such as `Nvidia H200`, `Jensen Huang`, `AI data center`.
- Keep Baidu queries short, usually 4-10 Chinese words or 2-5 English keywords.

Example:

Scene text: `美国企业想卖，中国企业可能想用，但两边政府都在算更大的账。`

Good queries:

- `英伟达 中国 AI 芯片 出口管制`
- `Nvidia China AI chip export controls`
- `semiconductor wafer inspection`
- `chip factory cleanroom`
- `government technology regulation meeting`

Bad queries:

- `美国企业想卖，中国企业可能想用，但两边政府都在算更大的账`
- Any long, full-sentence narration query.

## Output Format

After gathering materials, report:

1. `visual_brief_path` if a brief file was written, or inline visual brief summary.
2. `material_root`: the created folder.
3. `scene_asset_summary`: compact list of each scene and selected local files.
4. `sources_path`: path to `sources.md`.
5. `gaps_or_blockers`: scenes with fewer than 2 assets, blocked downloads, unclear licensing, or weak relevance.

When useful, write `material/<topic>/visual_brief.md` before downloading so the search plan can be inspected and reused.

## Baidu Images Handling

When using Baidu Images:

- Start from `https://image.baidu.com/` and search the scene's confirmed short queries.
- Prefer images whose thumbnail clearly matches the `subject`, `action_or_scene`, and `visual_type`.
- Open the result/source page when possible; save the original source URL, not only the Baidu thumbnail URL.
- If only the Baidu image result URL is available, record that limitation in `sources.md`.
- Avoid obvious watermarks, low-resolution thumbnails, duplicated reposts, and images unrelated to the exact scene claim.
- Treat licensing as unknown unless the source page clearly states otherwise. Mark `license or usage note` as `unknown; verify before publishing`.
- Do not imply official endorsement from Baidu image results; they are discovery results, not proof of usage rights.

## Quality Checks

Before finalizing:

- Verify each scene folder exists.
- Verify each scene has 2-5 selected materials, or explain why not.
- Verify every scene has a visual brief with subject, action/scene, visual type, mood/use, and query groups.
- Verify no full narration paragraph was used as a search query.
- Verify saved files are under `material/<topic>/s###/`.
- Verify `sources.md` includes every selected asset.
- Verify Baidu Images assets include the source/original page URL when available and a license-risk note.
- Verify file names use scene index prefixes.
- Verify assets are visually aligned with the exact scene text.
