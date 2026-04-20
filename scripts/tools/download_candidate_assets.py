#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path


VIDEO_WORK = Path(__file__).resolve().parents[2]
COMMON_DIR = VIDEO_WORK / "scripts" / "common"
sys.path.insert(0, str(COMMON_DIR))

from pexels_search import build_search_specs, extension_from_url, pexels_search, slugify  # type: ignore[import-not-found]


OUT_ROOT = VIDEO_WORK / "material" / "石油"
MANIFEST_JSON = OUT_ROOT / "download_manifest.json"
MANIFEST_MD = OUT_ROOT / "download_manifest.md"
FAILURES_JSON = OUT_ROOT / "download_failures.json"
UA = "Mozilla/5.0 (compatible; openclaw-video-work/1.0)"

# 内置仅作示例/回退；正式使用建议传“关键词下载素材” JSON 文件
DEFAULT_REQUESTS = [
    {"scene_ref": "Scene 001", "kinds": ["video"], "count": 2, "keywords": ["石油 工业港口 货轮", "oil tanker port aerial"]},
    {"scene_ref": "Scene 002", "kinds": ["video"], "count": 2, "keywords": ["石油 美元 交易屏幕", "stock market screen finance"]},
    {"scene_ref": "Scene 003", "kinds": ["image"], "count": 2, "keywords": ["油轮 海峡 航运", "oil tanker sea aerial"]},
    {"scene_ref": "Scene 004", "kinds": ["image"], "count": 2, "keywords": ["煤矿 蒸汽机车", "steam locomotive coal"]},
    {"scene_ref": "Scene 005", "kinds": ["image"], "count": 2, "keywords": ["炼油厂 工业 设施", "oil refinery industrial"]},
    {"scene_ref": "Scene 006", "kinds": ["video"], "count": 2, "keywords": ["金融 市场 交易 屏幕", "stock market data screen"]},
    {"scene_ref": "Scene 007", "kinds": ["video"], "count": 2, "keywords": ["工业综合体 炼化 工厂", "industrial complex refinery"]},
    {"scene_ref": "Scene 008", "kinds": ["video"], "count": 2, "keywords": ["货轮 港口 航运 风险", "cargo ship port"]},
    {"scene_ref": "Scene 009", "kinds": ["image"], "count": 2, "keywords": ["塑料包装 化工 材料", "plastic packaging factory"]},
    {"scene_ref": "Scene 010", "kinds": ["video"], "count": 2, "keywords": ["城市夜景 交通", "city night traffic timelapse"]},
    {"scene_ref": "Scene 011", "kinds": ["image"], "count": 2, "keywords": ["高铁 新能源 电网", "high speed rail china"]},
    {"scene_ref": "Scene 012", "kinds": ["video"], "count": 2, "keywords": ["制造业 工厂 产线", "industrial production machinery"]},
    {"scene_ref": "Scene 013", "kinds": ["image"], "count": 2, "keywords": ["能源 工厂 电力 系统", "power plant industrial"]},
    {"scene_ref": "Scene 014", "kinds": ["video"], "count": 2, "keywords": ["发电厂 电力基础设施", "power plant aerial"]},
    {"scene_ref": "Scene 015", "kinds": ["image"], "count": 2, "keywords": ["核电站 氢能 能源设施", "nuclear power plant"]},
    {"scene_ref": "Scene 016", "kinds": ["video"], "count": 2, "keywords": ["城市夜景 电力 文明", "city night aerial"]},
]


def curl_download(url: str, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".part")
    for attempt in range(1, 6):
        try:
            subprocess.run(
                [
                    "curl",
                    "-fL",
                    "--retry",
                    "3",
                    "--retry-all-errors",
                    "--retry-delay",
                    "2",
                    "-A",
                    UA,
                    "-o",
                    str(tmp_path),
                    url,
                ],
                check=True,
            )
            tmp_path.replace(output_path)
            return
        except subprocess.CalledProcessError:
            tmp_path.unlink(missing_ok=True)
            if attempt >= 5:
                raise
            time.sleep(attempt * 2)


def load_requests(requests_file: Path | None) -> list[dict]:
    if not requests_file:
        return DEFAULT_REQUESTS
    payload = json.loads(requests_file.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise SystemExit("关键词下载素材文件必须是 JSON 数组")
    return payload


def ensure_filename(scene_ref: str, index: int, title: str, url: str, kind: str) -> str:
    stem = f"{scene_ref.lower().replace(' ', '_')}_{index:02d}_{safe_filename_slug(title)}"
    fallback = ".mp4" if kind == "video" else ".jpg"
    return stem + extension_from_url(url, fallback)


def filename_label(query_used: str | None, title: str) -> str:
    raw = (query_used or title or "").strip()
    cleaned = re.sub(r"\s+", "-", raw)
    cleaned = re.sub(r"[^\w\u3400-\u9fff-]+", "-", cleaned, flags=re.UNICODE)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-_")
    if len(cleaned) > 72:
        cleaned = cleaned[:72].rstrip("-_")
    return cleaned or slugify(title)


def safe_filename_slug(value: str) -> str:
    cleaned = re.sub(r"\s+", "-", (value or "").strip())
    cleaned = re.sub(r"[^\w\u3400-\u9fff-]+", "-", cleaned, flags=re.UNICODE)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-_")
    if len(cleaned) > 72:
        cleaned = cleaned[:72].rstrip("-_")
    return cleaned or "asset"


def scene_output_dir(scene_ref: str) -> Path:
    return OUT_ROOT / scene_ref.lower().replace(" ", "_")


def next_scene_kind_index(counters: dict[tuple[str, str], int], scene_ref: str, kind: str) -> int:
    key = (scene_ref.lower().replace(" ", "_"), kind)
    counters[key] = counters.get(key, 0) + 1
    return counters[key]


def kind_jobs_from_request(request: dict) -> list[tuple[str, int]]:
    kinds = request.get("kinds")
    if kinds:
        if kinds and isinstance(kinds[0], dict):
            return [
                (item.get("kind"), int(item.get("count") or 1))
                for item in kinds
                if isinstance(item, dict) and item.get("kind")
            ]
        plain = [x.strip() for x in kinds if isinstance(x, str) and x.strip()]
        if not plain:
            return []
        if len(plain) == 1:
            return [(plain[0], int(request.get("count") or 1))]
        return [(k, 1) for k in plain]
    k = request.get("kind")
    if k:
        return [(k, int(request.get("count") or 1))]
    return []


def write_manifest(rows: list[dict], failures: list[dict]) -> None:
    MANIFEST_JSON.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = ["# Pexels 素材下载清单", ""]
    for row in rows:
        lines.append(f"## {row['local_path']}")
        lines.append("")
        lines.append(f"- 类型：{row['kind']}")
        lines.append(f"- 分镜：{row['scene_ref']}")
        lines.append(f"- 原始关键词：{', '.join(row['keywords'])}")
        lines.append(f"- 实际检索词：{row['query_used']} ({row['locale_used']})")
        lines.append(f"- 分辨率策略：{row['variant_used']}")
        lines.append(f"- Pexels 页面：{row['page_url']}")
        lines.append(f"- 直链：{row['source_url']}")
        lines.append("")
    MANIFEST_MD.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    if failures:
        FAILURES_JSON.write_text(json.dumps(failures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif FAILURES_JSON.exists():
        FAILURES_JSON.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description="Collect candidate assets from Pexels only.")
    ap.add_argument(
        "--keywords-file",
        "--requests-file",
        dest="keywords_file",
        type=Path,
        help="Optional 关键词下载素材 JSON file describing scene search inputs",
    )
    ap.add_argument("--topic", default="石油", help="Material folder name under material/")
    ap.add_argument("--per-term-limit", type=int, default=8, help="How many raw search results to inspect per search term")
    ap.add_argument("--video-max-height", type=int, default=1280, help="Preferred max video height; defaults to 1280")
    ap.add_argument(
        "--image-variant",
        choices=["small", "medium", "large", "download_link"],
        default="medium",
        help="Preferred Pexels image variant; defaults to medium",
    )
    ap.add_argument(
        "--per-term-download",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Each search_terms item and each keywords item is searched alone; download up to 1 asset per term (URL deduped globally). Default: on. Use --no-per-term-download to merge terms into one search per kind.",
    )
    args = ap.parse_args()

    global OUT_ROOT, MANIFEST_JSON, MANIFEST_MD, FAILURES_JSON
    OUT_ROOT = VIDEO_WORK / "material" / args.topic
    MANIFEST_JSON = OUT_ROOT / "download_manifest.json"
    MANIFEST_MD = OUT_ROOT / "download_manifest.md"
    FAILURES_JSON = OUT_ROOT / "download_failures.json"

    OUT_ROOT.mkdir(parents=True, exist_ok=True)

    requests = load_requests(args.keywords_file)
    manifest_rows: list[dict] = []
    failures: list[dict] = []
    seen_urls: set[str] = set()
    scene_kind_index: dict[tuple[str, str], int] = {}

    for request in requests:
        scene_ref = request["scene_ref"]
        keywords = request.get("keywords") or []
        search_terms = request.get("search_terms") or []

        kind_jobs = kind_jobs_from_request(request)
        if not kind_jobs:
            failures.append({"scene_ref": scene_ref, "error": "Missing kinds or kind in request"})
            continue

        term_jobs: list[tuple[str, str]] | None = None
        if args.per_term_download:
            term_jobs = []
            for term in search_terms:
                t = term.strip()
                if t:
                    term_jobs.append(("search_terms", t))
            for term in keywords:
                t = term.strip()
                if t:
                    term_jobs.append(("keywords", t))
            if not term_jobs:
                failures.append(
                    {
                        "scene_ref": scene_ref,
                        "keywords": keywords,
                        "search_terms": search_terms,
                        "error": "per-term-download: no search_terms or keywords to iterate",
                    }
                )
                continue

        for kind, desired_count in kind_jobs:
            if args.per_term_download:
                assert term_jobs is not None
                picked = 0
                for _source, single_term in term_jobs:
                    candidates = pexels_search(
                        kind=kind,
                        keywords=[single_term] if _source == "keywords" else [],
                        search_terms=[single_term] if _source == "search_terms" else None,
                        per_term_limit=args.per_term_limit,
                        video_max_height=args.video_max_height,
                        image_variant=args.image_variant,
                    )
                    candidate = None
                    for c in candidates:
                        if c["direct_url"] not in seen_urls:
                            candidate = c
                            break
                    if not candidate:
                        failures.append(
                            {
                                "scene_ref": scene_ref,
                                "kind": kind,
                                "term_source": _source,
                                "term": single_term,
                                "error": "No Pexels candidate for this term (or only duplicates)",
                            }
                        )
                        continue

                    seen_urls.add(candidate["direct_url"])
                    picked += 1
                    idx = next_scene_kind_index(scene_kind_index, scene_ref, kind)
                    filename = ensure_filename(
                        scene_ref,
                        idx,
                        filename_label(candidate.get("query_used"), candidate["title"]),
                        candidate["direct_url"],
                        kind,
                    )
                    output_dir = scene_output_dir(scene_ref)
                    output_dir.mkdir(parents=True, exist_ok=True)
                    output_path = output_dir / filename

                    try:
                        if not output_path.exists():
                            curl_download(candidate["direct_url"], output_path)
                        manifest_rows.append(
                            {
                                "kind": kind,
                                "scene_ref": scene_ref,
                                "keywords": keywords,
                                "term_source": _source,
                                "single_term": single_term,
                                "search_specs": build_search_specs(
                                    [single_term] if _source == "keywords" else [],
                                    [single_term] if _source == "search_terms" else None,
                                ),
                                "query_used": candidate["query_used"],
                                "locale_used": candidate["locale_used"],
                                "variant_used": candidate["variant_used"],
                                "page_url": candidate["page_url"],
                                "source_url": candidate["direct_url"],
                                "title": candidate["title"],
                                "local_path": str(output_path.relative_to(VIDEO_WORK)).replace("\\", "/"),
                            }
                        )
                    except Exception as exc:
                        failures.append(
                            {
                                "scene_ref": scene_ref,
                                "kind": kind,
                                "term_source": _source,
                                "term": single_term,
                                "page_url": candidate["page_url"],
                                "source_url": candidate["direct_url"],
                                "error": str(exc),
                            }
                        )
                continue

            candidates = pexels_search(
                kind=kind,
                keywords=keywords,
                search_terms=search_terms,
                per_term_limit=args.per_term_limit,
                video_max_height=args.video_max_height,
                image_variant=args.image_variant,
            )

            picked = 0
            for candidate in candidates:
                if candidate["direct_url"] in seen_urls:
                    continue
                seen_urls.add(candidate["direct_url"])
                picked += 1

                idx = next_scene_kind_index(scene_kind_index, scene_ref, kind)
                filename = ensure_filename(
                    scene_ref,
                    idx,
                    filename_label(candidate.get("query_used"), candidate["title"]),
                    candidate["direct_url"],
                    kind,
                )
                output_dir = scene_output_dir(scene_ref)
                output_dir.mkdir(parents=True, exist_ok=True)
                output_path = output_dir / filename

                try:
                    if not output_path.exists():
                        curl_download(candidate["direct_url"], output_path)
                    manifest_rows.append(
                        {
                            "kind": kind,
                            "scene_ref": scene_ref,
                            "keywords": keywords,
                            "search_specs": build_search_specs(keywords, search_terms),
                            "query_used": candidate["query_used"],
                            "locale_used": candidate["locale_used"],
                            "variant_used": candidate["variant_used"],
                            "page_url": candidate["page_url"],
                            "source_url": candidate["direct_url"],
                            "title": candidate["title"],
                            "local_path": str(output_path.relative_to(VIDEO_WORK)).replace("\\", "/"),
                        }
                    )
                except Exception as exc:
                    failures.append(
                        {
                            "scene_ref": scene_ref,
                            "kind": kind,
                            "keywords": keywords,
                            "page_url": candidate["page_url"],
                            "source_url": candidate["direct_url"],
                            "error": str(exc),
                        }
                    )

                if picked >= desired_count:
                    break

            if picked == 0:
                failures.append(
                    {
                        "scene_ref": scene_ref,
                        "kind": kind,
                        "keywords": keywords,
                        "search_terms": search_terms,
                        "error": "No Pexels candidates found",
                    }
                )

    manifest_rows.sort(key=lambda row: (row["scene_ref"], row["kind"], row["local_path"]))
    write_manifest(manifest_rows, failures)

    if failures:
        print(f"Downloaded {len(manifest_rows)} assets into {OUT_ROOT}; failures: {len(failures)}")
        print(f"Failure log: {FAILURES_JSON}")
        return

    print(f"Downloaded {len(manifest_rows)} assets into {OUT_ROOT}")


if __name__ == "__main__":
    main()
