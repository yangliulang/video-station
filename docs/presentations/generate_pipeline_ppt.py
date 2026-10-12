#!/usr/bin/env python3
"""Generate video-work production workflow PPT."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

OUT = Path(__file__).resolve().parent / "video-work-production-workflow.pptx"

SLIDES = [
    {
        "title": "video-work 口播成片生产流程",
        "bullets": [
            "起稿 → 审稿 → 确认 → GUI 加载 → 远程口播 → 对口型底片 → 成片渲染",
            "适用：scene/*.json5 + Web Studio + MiniMax TTS + LongCat + 管线合成",
            "文档位置：docs/presentations/",
        ],
        "note": "培训 / 交接用；按钮名称与 gui/web-studio 界面一致。",
    },
    {
        "title": "全流程总览（两大阶段）",
        "bullets": [
            "【内容阶段】Cursor Agent + Skills：选题、口播、分镜 JSON5、审校定稿",
            "【生产阶段】Web Studio GUI：加载模版 → TTS → LongCat → 底片 → 钩子 → 全流程渲染",
            "关键产物：scene/<date>_<topic>.json5、voice/<stem>_sNNN.mp3、longcat_stitched.mp4、output/.../video.mp4",
        ],
    },
    {
        "title": "阶段一 · 起稿（Draft）",
        "bullets": [
            "Skill：trending-topic-scene-script — 热点选题、素材调研、口播稿、scene JSON5",
            "Skill：oral-script-style — 项目口播风格、3 秒钩子、抖音节奏（写作/改稿时）",
            "输出：scene/YYYY-MM-DD_<slug>_spoken_script.md + scene/YYYY-MM-DD_<slug>.json5",
            "分镜规则：每镜一个叙事 beat（约 30–90 秒）；首镜/尾镜含 bridge_after",
            "勿覆盖模板：scene/pipeline_scene_template.json5 只读参考",
        ],
        "note": "触发：/trending-topic-scene-script 或描述「写热点口播+分镜」。",
    },
    {
        "title": "阶段二 · 审稿（Review）",
        "bullets": [
            "Skill：spoken-script-review — 语境连贯、逻辑、口语化、抖音完播/互动结构",
            "Skill：chige-topic-logic-check — 池哥选题逻辑专题终检（仅相关选题）",
            "Skill：scene-material-search — 按分镜提取 B-roll 检索词（可选，渲染前）",
            "审稿默认只出报告；改稿需用户确认后再写入 scene 文件",
            "检查：埋雷/树敌/递刀、合规表述、口播时长（约 6–10 分钟）",
        ],
        "note": "触发：「审一下口播稿」「spoken-script-review」。",
    },
    {
        "title": "阶段三 · 确认定稿（Confirm）",
        "bullets": [
            "人工确认：口播文字、分镜数量、output_name、minimax 语速/情感",
            "确认 JSON5 根字段：canvas、disclaimer、background（暂可占位）、hooks_defaults",
            "定稿标志：scene/*.json5 与 *_spoken_script.md 内容一致、可进入 GUI",
            "可选：scene-material-search 产出 *_material_keywords.md 供素材检索",
        ],
    },
    {
        "title": "阶段四 · 启动 Web Studio 并加载模版",
        "bullets": [
            "启动：python3 gui/web-studio/server.py → http://127.0.0.1:8765",
            "左栏「scene 模版」下拉 → 点击【加载】读入 scene/*.json5",
            "步骤一：配置 MiniMax 远程音色 voice_id、语速 speed、情感 emotion",
            "可选勾选「本机 TTS」做 cheap 试跑（local_tts_debug）",
            "保存：应用分镜并编辑 / 保存钩子默认配置 / 保存背景配置",
        ],
    },
    {
        "title": "阶段五 · 远程渲染口播声音（TTS）",
        "bullets": [
            "右栏点击【渲染全部分镜（全流程）】→ 管线先生成 voice/<stem>_sNNN.mp3",
            "或 CLI：python3 scripts/render_from_template.py scene/xxx.json5 --skip-render",
            "凭证：account/minimax.env（MINIMAX_TTS_VOICE_ID 等）",
            "缓存：voice/_cache；分镜可选 tts_text 覆盖发音",
            "★ 必做：逐镜试听 voice 文件，确认语速、情感、断句无误后再进 LongCat",
        ],
        "note": "声音不对 → 改 minimax 参数或口播 text，重新 TTS。",
    },
    {
        "title": "阶段六 · LongCat 对口型底片（参考图 + 分镜声音）",
        "bullets": [
            "前置：voice/<stem>_sNNN.mp3 已全部存在",
            "WaveSpeed · LongCat 面板：上传【参考图】+ 单镜试跑，或走批量",
            "批量流程：【刷新计划】→【开始批量渲染】/【异步批量提交】→ 等待远端完成",
            "每镜截取源口播开头 ≤15s 提交 WaveSpeed；下载 sNNN/*.mp4",
            "【拼接成片】→ material/longcat_batch/<stem>/longcat_stitched.mp4",
        ],
        "note": "API Key：account/wavespeed.env → WAVESPEED_API_KEY",
    },
    {
        "title": "阶段七 · 底片入库 + 钩子/热词",
        "bullets": [
            "步骤四 · 视频背景 background.media 指向 longcat_stitched.mp4 → 保存",
            "全镜渲染时按 sNNN 时间轴定位底片段；口型与 voice 时长线性对齐",
            "步骤二 · hooks_defaults；分镜区【插入钩子】【管理 hooks 配置】",
            "正文：<hook id=\"...\">...</hook> + scenes[].hooks 配置",
            "可选：编辑热词 hotwords、bridge_after（首/尾镜过渡片）",
        ],
    },
    {
        "title": "阶段八 · 全流程渲染成片",
        "bullets": [
            "确认 background、hooks、字幕、disclaimer、global_brand 已保存到磁盘",
            "右栏【渲染全部分镜（全流程）】→ POST /api/render mode=full",
            "管线：TTS（或复用 voice）→ 底片 + 字幕 + 钩子 + 品牌 → ffmpeg 合成",
            "输出：output/<date>/<slug>/video.mp4（由 output_name 决定）",
            "调试：单镜试跑 → _studio_debug/scene_NNN.mp4 →【全镜拼接成片】",
        ],
    },
    {
        "title": "Skill 速查表",
        "bullets": [
            "trending-topic-scene-script — 热点选题 + 口播 + JSON5 分镜",
            "oral-script-style — 口播风格 / 钩子 / 节奏（写稿改稿）",
            "spoken-script-review — 定稿前审校（逻辑 + 抖音结构）",
            "chige-topic-logic-check — 池哥选题逻辑终检（专题）",
            "scene-material-search — 分镜 B-roll 关键词（可选）",
        ],
    },
    {
        "title": "关键路径与检查清单",
        "bullets": [
            "scene/2026-06-14_foo.json5",
            "voice/2026-06-14_foo_s001.mp3 … sNNN",
            "material/longcat_batch/2026-06-14_foo/longcat_stitched.mp4",
            "output/2026-06-14/foo/video.mp4",
            "渲染前：docs/PREFLIGHT_CHECKS.md；分镜拆分：docs/TEXT_SPLITTING_RULES.md",
        ],
        "note": "详细 GUI 说明：docs/CONFIG_STUDIO.md",
    },
]


def add_slide(prs: Presentation, data: dict) -> None:
    layout = prs.slide_layouts[1]  # title and content
    slide = prs.slides.add_slide(layout)
    slide.shapes.title.text = data["title"]

    body = slide.placeholders[1].text_frame
    body.clear()
    for i, bullet in enumerate(data["bullets"]):
        p = body.paragraphs[0] if i == 0 else body.add_paragraph()
        p.text = bullet
        p.level = 0
        p.font.size = Pt(20)
        p.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    if data.get("note"):
        left, top, width, height = Inches(0.5), Inches(6.2), Inches(9), Inches(0.8)
        box = slide.shapes.add_textbox(left, top, width, height)
        tf = box.text_frame
        tf.text = data["note"]
        tf.paragraphs[0].font.size = Pt(14)
        tf.paragraphs[0].font.color.rgb = RGBColor(0x66, 0x66, 0x66)
        tf.paragraphs[0].font.italic = True


def main() -> None:
    prs = Presentation()
    prs.slide_width = Inches(10)
    prs.slide_height = Inches(7.5)

    # Title slide
    title_slide = prs.slides.add_slide(prs.slide_layouts[0])
    title_slide.shapes.title.text = "video-work 口播成片生产流程"
    subtitle = title_slide.placeholders[1]
    subtitle.text = "起稿 · 审稿 · 确认 · GUI 远程渲染\n2026-06-14"

    for slide in SLIDES[1:]:
        add_slide(prs, slide)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    main()
