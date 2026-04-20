#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


SCENE_RE = re.compile(r"^###\s+(Scene\s+\d+)\s*$")
TOP_TITLE_RE = re.compile(r"^#\s+(.+?)\s*$")
MARK_RE = "#### 【制作标注】"
CJK_RE = re.compile(r"[\u3400-\u9fff]")

IMAGE_HINTS = [
    "地图",
    "卫星图",
    "示意",
    "图表",
    "曲线",
    "结构",
    "系统",
    "框架",
    "链条",
    "因果",
    "对照",
    "对比",
    "循环",
    "重构",
    "拼图",
    "切换",
    "切分",
    "四宫格",
    "三段式",
    "同框",
    "概念图",
    "历史",
    "原理图",
    "档案",
    "老照片",
    "历史照片",
    "海报",
    "信息图",
    "infographic",
    "diagram",
    "chart",
    "map",
    "historical photo",
    "satellite",
    "archive",
    "system",
    "framework",
    "structure",
    "comparison",
    "contrast",
    "split screen",
    "grid",
    "workflow",
    "cycle",
    "transition",
    "historical",
    "timeline",
    "concept",
    "old photo",
]

VIDEO_HINTS = [
    "航拍",
    "俯拍",
    "夜景",
    "港口",
    "油轮",
    "货轮",
    "航运",
    "工厂",
    "车流",
    "工业",
    "镜头",
    "视频",
    "footage",
    "aerial",
    "drone",
    "traffic",
    "timelapse",
    "plant",
    "factory",
    "port",
    "ship",
    "close up",
    "night view",
    "skyline",
]


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def default_output_path(spoken_script: Path) -> Path:
    name = spoken_script.name
    if name.endswith(".spoken_script.md"):
        return spoken_script.with_name(name.replace(".spoken_script.md", ".关键词下载素材.json"))
    if name.endswith(".md"):
        return spoken_script.with_name(name[:-3] + ".关键词下载素材.json")
    return spoken_script.with_name(name + ".关键词下载素材.json")


def extract_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        m = TOP_TITLE_RE.match(line.strip())
        if m:
            return m.group(1).strip()
    return fallback


def split_scenes(text: str) -> list[tuple[str, list[str]]]:
    scenes: list[tuple[str, list[str]]] = []
    current_ref: str | None = None
    current_lines: list[str] = []

    for line in text.splitlines():
        m = SCENE_RE.match(line.strip())
        if m:
            if current_ref:
                scenes.append((current_ref, current_lines))
            current_ref = m.group(1)
            current_lines = []
            continue
        if current_ref:
            current_lines.append(line.rstrip())

    if current_ref:
        scenes.append((current_ref, current_lines))
    return scenes


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip())


def contains_cjk(value: str) -> bool:
    return bool(CJK_RE.search(value or ""))


def collect_prefixed_value(lines: list[str], prefix: str) -> str:
    for line in lines:
        stripped = line.strip()
        if stripped.startswith(prefix):
            return normalize_text(stripped[len(prefix) :])
    return ""


def collect_bullets_after(lines: list[str], label: str) -> list[str]:
    bullets: list[str] = []
    in_section = False
    for line in lines:
        stripped = line.strip()
        if not in_section:
            if stripped == label:
                in_section = True
            continue
        if not stripped:
            if bullets:
                break
            continue
        if stripped.startswith("- "):
            bullets.append(normalize_text(stripped[2:]))
            continue
        if bullets:
            break
    return bullets


def collect_media_group_bullets(lines: list[str]) -> list[str]:
    bullets: list[str] = []
    current: list[str] = []
    in_section = False
    for line in lines:
        stripped = line.strip()
        if "media_group" in stripped:
            if current:
                bullets.extend(current)
                current = []
            in_section = True
            continue
        if not in_section:
            continue
        if not stripped:
            if current:
                bullets.extend(current)
                current = []
                in_section = False
            continue
        if stripped.startswith("- "):
            current.append(normalize_text(stripped[2:]))
            continue
        if current:
            bullets.extend(current)
            current = []
        in_section = False
    if current:
        bullets.extend(current)
    return bullets


def clean_search_term(value: str) -> str:
    cleaned = normalize_text(value)
    cleaned = re.sub(r"[“”\"'`]+", "", cleaned)
    cleaned = re.sub(r"^(主画面(尽快)?切到|主画面|最后(收束到|切到)?|收束到|切到)", "", cleaned)
    cleaned = re.sub(r"^(做出|做一次|做|表现|突出|形成)", "", cleaned)
    cleaned = re.sub(r"(的感觉|的系统感|的一体化感觉|镜头|画面感|同框)$", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ，。；、,:：-")
    return cleaned


def split_search_terms(*values: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for value in values:
        for part in re.split(r"[，。；、,:：/]+", value or ""):
            cleaned = clean_search_term(part)
            if not cleaned or not contains_cjk(cleaned):
                continue
            if len(cleaned) < 2 or len(cleaned) > 24:
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            terms.append(cleaned)
    return terms


def build_search_terms(
    summary: str,
    visual_hint: str,
    media_group_bullets: list[str],
    hotword_bullets: list[str],
) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()

    def add_many(items: list[str], limit: int | None = None) -> None:
        for item in items:
            normalized = normalize_text(item)
            key = normalized.lower()
            if not normalized or key in seen:
                continue
            seen.add(key)
            terms.append(normalized)
            if limit and len(terms) >= limit:
                return

    add_many([item for item in media_group_bullets if contains_cjk(item)], limit=4)
    if len(terms) < 6:
        add_many(split_search_terms(visual_hint), limit=6)
    if len(terms) < 6:
        add_many([item for item in hotword_bullets if contains_cjk(item)], limit=6)
    if len(terms) < 6 and contains_cjk(summary):
        add_many([summary], limit=6)
    return terms[:6]


def score_kinds(
    summary: str,
    visual_hint: str,
    search_keywords: list[str],
    media_group_bullets: list[str],
) -> tuple[int, int]:
    haystack = " ".join([summary, visual_hint, *search_keywords, *media_group_bullets]).lower()
    image_score = sum(1 for token in IMAGE_HINTS if token.lower() in haystack)
    video_score = sum(1 for token in VIDEO_HINTS if token.lower() in haystack)
    return image_score, video_score


def choose_request_specs(
    summary: str,
    visual_hint: str,
    search_keywords: list[str],
    media_group_bullets: list[str],
) -> list[tuple[str, int]]:
    image_score, video_score = score_kinds(summary, visual_hint, search_keywords, media_group_bullets)
    if image_score > 0 and video_score > 0:
        ranked = [("image", image_score), ("video", video_score)]
        ranked.sort(key=lambda item: item[1], reverse=True)
        return [(kind, 1) for kind, _score in ranked]
    if image_score > 0:
        return [("image", 2)]
    return [("video", 2)]


def fallback_keywords(summary: str, visual_hint: str, scene_ref: str) -> list[str]:
    pool = normalize_text(f"{summary} {visual_hint}")
    parts = re.split(r"[，。；、,/:：]", pool)
    keywords = [normalize_text(part) for part in parts if normalize_text(part)]
    return keywords[:6] or [scene_ref]


def build_requests(
    scene_ref: str,
    lines: list[str],
    topic_title: str,
) -> list[dict]:
    mark_index = next((idx for idx, line in enumerate(lines) if line.strip() == MARK_RE), -1)
    body_lines = lines if mark_index < 0 else lines[:mark_index]
    note_lines = [] if mark_index < 0 else lines[mark_index + 1 :]

    body_text = normalize_text(" ".join(line.strip() for line in body_lines if line.strip()))
    summary = collect_prefixed_value(note_lines, "段落大意：")
    visual_hint = collect_prefixed_value(note_lines, "主画面建议：")
    search_keywords = collect_bullets_after(note_lines, "素材搜索关键词建议：")
    media_group_bullets = collect_media_group_bullets(note_lines)
    hotword_bullets = collect_bullets_after(note_lines, "这一段适合做左列热词纸条的词：")
    search_terms = build_search_terms(summary, visual_hint, media_group_bullets, hotword_bullets)
    if not search_keywords:
        search_keywords = fallback_keywords(summary or body_text, visual_hint, scene_ref)

    specs = choose_request_specs(summary or body_text, visual_hint, search_keywords, media_group_bullets)
    if len(specs) == 1:
        kind0, count0 = specs[0]
        row: dict = {
            "scene_ref": scene_ref,
            "kinds": [kind0],
            "keywords": search_keywords,
            "search_terms": search_terms,
            "topic_title": topic_title,
            "summary": summary,
            "visual_hint": visual_hint,
            "media_group_hints": media_group_bullets,
            "source_body": body_text,
        }
        if count0 != 1:
            row["count"] = count0
        return [row]
    return [
        {
            "scene_ref": scene_ref,
            "kinds": [k for k, _ in specs],
            "keywords": search_keywords,
            "search_terms": search_terms,
            "topic_title": topic_title,
            "summary": summary,
            "visual_hint": visual_hint,
            "media_group_hints": media_group_bullets,
            "source_body": body_text,
        }
    ]


def extract_requests(spoken_script: Path) -> tuple[str, list[dict]]:
    text = read_text(spoken_script)
    topic_title = extract_title(text, spoken_script.stem)
    requests: list[dict] = []
    for scene_ref, lines in split_scenes(text):
        requests.extend(build_requests(scene_ref, lines, topic_title))
    return topic_title, requests


def main() -> None:
    ap = argparse.ArgumentParser(description="从 spoken script 草稿提取“关键词下载素材”JSON。")
    ap.add_argument("--spoken-script", type=Path, required=True, help="Path to the spoken_script markdown file")
    ap.add_argument("--output", type=Path, help="Optional output JSON path; defaults beside the spoken script")
    args = ap.parse_args()

    spoken_script = args.spoken_script.resolve()
    output = args.output.resolve() if args.output else default_output_path(spoken_script)
    _, requests = extract_requests(spoken_script)
    output.write_text(json.dumps(requests, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
