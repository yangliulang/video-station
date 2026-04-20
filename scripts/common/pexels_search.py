from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from curl_cffi import requests


UA = "Mozilla/5.0 (compatible; openclaw-video-work/1.0)"
NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>')
CJK_RE = re.compile(r"[\u3400-\u9fff]")

# Prefer longer phrases first so replacements stay stable.
ZH_TO_EN_GLOSSARY: list[tuple[str, str]] = [
    ("霍尔木兹海峡", "strait of hormuz"),
    ("高压变电站", "high voltage substation"),
    ("电力系统", "power system"),
    ("工业综合体", "industrial complex"),
    ("工业港口", "industrial port"),
    ("工业设施", "industrial facility"),
    ("交易屏幕", "stock market screen"),
    ("城市夜景", "city night"),
    ("夜间城市", "city at night"),
    ("高铁", "high speed rail"),
    ("蒸汽机车", "steam locomotive"),
    ("货轮", "cargo ship"),
    ("油轮", "oil tanker"),
    ("港口", "port"),
    ("炼油厂", "refinery"),
    ("炼化", "petrochemical"),
    ("石化", "petrochemical"),
    ("化工厂", "chemical plant"),
    ("工业", "industrial"),
    ("发电厂", "power plant"),
    ("光伏", "solar panels"),
    ("风电", "wind turbines"),
    ("风机", "wind turbines"),
    ("电网", "power grid"),
    ("储能", "battery storage"),
    ("核电站", "nuclear power plant"),
    ("核电", "nuclear power"),
    ("氢能", "hydrogen energy"),
    ("塑料包装", "plastic packaging"),
    ("塑料", "plastic"),
    ("石油", "oil"),
    ("能源", "energy"),
    ("制造业", "manufacturing"),
    ("工厂", "factory"),
    ("交通", "traffic"),
    ("航拍", "aerial"),
    ("夜景", "night"),
    ("地图", "map"),
]


def contains_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def slugify(text: str, max_len: int = 72) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").strip().lower())
    normalized = re.sub(r"-+", "-", normalized).strip("-")
    if len(normalized) > max_len:
        normalized = normalized[:max_len].rstrip("-")
    return normalized or "asset"


def _translate_zh_text(text: str) -> str | None:
    source = re.sub(r"\s+", " ", (text or "").strip())
    if not source:
        return None

    translated = source
    for zh, en in sorted(ZH_TO_EN_GLOSSARY, key=lambda item: len(item[0]), reverse=True):
        translated = translated.replace(zh, f" {en} ")
    translated = re.sub(r"\s+", " ", translated).strip()
    translated = re.sub(r"[，。、“”‘’（）()【】]", " ", translated)
    translated = re.sub(r"\s+", " ", translated).strip()
    if contains_cjk(translated):
        return None
    return translated or None


def build_search_specs(
    keywords: list[str],
    search_terms: list[str] | None = None,
) -> list[dict[str, str]]:
    specs: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(term: str, locale: str, reason: str) -> None:
        normalized = re.sub(r"\s+", " ", term.strip())
        if not normalized:
            return
        key = (locale, normalized.lower())
        if key in seen:
            return
        seen.add(key)
        specs.append({"term": normalized, "locale": locale, "reason": reason})

    for term in search_terms or []:
        locale = "zh-cn" if contains_cjk(term) else "en"
        add(term, locale, "explicit")

    for keyword in keywords:
        if contains_cjk(keyword):
            translated = _translate_zh_text(keyword)
            if translated:
                add(translated, "en", "translated")
            add(keyword, "zh-cn", "original")
        else:
            add(keyword, "en", "original")

    return specs


def build_search_rounds(
    keywords: list[str],
    search_terms: list[str] | None = None,
) -> list[list[dict[str, str]]]:
    explicit_specs = build_search_specs([], search_terms)
    keyword_specs = build_search_specs(keywords, None)

    rounds: list[list[dict[str, str]]] = []
    if explicit_specs:
        rounds.append(explicit_specs)
    if keyword_specs:
        rounds.append(keyword_specs)
    return rounds


def _pexels_url(kind: str, term: str, locale: str) -> str:
    quoted = quote(term, safe="")
    prefix = "https://www.pexels.com"
    if locale == "zh-cn":
        prefix += "/zh-cn"
    if kind == "video":
        return f"{prefix}/search/videos/{quoted}/"
    return f"{prefix}/search/{quoted}/"


def _fetch_next_data(url: str) -> dict:
    response = requests.get(url, impersonate="chrome", timeout=30, headers={"User-Agent": UA})
    response.raise_for_status()
    match = NEXT_DATA_RE.search(response.text)
    if not match:
        raise RuntimeError(f"Missing __NEXT_DATA__ on {url}")
    return json.loads(match.group(1))


def _pick_best_video_file(files: list[dict], max_height: int | None = None) -> dict | None:
    if not files:
        return None
    candidates = list(files)
    if max_height:
        bounded = [item for item in files if int(item.get("height") or 0) <= max_height]
        if bounded:
            candidates = bounded
    ranked = sorted(
        candidates,
        key=lambda item: (
            int(item.get("width") or 0) * int(item.get("height") or 0),
            float(item.get("fps") or 0),
            1 if str(item.get("quality") or "").lower() == "uhd" else 0,
            1 if str(item.get("quality") or "").lower() == "hd" else 0,
        ),
        reverse=True,
    )
    return ranked[0]


def pexels_search(
    kind: str,
    keywords: list[str],
    search_terms: list[str] | None = None,
    per_term_limit: int = 5,
    video_max_height: int | None = None,
    image_variant: str = "medium",
) -> list[dict]:
    results: list[dict] = []
    seen_ids: set[str] = set()

    for specs in build_search_rounds(keywords, search_terms):
        for spec in specs:
            url = _pexels_url(kind, spec["term"], spec["locale"])
            try:
                payload = _fetch_next_data(url)
            except Exception:
                continue
            items = payload.get("props", {}).get("pageProps", {}).get("initialData", {}).get("data", [])
            for item in items[:per_term_limit]:
                attrs = item.get("attributes") or {}
                asset_id = str(attrs.get("id") or item.get("id") or "")
                if not asset_id or asset_id in seen_ids:
                    continue

                title = (attrs.get("title") or attrs.get("slug") or f"{kind}-{asset_id}").strip()
                slug = attrs.get("slug") or slugify(title)
                if kind == "video":
                    video = attrs.get("video") or {}
                    best = _pick_best_video_file(video.get("video_files") or [], max_height=video_max_height)
                    direct_url = (best or {}).get("link") or video.get("src")
                    if not direct_url:
                        continue
                    width = (best or {}).get("width") or attrs.get("width")
                    height = (best or {}).get("height") or attrs.get("height")
                    page_url = f"https://www.pexels.com/video/{slug}-{asset_id}/"
                    variant_used = f"video:{width}x{height}"
                else:
                    image = attrs.get("image") or {}
                    image_variant = (image_variant or "medium").lower()
                    direct_url = (
                        image.get(image_variant)
                        or image.get("medium")
                        or image.get("large")
                        or image.get("download_link")
                    )
                    if not direct_url:
                        continue
                    width = attrs.get("width")
                    height = attrs.get("height")
                    page_url = f"https://www.pexels.com/photo/{slug}-{asset_id}/"
                    variant_used = f"image:{image_variant}"

                seen_ids.add(asset_id)
                results.append(
                    {
                        "id": asset_id,
                        "kind": kind,
                        "title": title,
                        "slug": slug,
                        "page_url": page_url,
                        "direct_url": direct_url,
                        "width": width,
                        "height": height,
                        "query_used": spec["term"],
                        "locale_used": spec["locale"],
                        "query_reason": spec["reason"],
                        "variant_used": variant_used,
                    }
                )
    return results


def extension_from_url(url: str, fallback: str) -> str:
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    return suffix or fallback
