#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
VIDEO_WORK = SCRIPT_DIR.parents[1]
EXTRACT_SCRIPT = SCRIPT_DIR / "extract_requests_from_spoken_script.py"
DOWNLOAD_SCRIPT = SCRIPT_DIR / "download_candidate_assets.py"


def default_output_path(spoken_script: Path) -> Path:
    name = spoken_script.name
    if name.endswith(".spoken_script.md"):
        return spoken_script.with_name(name.replace(".spoken_script.md", ".关键词下载素材.json"))
    if name.endswith(".md"):
        return spoken_script.with_name(name[:-3] + ".关键词下载素材.json")
    return spoken_script.with_name(name + ".关键词下载素材.json")


def main() -> None:
    ap = argparse.ArgumentParser(description="从 spoken script 提取“关键词下载素材”并可直接下载素材。")
    ap.add_argument("--spoken-script", type=Path, required=True, help="Path to spoken_script markdown")
    ap.add_argument("--output", type=Path, help="Optional 关键词下载素材 JSON output path")
    ap.add_argument("--topic", help="Material topic folder; defaults to the spoken script stem prefix")
    ap.add_argument("--video-max-height", type=int, default=1280)
    ap.add_argument(
        "--image-variant",
        choices=["small", "medium", "large", "download_link"],
        default="medium",
    )
    ap.add_argument("--per-term-limit", type=int, default=8)
    ap.add_argument(
        "--per-term-download",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Each keyword/search term searched alone; passed to download_candidate_assets. Default: on.",
    )
    ap.add_argument("--extract-only", action="store_true", help="Only write the 关键词下载素材 file, do not download")
    args = ap.parse_args()

    spoken_script = args.spoken_script.resolve()
    output = args.output.resolve() if args.output else default_output_path(spoken_script)
    topic = args.topic or spoken_script.stem.replace(".spoken_script", "")

    subprocess.run(
        [
            sys.executable,
            str(EXTRACT_SCRIPT),
            "--spoken-script",
            str(spoken_script),
            "--output",
            str(output),
        ],
        check=True,
        cwd=str(VIDEO_WORK),
    )

    if args.extract_only:
        print(output)
        return

    download_cmd = [
        sys.executable,
        str(DOWNLOAD_SCRIPT),
        "--keywords-file",
        str(output),
        "--topic",
        topic,
        "--video-max-height",
        str(args.video_max_height),
        "--image-variant",
        args.image_variant,
        "--per-term-limit",
        str(args.per_term_limit),
    ]
    if not args.per_term_download:
        download_cmd.append("--no-per-term-download")
    subprocess.run(download_cmd, check=True, cwd=str(VIDEO_WORK))

    print(output)


if __name__ == "__main__":
    main()
