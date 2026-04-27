#!/usr/bin/env python3
"""
口播视频流水线 · 阶段一「起盘」：按根模板生成主题目录、分镜 JSON、素材占位，并可触发渲染。

推荐流程（talking-head）：先用 Agent 按 docs/TALKING_HEAD_STYLE_RULES.md 将报告改写成
口播稿，保存为 spoken_script.md，再运行本脚本拆 scene。

用法示例（在 video-work/ 下）：
  # 默认：从口播稿拆 scene（推荐）
  python3 scripts/topic/pipeline_04_scaffold_topic.py --date 2026-04-03 \\
    --spoken-file ./my_spoken_script.md \\
    --report-file ./original_report.txt --render

  # 仅用研究报告、保留原文口播（不调用模型、不做规则口语化）
  python3 scripts/topic/pipeline_04_scaffold_topic.py --date 2026-04-03 \\
    --report-text "研究报告正文..." --style verbatim --render
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date as date_cls
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[2]

sys.path.insert(0, str(_SCRIPTS_DIR / "common"))

from load_json_config import dump_json_config, load_json_config
from pexels_search import pexels_search
TEMPLATE_PATH = ROOT / "scene" / "pipeline_scene_template.json5"
FFMPEG_FULL = Path("/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg")
DEFAULT_WIDTH = 1080
DEFAULT_HEIGHT = 1920
MAX_SCENE_CHARS = 220
MIN_SCENE_CHARS = 45
HEADING_RE = re.compile(
    r"^(?:[一二三四五六七八九十百零]+[、.．]|[0-9]+[、.．]|结论|总结|小结|核心观点|核心结论)"
)
PALETTES = [
    ("#07111F", "#0EA5E9", "#E0F2FE"),
    ("#1A102C", "#A855F7", "#F3E8FF"),
    ("#111827", "#F59E0B", "#FEF3C7"),
    ("#0B1B17", "#10B981", "#D1FAE5"),
    ("#2A120D", "#F97316", "#FFEDD5"),
    ("#0F172A", "#F43F5E", "#FFE4E6"),
]
ZH_SLUG_HINTS: list[tuple[str, str]] = [
    ("全球", "global"),
    ("中国", "china"),
    ("美国", "us"),
    ("欧洲", "europe"),
    ("亚洲", "asia"),
    ("加密货币", "crypto"),
    ("加密", "crypto"),
    ("数字资产", "digital-assets"),
    ("稳定币", "stablecoin"),
    ("比特币", "bitcoin"),
    ("以太坊", "ethereum"),
    ("市场", "market"),
    ("行业", "industry"),
    ("热点", "hotspots"),
    ("趋势", "trends"),
    ("观察", "watch"),
    ("监管", "regulation"),
    ("合规", "compliance"),
    ("机构", "institutional"),
    ("支付", "payments"),
    ("托管", "custody"),
    ("安全", "security"),
    ("风险", "risk"),
    ("交易", "trading"),
    ("资金流", "flows"),
    ("资金", "capital"),
    ("基金", "funds"),
    ("银行", "banking"),
    ("ETF", "etf"),
    ("发展", "development"),
    ("升级", "upgrade"),
    ("转型", "transition"),
    ("机车", "motorcycle"),
    ("摩托", "motorcycle"),
    ("汽车", "auto"),
    ("新能源", "new-energy"),
    ("电动车", "ev"),
    ("芯片", "chips"),
    ("半导体", "semiconductor"),
    ("人工智能", "ai"),
    ("大模型", "llm"),
    ("机器人", "robotics"),
    ("研究", "research"),
    ("简报", "brief"),
    ("报告", "report"),
]
SLUG_STOPWORDS = {"report", "brief", "research", "watch"}
SCENE_HEADER_RE = re.compile(
    r"^###\s*Scene\s+0*(\d+)\s*$", re.MULTILINE | re.IGNORECASE
)
SECTION_KEYWORDS = (
    "引言",
    "起步",
    "萌芽",
    "技术引进",
    "发展阶段",
    "快速发展",
    "突破阶段",
    "市场竞争",
    "转型升级",
    "现象",
    "里程碑",
    "历史性突破",
    "背景与意义",
    "市场反响",
    "社会影响",
    "品牌联动",
    "现状分析",
    "产业规模",
    "技术实力",
    "市场特点",
    "挑战",
    "机遇",
    "未来趋势",
    "技术创新",
    "品牌建设",
    "市场拓展",
    "结语",
    "总结",
)
FORMAL_REPLACEMENTS = [
    ("本报告将系统梳理", "如果把这条线完整捋一遍"),
    ("这一时期", "那个阶段"),
    ("近年来", "这几年"),
    ("目前", "现在"),
    ("并非偶然", "不是偶然"),
    ("标志着", "这也说明"),
    ("意味着", "其实意味着"),
    ("具有里程碑式的意义", "这件事非常关键"),
    ("形成了完善的生产、开发、营销体系", "已经把生产、研发和销售链路基本做起来了"),
    ("取得了显著进步", "已经有了很明显的进步"),
    ("更加注重", "开始更重视"),
    ("加大研发投入", "把研发继续往上提"),
    ("从\"中国制造\"向\"中国创造\"转型", "开始从会生产，走向更会做自己的技术和品牌"),
    ("初步展现了\"中国制造\"的实力", "开始真正把中国制造的能力打出来"),
]


@dataclass
class SceneSpec:
    index: int
    kind: str
    title: str
    text: str
    folder_name: str
    image_name: str
    image_rel: str
    search_keywords: str = ""
    source_url: str = "N/A"
    license_note: str = "基于研究报告正文在本地自动生成的标题卡"
    source_kind: str = "generated-card"


def ffmpeg_bin() -> str:
    if FFMPEG_FULL.is_file():
        return str(FFMPEG_FULL)
    return "ffmpeg"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="根据根模板自动创建主题分镜 JSON，并可直接执行渲染。"
    )
    parser.add_argument("--date", default=str(date_cls.today()), help="主题日期，格式 YYYY-MM-DD")
    parser.add_argument("--slug", help="主题英文 slug；如不传则自动生成")
    parser.add_argument("--title", help="主题标题；如不传则从正文首行推断")
    parser.add_argument("--report-file", help="研究报告纯文本文件路径（与 --spoken-file 同用时写入 report.txt）")
    parser.add_argument("--report-text", help="直接传入研究报告正文")
    parser.add_argument(
        "--spoken-file",
        help=(
            "已写好的口播稿（Markdown，推荐含 ### Scene 001 分段；"
            "或由 Agent 按 TALKING_HEAD_STYLE_RULES.md 生成）。"
            "提供时以此拆 scene，不再对正文做内置规则口语化。"
        ),
    )
    parser.add_argument(
        "--style",
        choices=("verbatim", "heuristic", "conversational"),
        default="verbatim",
        help=(
            "与 --report-text/--report-file 联用：verbatim=按段落拆原文；"
            "heuristic=旧版基于关键词/替换规则的口语化（易带报告结构偏见，不推荐）；"
            "conversational 已弃用，等同于 heuristic。"
        ),
    )
    parser.add_argument(
        "--materials",
        choices=("auto", "cards"),
        default="auto",
        help="素材模式：auto 会优先尝试公共图，失败则回退标题卡；cards 只生成卡片",
    )
    parser.add_argument("--render", action="store_true", help="创建完成后立即运行 scripts/render/pipeline_07_render_video.py")
    return parser.parse_args()


def read_report_text(args: argparse.Namespace) -> str:
    text = args.report_text
    if args.report_file:
        text = Path(args.report_file).read_text(encoding="utf-8")
    if not text:
        raise SystemExit("必须提供 --report-text 或 --report-file")
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise SystemExit("研究报告正文为空")
    return text


def resolve_style_flag(style: str) -> str:
    """Map deprecated --style conversational -> heuristic."""
    if style == "conversational":
        print(
            "警告: --style conversational 已弃用，将按 heuristic 处理。"
            " talking-head 推荐：Agent 改写成口播稿后使用 --spoken-file；"
            " 若要坚持原文请用 --style verbatim。",
            file=sys.stderr,
        )
        return "heuristic"
    return style


def parse_spoken_script_content(text: str) -> tuple[str, list[str]]:
    """从 Agent 口播稿中解析标题与各 scene 正文（支持 ### Scene NNN 或空行分段）。"""
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return "", []

    title = ""
    lines = text.splitlines()
    if lines:
        first = lines[0].strip()
        if first.startswith("# "):
            title = first[2:].strip()
        elif first.startswith("#"):
            title = first.lstrip("#").strip()

    matches = list(SCENE_HEADER_RE.finditer(text))
    blocks: list[str] = []
    if matches:
        for idx, m in enumerate(matches):
            start = m.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
            chunk = text[start:end].strip()
            kept: list[str] = []
            for line in chunk.splitlines():
                s = line.strip()
                if s.startswith("## ") and "scene" not in s.lower():
                    continue
                kept.append(line)
            chunk = "\n".join(kept).strip()
            chunk = re.sub(r"\s+", " ", chunk).strip()
            if chunk:
                blocks.append(chunk)
        if blocks:
            return title or derive_title(blocks[0]), blocks

    body = text
    if title:
        n = text.find("\n")
        body = text[n + 1 :] if n != -1 else ""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", body) if p.strip()]
    cleaned: list[str] = []
    for p in paragraphs:
        if p.lstrip().startswith("#"):
            continue
        one_line = re.sub(r"\s+", " ", p).strip()
        if one_line:
            cleaned.append(one_line)
    if not cleaned:
        fallback = re.sub(r"\s+", " ", body).strip()
        if fallback:
            cleaned = [fallback]
    return title or (derive_title(cleaned[0]) if cleaned else ""), cleaned


def normalize_report_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    cleaned: list[str] = []
    blank = False
    last_non_empty = ""
    for line in lines:
        if not line:
            if cleaned and not blank:
                cleaned.append("")
            blank = True
            continue
        if line == last_non_empty:
            continue
        cleaned.append(line)
        blank = False
        last_non_empty = line
    return "\n".join(cleaned).strip()


def derive_title(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return "未命名主题"
    first = lines[0]
    if len(first) <= 40 or HEADING_RE.match(first):
        return first
    sentence = re.split(r"[。！？!?]", first)[0].strip()
    if sentence:
        return sentence[:28]
    return first[:28]


def normalize_slug(raw: str) -> str:
    slug = raw.strip().lower()
    slug = re.sub(r"[^a-z0-9-]+", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    return slug


def title_to_keyword_slug(title: str) -> str:
    candidates: list[str] = []
    lowered = title.lower()
    ascii_words = re.findall(r"[a-z0-9]+", lowered)
    for word in ascii_words:
        if word.isdigit():
            continue
        if len(word) <= 2 and word.isdigit():
            continue
        if len(word) == 4 and word.startswith(("19", "20")):
            continue
        if word not in candidates:
            candidates.append(word)
    for needle, slug in ZH_SLUG_HINTS:
        if needle in title and slug not in candidates:
            candidates.append(slug)

    if not candidates:
        return ""

    filtered: list[str] = []
    for idx, token in enumerate(candidates):
        if token in SLUG_STOPWORDS and filtered:
            continue
        if token.isdigit():
            continue
        if token not in filtered:
            filtered.append(token)
        if len(filtered) >= 6:
            break
    return "-".join(filtered)


def derive_slug(title: str, explicit_slug: str | None) -> str:
    if explicit_slug:
        slug = normalize_slug(explicit_slug)
        if slug:
            return slug
    keyword_slug = normalize_slug(title_to_keyword_slug(title))
    if keyword_slug:
        return keyword_slug
    ascii_words = re.findall(r"[A-Za-z0-9]+", title.lower())
    if ascii_words:
        return normalize_slug("-".join(ascii_words[:8]))
    digest = hashlib.sha1(title.encode("utf-8")).hexdigest()[:8]
    return f"topic-{digest}"


def is_heading_only(block: str) -> bool:
    block = block.strip()
    if not block:
        return False
    if len(block) > 24:
        return False
    return bool(HEADING_RE.match(block))


def split_inline_headings(text: str) -> list[str]:
    matches = list(
        re.finditer(
            r"(?:^|\n)([一二三四五六七八九十百零]+[、.．][^\n]*|[0-9]+[、.．][^\n]*|结论[^\n]*|总结[^\n]*)",
            text,
        )
    )
    if not matches:
        return [text]
    blocks: list[str] = []
    start = 0
    for idx, match in enumerate(matches):
        if match.start() > start:
            prefix = text[start:match.start()].strip()
            if prefix:
                blocks.append(prefix)
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        block = text[match.start():end].strip()
        if block:
            blocks.append(block)
        start = end
    return blocks


def extract_blocks(text: str, title: str) -> list[str]:
    raw_blocks = [block.strip() for block in re.split(r"\n\s*\n", text) if block.strip()]
    if len(raw_blocks) <= 1:
        raw_blocks = split_inline_headings(text)
    blocks: list[str] = []
    pending_heading = ""
    for block in raw_blocks:
        if block == title:
            continue
        if is_heading_only(block):
            pending_heading = block
            continue
        merged = f"{pending_heading} {block}".strip() if pending_heading else block
        pending_heading = ""
        merged = re.sub(r"\s+", " ", merged).strip()
        if merged.startswith(title):
            merged = merged[len(title):].strip()
        if merged:
            blocks.append(merged)
    return blocks


def split_heading_and_body(block: str) -> tuple[str, str]:
    block = re.sub(r"\s+", " ", block).strip()
    if not block:
        return "", ""
    parts = block.split(" ", 1)
    if len(parts) == 2:
        heading, body = parts[0].strip(), parts[1].strip()
        if (
            len(heading) <= 28
            and (is_heading_only(heading) or any(keyword in heading for keyword in SECTION_KEYWORDS))
        ):
            return heading, body
    return "", block


def clean_heading_text(heading: str) -> str:
    heading = heading.strip()
    heading = re.sub(r"^[一二三四五六七八九十百零0-9]+[、.．]\s*", "", heading)
    return heading.strip("：: ")


def spoken_topic_name(title: str) -> str:
    name = re.sub(r"（.*?）", "", title).strip()
    name = re.sub(r"(研究报告|热点分析|热点解读|深度解读|简报|观察|分析)$", "", name).strip()
    return name or title


def rewrite_formal_phrases(text: str) -> str:
    out = text
    for old, new in FORMAL_REPLACEMENTS:
        out = out.replace(old, new)
    out = out.replace("，并", "，而且")
    out = out.replace("同时，", "而且，")
    out = out.replace("值得注意的是", "要注意的是")
    out = out.replace("由此可见", "换句话说")
    out = out.replace("可以看出", "你能看到")
    out = out.replace("未来，中国机车工业将继续", "接下来，中国机车工业大概率还会继续")
    return re.sub(r"\s+", " ", out).strip()


def strip_structural_labels(text: str) -> str:
    labels = (
        "引言",
        "历史性突破",
        "背景与意义",
        "市场反响与社会影响",
        "品牌联动效应",
        "产业规模",
        "技术实力",
        "市场特点",
        "面临挑战",
        "发展机遇",
        "技术创新",
        "品牌建设",
        "市场拓展",
        "结语",
    )
    out = text
    for label in labels:
        out = re.sub(rf"(^|[。！？!?；;，,\s]){re.escape(label)}(?=[：:\s])", r"\1", out)
    return re.sub(r"\s+", " ", out).strip()


def split_numbered_items(text: str) -> list[str]:
    items = re.findall(r"(?:^|\s)(?:\d+[.、]|[-*])\s*(.+?)(?=(?:\s(?:\d+[.、]|[-*])\s)|$)", text)
    cleaned: list[str] = []
    for item in items:
        value = re.sub(r"\s+", " ", item).strip(" ;；。")
        if value:
            cleaned.append(value)
    return cleaned


def summarize_list_items(items: list[str]) -> str:
    if not items:
        return ""
    spoken_items = []
    for item in items[:4]:
        spoken = item.replace("：", "，").replace(":", "，")
        spoken = re.sub(r"\s+", " ", spoken).strip("，。 ")
        spoken_items.append(spoken)
    if len(spoken_items) == 1:
        return f"简单说，重点其实就这一条：{spoken_items[0]}。"
    return f"简单说，重点可以归成{len(spoken_items)}点：{'；'.join(spoken_items)}。"


def conversational_prefix(index: int, total: int, heading: str, topic_title: str) -> str:
    heading_text = clean_heading_text(heading)
    topic_name = spoken_topic_name(topic_title)
    if index == 0:
        return f"很多人最近重新开始聊{topic_name}，往往是被最新热点带起来的。"
    if "引言" in heading_text:
        return "先说结论，这件事之所以值得单独讲，不是因为它突然火了。"
    if "起步" in heading_text or "萌芽" in heading_text:
        return "先从最早的起步阶段说起。"
    if "技术引进" in heading_text:
        return "接下来真正把行业往前推了一大步的，是技术开始往里走。"
    if "快速发展" in heading_text or "突破阶段" in heading_text:
        return "再往后看，整个行业就进入明显提速阶段了。"
    if "市场竞争" in heading_text or "转型升级" in heading_text:
        return "到了下一阶段，竞争重点其实已经变了。"
    if "里程碑" in heading_text or "历史性突破" in heading_text or "现象" in heading_text:
        return "最值得单独拎出来讲的，就是这次张雪机车的突破。"
    if "背景与意义" in heading_text:
        return "这件事为什么重要，可以再往下看一层。"
    if "市场反响" in heading_text or "社会影响" in heading_text:
        return "更直接的变化，其实已经在市场端体现出来了。"
    if "品牌联动" in heading_text:
        return "而且这次事件的外溢效应，还不只停留在机车圈。"
    if "现状分析" in heading_text or "产业规模" in heading_text or "技术实力" in heading_text or "市场特点" in heading_text:
        return "如果把镜头拉回现在，会发现这个行业已经不是早年的样子了。"
    if "挑战" in heading_text:
        return "但话说回来，问题也不是没有。"
    if "机遇" in heading_text:
        return "不过机会也同样在变多。"
    if "未来趋势" in heading_text or "技术创新" in heading_text or "品牌建设" in heading_text or "市场拓展" in heading_text:
        return "再往后看，真正值得盯的就是接下来这几条线。"
    if "结语" in heading_text or index == total - 1:
        return "所以说到底，这件事真正说明的问题是"
    return "再往下看一层，你会发现"


def rewrite_block_conversational(block: str, index: int, total: int, topic_title: str) -> str:
    heading, body = split_heading_and_body(block)
    body = rewrite_formal_phrases(body or block)
    body = body.replace(topic_title, "")
    body = strip_structural_labels(body)
    body = re.sub(r"\s+", " ", body).strip("，。 ")

    if not body:
        return ""

    list_items = split_numbered_items(body)
    if list_items:
        prefix_part = re.split(r"(?:^|\s)(?:\d+[.、]|[-*])\s*", body, maxsplit=1)[0].strip(" ：:")
        prefix_part = re.split(r"[。！？!?]", prefix_part)[0].strip()
        list_summary = summarize_list_items(list_items)
        body = f"{prefix_part}。{list_summary}" if prefix_part and prefix_part != clean_heading_text(heading) else list_summary

    sentences = [piece.strip() for piece in re.findall(r"[^。！？!?]+[。！？!?]?", body) if piece.strip()]
    if not sentences:
        sentences = [body]

    compact = []
    for sentence in sentences[:2]:
        trimmed = sentence.strip()
        if trimmed:
            compact.append(trimmed.rstrip("。！？!?"))
    core = "。".join(compact).strip("。 ")
    if core:
        core += "。"

    prefix = conversational_prefix(index, total, heading, topic_title).strip()
    if prefix and not prefix.endswith(("。", "？", "！")):
        prefix += "。"

    if heading and clean_heading_text(heading) not in {"引言", "结语"} and clean_heading_text(heading) not in core:
        return f"{prefix}{clean_heading_text(heading)}这条线，其实特别能说明问题。{core}".strip()
    return f"{prefix}{core}".strip()


def prepare_spoken_blocks(text: str, title: str, style: str) -> list[str]:
    blocks = extract_blocks(text, title)
    if style == "verbatim":
        return blocks
    if style != "heuristic":
        raise SystemExit(f"未知 style: {style}")
    spoken_blocks: list[str] = []
    for idx, block in enumerate(blocks):
        rewritten = rewrite_block_conversational(block, idx, len(blocks), title)
        if rewritten:
            spoken_blocks.append(rewritten)
    return spoken_blocks


def split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    parts = [part.strip() for part in re.split(r"(?<=[，；：,:])", sentence) if part.strip()]
    if len(parts) <= 1:
        parts = [sentence[i:i + max_chars] for i in range(0, len(sentence), max_chars)]
    chunks: list[str] = []
    current = ""
    for part in parts:
        if current and len(current) + len(part) > max_chars:
            chunks.append(current.strip())
            current = part
        else:
            current += part
    if current.strip():
        chunks.append(current.strip())
    return chunks


def split_block(block: str, max_chars: int = MAX_SCENE_CHARS, min_chars: int = MIN_SCENE_CHARS) -> list[str]:
    sentences = [
        piece.strip()
        for piece in re.findall(r"[^。！？!?；;]+[。！？!?；;]?", block)
        if piece.strip()
    ]
    if not sentences:
        sentences = [block.strip()]

    normalized_sentences: list[str] = []
    for sentence in sentences:
        if len(sentence) > max_chars:
            normalized_sentences.extend(split_long_sentence(sentence, max_chars))
        else:
            normalized_sentences.append(sentence)

    chunks: list[str] = []
    current = ""
    for sentence in normalized_sentences:
        if not current:
            current = sentence
            continue
        if len(current) + len(sentence) <= max_chars:
            current += sentence
            continue
        if len(current) < min_chars and chunks:
            chunks[-1] += current
        else:
            chunks.append(current.strip())
        current = sentence
    if current.strip():
        if len(current) < min_chars and chunks:
            chunks[-1] += current
        else:
            chunks.append(current.strip())
    return [chunk for chunk in chunks if chunk.strip()]


def infer_scene_title(text: str, index: int) -> str:
    cleaned = re.sub(r"^[一二三四五六七八九十百零0-9]+[、.．]\s*", "", text).strip()
    first_clause = re.split(r"[。！？!?；;]", cleaned)[0].strip()
    first_clause = re.sub(r"[，、,:：]", " ", first_clause)
    first_clause = re.sub(r"\s+", " ", first_clause).strip()
    if len(first_clause) > 20:
        return first_clause[:20]
    if first_clause:
        return first_clause
    return f"Scene {index:02d}"


def infer_scene_kind(index: int, total: int, title: str) -> str:
    if index == 1:
        return "hook"
    if index == 2:
        return "background"
    if index == total:
        return "outlook"
    if "结论" in title or "总结" in title:
        return "conclusion"
    return f"scene_{index:02d}"


def dedupe_keep_order(items: list[str]) -> list[str]:
    out: list[str] = []
    for item in items:
        normalized = re.sub(r"\s+", " ", item).strip()
        if normalized and normalized not in out:
            out.append(normalized)
    return out


def matched_hint_slugs(text: str) -> list[str]:
    return dedupe_keep_order([slug for needle, slug in ZH_SLUG_HINTS if needle in text])


def extract_search_keywords(scene: SceneSpec, topic_title: str) -> list[str]:
    keywords: list[str] = []
    english_hints = matched_hint_slugs(scene.title + " " + scene.text + " " + topic_title)

    if "bitcoin" in english_hints and "etf" in english_hints:
        keywords.append("Bitcoin ETF")
    if "stablecoin" in english_hints and "payments" in english_hints:
        keywords.append("stablecoin payments")
    if "crypto" in english_hints and "regulation" in english_hints:
        keywords.append("crypto regulation")
    if "us" in english_hints and "crypto" in english_hints and "regulation" in english_hints:
        keywords.append("US crypto regulation")

    if english_hints:
        keywords.append(" ".join(english_hints[:3]))

    english_phrases = re.findall(r"\b[A-Za-z][A-Za-z0-9.+-]{1,}\b", scene.text)
    acronyms = [token for token in english_phrases if any(ch.isupper() for ch in token)]
    keywords.extend(acronyms[:3])

    core_cjk = re.findall(r"(比特币|以太坊|稳定币|加密货币|加密|美国|监管|支付|托管|安全|风险|机构|市场|机车|摩托车|汽车|芯片|半导体|机器人)", scene.text)
    keywords.extend(core_cjk[:4])

    if scene.title:
        keywords.append(scene.title)
    keywords.append(topic_title)
    return dedupe_keep_order(keywords)[:8]


def fetch_json(url: str) -> dict:
    request = Request(url, headers={"User-Agent": "openclaw-video-work/1.0"})
    with urlopen(request, timeout=12) as response:
        data = response.read()
    return json.loads(data.decode("utf-8"))


def wikipedia_image_result(query: str, language: str) -> tuple[str, str] | None:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": 5,
        "prop": "pageimages|info",
        "inprop": "url",
        "piprop": "thumbnail",
        "pithumbsize": 1600,
    }
    api_url = f"https://{language}.wikipedia.org/w/api.php?{urlencode(params)}"
    try:
        payload = fetch_json(api_url)
    except Exception:
        return None
    pages = list(payload.get("query", {}).get("pages", {}).values())
    pages.sort(key=lambda page: page.get("index", 9999))
    for page in pages:
        thumb = page.get("thumbnail", {}).get("source")
        page_url = page.get("fullurl")
        if thumb and page_url:
            return thumb, page_url
    return None


def commons_image_result(query: str) -> tuple[str, str] | None:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": query,
        "gsrnamespace": 6,
        "gsrlimit": 5,
        "prop": "imageinfo|info",
        "inprop": "url",
        "iiprop": "url",
        "iiurlwidth": 1600,
    }
    api_url = f"https://commons.wikimedia.org/w/api.php?{urlencode(params)}"
    try:
        payload = fetch_json(api_url)
    except Exception:
        return None
    pages = list(payload.get("query", {}).get("pages", {}).values())
    pages.sort(key=lambda page: page.get("index", 9999))
    for page in pages:
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        image_url = infos[0].get("thumburl") or infos[0].get("url")
        page_url = page.get("fullurl")
        if image_url and page_url:
            return image_url, page_url
    return None


def download_binary(url: str, output_path: Path) -> bool:
    request = Request(url, headers={"User-Agent": "openclaw-video-work/1.0"})
    try:
        with urlopen(request, timeout=20) as response:
            data = response.read()
    except Exception:
        return False
    if not data:
        return False
    output_path.write_bytes(data)
    return True


def maybe_fetch_public_image(
    scene: SceneSpec,
    topic_title: str,
    output_path: Path,
    enabled: bool,
) -> None:
    scene.search_keywords = " / ".join(extract_search_keywords(scene, topic_title))
    if not enabled:
        return

    queries = extract_search_keywords(scene, topic_title)
    try:
        candidates = pexels_search(kind="image", keywords=queries, per_term_limit=5)
    except Exception:
        return
    for candidate in candidates:
        if download_binary(candidate["direct_url"], output_path):
            scene.source_url = candidate["page_url"]
            scene.license_note = (
                "自动抓取自 Pexels 公开图片；检索词可能经过中译英转换，需人工复核版权与适配性"
            )
            scene.source_kind = "pexels-photo"
            return


def wrap_text(text: str, max_units: int) -> str:
    lines: list[str] = []
    current = ""
    units = 0
    for ch in text:
        ch_units = 1 if ord(ch) > 127 else 0.6
        if current and units + ch_units > max_units:
            lines.append(current)
            current = ch
            units = ch_units
            continue
        current += ch
        units += ch_units
    if current:
        lines.append(current)
    return "\n".join(lines)


def find_font_file() -> Path | None:
    font_dirs = [
        Path.home() / "Library/Fonts",
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts"),
    ]
    candidates: list[Path] = []
    for font_dir in font_dirs:
        if not font_dir.exists():
            continue
        for pattern in ("*SourceHanSans*Heavy*.otf", "*SourceHanSans*Bold*.otf", "*SourceHanSans*.otf"):
            candidates.extend(sorted(font_dir.glob(pattern)))
    return candidates[0] if candidates else None


def _fallback_font_scan_by_name(query: str) -> Path | None:
    """无 fontconfig 时按文件名粗匹配（全小写、去空格），目录深度有限。"""
    q = query.strip().lower().replace(" ", "").replace("-", "")
    if not q:
        return None
    dirs: list[Path] = [
        Path.home() / "Library/Fonts",
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/System/Library/Fonts"),
        Path("/usr/share/fonts"),
        Path.home() / ".local" / "share" / "fonts",
    ]
    if sys.platform == "win32":
        windir = os.environ.get("WINDIR", r"C:\Windows")
        dirs.append(Path(windir) / "Fonts")
    seen: set[Path] = set()

    def scan(d: Path, depth: int) -> Path | None:
        if depth <= 0 or not d.is_dir():
            return None
        for pat in ("*.ttf", "*.otf", "*.ttc", "*.TTF", "*.OTF", "*.TTC"):
            for p in sorted(d.glob(pat)):
                if not p.is_file() or p in seen:
                    continue
                seen.add(p)
                stem = p.stem.lower().replace(" ", "").replace("-", "")
                if q in stem or stem in q:
                    return p.resolve()
        try:
            for sub in sorted(d.iterdir()):
                if sub.is_dir():
                    hit = scan(sub, depth - 1)
                    if hit is not None:
                        return hit
        except OSError:
            pass
        return None

    for font_dir in dirs:
        hit = scan(font_dir, 6)
        if hit is not None:
            return hit
    return None


def resolve_font_file_by_query(query: str) -> Path | None:
    """将字体族名/显示名解析为磁盘上的字体文件（优先 ``fc-match``，否则目录扫描）。"""
    q = str(query).strip()
    if not q:
        return None
    fc = shutil.which("fc-match")
    if fc:
        try:
            r = subprocess.run(
                [fc, "-f", "%{file}\n", q],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if r.returncode == 0 and r.stdout.strip():
                line = r.stdout.strip().split("\n")[0].strip()
                if line:
                    p = Path(line)
                    if p.is_file():
                        return p.resolve()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return _fallback_font_scan_by_name(q)


def ffmpeg_escape_path(path: Path) -> str:
    value = str(path)
    value = value.replace("\\", "\\\\").replace(":", r"\:")
    value = value.replace("'", r"\'")
    return value


def generate_card(output_path: Path, title: str, subtitle: str, palette_index: int) -> None:
    bg, accent, text_color = PALETTES[palette_index % len(PALETTES)]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    title_text = wrap_text(title.strip(), 12)
    subtitle_text = wrap_text(subtitle.strip(), 22)
    font_file = find_font_file()

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        title_file = tmp_path / "title.txt"
        subtitle_file = tmp_path / "subtitle.txt"
        title_file.write_text(title_text, encoding="utf-8")
        subtitle_file.write_text(subtitle_text, encoding="utf-8")

        title_draw = [
            "drawtext",
            "fontsize=100",
            f"fontcolor={text_color}",
            "line_spacing=20",
            f"textfile='{ffmpeg_escape_path(title_file)}'",
            "x=96",
            "y=360",
        ]
        subtitle_draw = [
            "drawtext",
            "fontsize=46",
            "fontcolor=white",
            "line_spacing=14",
            f"textfile='{ffmpeg_escape_path(subtitle_file)}'",
            "x=96",
            "y=1180",
        ]
        if font_file:
            title_draw.insert(1, f"fontfile='{ffmpeg_escape_path(font_file)}'")
            subtitle_draw.insert(1, f"fontfile='{ffmpeg_escape_path(font_file)}'")

        vf = ",".join(
            [
                f"drawbox=x=60:y=120:w={DEFAULT_WIDTH - 120}:h={DEFAULT_HEIGHT - 240}:color={accent}@0.16:t=fill",
                f"drawbox=x=60:y=120:w=10:h={DEFAULT_HEIGHT - 240}:color={accent}:t=fill",
                "drawbox=x=96:y=300:w=280:h=8:color=white@0.8:t=fill",
                ":".join(title_draw),
                ":".join(subtitle_draw),
            ]
        )
        cmd = [
            ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={bg}:s={DEFAULT_WIDTH}x{DEFAULT_HEIGHT}:d=1",
            "-frames:v",
            "1",
            "-vf",
            vf,
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            return

        fallback_cmd = [
            ffmpeg_bin(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={bg}:s={DEFAULT_WIDTH}x{DEFAULT_HEIGHT}:d=1",
            "-frames:v",
            "1",
            str(output_path),
        ]
        fallback = subprocess.run(fallback_cmd, capture_output=True, text=True)
        if fallback.returncode != 0:
            raise RuntimeError(result.stderr or fallback.stderr or "封面卡片生成失败")


def build_scene_specs(topic_dir_name: str, text_blocks: list[str]) -> list[SceneSpec]:
    chunks: list[str] = []
    for block in text_blocks:
        chunks.extend(split_block(block))

    scene_specs: list[SceneSpec] = []
    total = len(chunks)
    for idx, chunk in enumerate(chunks, start=1):
        kind = infer_scene_kind(idx, total, infer_scene_title(chunk, idx))
        folder_name = f"{idx:02d}_{kind}"
        image_name = f"{folder_name}.jpg"
        image_rel = f"material/{topic_dir_name}/{folder_name}/{image_name}"
        scene_specs.append(
            SceneSpec(
                index=idx,
                kind=kind,
                title=infer_scene_title(chunk, idx),
                text=chunk,
                folder_name=folder_name,
                image_name=image_name,
                image_rel=image_rel,
            )
        )
    return scene_specs


def write_scene_draft(path: Path, scenes: list[SceneSpec]) -> None:
    lines = ["# Scene Draft", ""]
    for scene in scenes:
        lines.extend(
            [
                f"## Scene {scene.index + 1:03d}",
                f"- 分镜类型：{scene.kind}",
                f"- 摘要：{scene.title}",
                f"- 素材：`{scene.folder_name}/{scene.image_name}`",
                "",
            ]
        )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_spoken_script(path: Path, title: str, blocks: list[str]) -> None:
    lines = [f"# {title}", "", "## Talking Head Script", ""]
    for idx, block in enumerate(blocks, start=1):
        lines.extend([f"### Scene {idx:03d}", block, ""])
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_sources(path: Path, title: str, scenes: list[SceneSpec]) -> None:
    lines = ["# Sources", ""]
    lines.extend(
        [
            "## Scene 001",
            f"- 文案摘要：{title}",
            "- 主素材文件：`00_cover/00_cover.jpg`",
            f"- 检索关键词：{title}",
            "- 来源 URL：N/A",
            "- 许可说明：基于研究报告正文在本地自动生成的封面卡",
            "",
        ]
    )
    for scene in scenes:
        lines.extend(
            [
                f"## Scene {scene.index + 1:03d}",
                f"- 文案摘要：{scene.title}",
                f"- 主素材文件：`{scene.folder_name}/{scene.image_name}`",
                f"- 检索关键词：{scene.search_keywords or scene.title}",
                f"- 来源 URL：{scene.source_url}",
                f"- 许可说明：{scene.license_note}",
                "",
            ]
        )
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_config(
    path: Path,
    template: dict,
    date_str: str,
    slug: str,
    title: str,
    topic_dir_name: str,
    scenes: list[SceneSpec],
) -> None:
    cfg = copy.deepcopy(template)
    cfg["output_name"] = f"{topic_dir_name}/{slug}_{date_str}.mp4"
    cfg.setdefault("tts", {})
    cfg["tts"]["lang_hint"] = f"{title} talking-head 自动起盘版"
    cfg["scenes"] = [
        {
            "text": title,
            "video": f"material/{topic_dir_name}/00_cover/00_cover.jpg",
        }
    ]
    for scene in scenes:
        cfg["scenes"].append({"text": scene.text, "video": scene.image_rel})
    dump_json_config(path, cfg)


def render_topic_config(config_path: Path) -> None:
    relative_config = config_path.relative_to(ROOT)
    cmd = [sys.executable, str(_SCRIPTS_DIR / "render" / "pipeline_07_render_video.py"), str(relative_config)]
    result = subprocess.run(cmd, cwd=ROOT, text=True)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def copy_platform_cover(date_str: str, slug: str, topic_dir: Path) -> None:
    output_dir = ROOT / "output" / f"{date_str}_{slug}"
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(topic_dir / "00_cover/00_cover.jpg", output_dir / f"{slug}_cover.jpg")


def main() -> None:
    args = parse_args()
    style = resolve_style_flag(args.style)

    if args.spoken_file:
        spoken_path = Path(args.spoken_file)
        if not spoken_path.is_file():
            raise SystemExit(f"找不到口播稿文件: {spoken_path}")
        spoken_raw = spoken_path.read_text(encoding="utf-8")
        parsed_title, blocks = parse_spoken_script_content(spoken_raw)
        if not blocks:
            raise SystemExit("未能从口播稿中解析出可用段落（检查 ### Scene 001 或空行分段）")
        title = (args.title or parsed_title or "未命名主题").strip()
        slug = derive_slug(title, args.slug)
        topic_dir_name = f"{args.date}_{slug}"
        if args.report_file or args.report_text:
            raw_report = read_report_text(args)
            report_text = normalize_report_text(raw_report)
        else:
            body_only = spoken_raw
            if body_only.lstrip().startswith("#"):
                nl = body_only.find("\n")
                body_only = body_only[nl + 1 :] if nl != -1 else ""
            report_text = normalize_report_text(body_only.strip() or spoken_raw.strip())
    else:
        raw_report = read_report_text(args)
        report_text = normalize_report_text(raw_report)
        title = (args.title or derive_title(report_text)).strip()
        slug = derive_slug(title, args.slug)
        topic_dir_name = f"{args.date}_{slug}"
        blocks = prepare_spoken_blocks(report_text, title, style)
        if not blocks:
            raise SystemExit("未能从研究报告中提取出可用正文")

    template = load_json_config(TEMPLATE_PATH)
    topic_dir = ROOT / "material" / topic_dir_name
    topic_dir.mkdir(parents=True, exist_ok=True)

    report_backup = topic_dir / "report.txt"
    report_backup.write_text(report_text + "\n", encoding="utf-8")

    scene_specs = build_scene_specs(topic_dir_name, blocks)
    if not scene_specs:
        raise SystemExit("未能生成可用分镜")

    cover_dir = topic_dir / "00_cover"
    cover_dir.mkdir(exist_ok=True)
    generate_card(
        cover_dir / "00_cover.jpg",
        title,
        "自动起盘模板封面",
        0,
    )

    for idx, scene in enumerate(scene_specs, start=1):
        folder = topic_dir / scene.folder_name
        folder.mkdir(exist_ok=True)
        scene_path = folder / scene.image_name
        generate_card(
            scene_path,
            scene.title,
            scene.text[:72],
            idx,
        )
        maybe_fetch_public_image(
            scene,
            title,
            scene_path,
            enabled=args.materials == "auto",
        )

    config_path = topic_dir / "config_scenes.json"
    write_config(config_path, template, args.date, slug, title, topic_dir_name, scene_specs)
    write_spoken_script(topic_dir / "spoken_script.md", title, blocks)
    write_scene_draft(topic_dir / "scene_draft.md", scene_specs)
    write_sources(topic_dir / "sources.md", title, scene_specs)

    print(f"主题标题: {title}")
    print(f"主题 slug: {slug}")
    print(f"主题目录: {topic_dir}")
    print(f"配置文件: {config_path}")
    print(f"分镜数量: {len(scene_specs) + 1}")
    if args.spoken_file:
        print("文案来源: spoken-file（口播稿拆 scene）")
    else:
        print(f"文案模式: {style}")
    print(f"素材模式: {args.materials}")

    if args.render:
        render_topic_config(config_path)
        copy_platform_cover(args.date, slug, topic_dir)
        print(f"平台封面: {ROOT / 'output' / topic_dir_name / f'{slug}_cover.jpg'}")


if __name__ == "__main__":
    main()
