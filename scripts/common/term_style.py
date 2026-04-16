"""终端日志着色：仅当目标流为 TTY 且未设置 NO_COLOR 时启用。"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TextIO


class _C:
    END = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    CYAN = "\033[36m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    GRAY = "\033[90m"


def use_color(stream: TextIO | None = None) -> bool:
    if os.environ.get("NO_COLOR", "").strip():
        return False
    if os.environ.get("TERM", "").strip().lower() == "dumb":
        return False
    stream = stream or sys.stderr
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


def paint(text: str, *codes: str, stream: TextIO | None = None) -> str:
    if not use_color(stream):
        return text
    if not codes:
        return text
    return f"{''.join(codes)}{text}{_C.END}"


def style_heading(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.BOLD, _C.BRIGHT_CYAN, stream=stream)


def style_dim(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.DIM, stream=stream)


def style_cache(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.DIM, _C.BRIGHT_GREEN, stream=stream)


def style_path(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.CYAN, stream=stream)


def style_tag(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.BRIGHT_YELLOW, stream=stream)


def style_warn(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.YELLOW, stream=stream)


def style_stat_label(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.DIM, _C.GRAY, stream=stream)


def style_emphasis(text: str, stream: TextIO | None = None) -> str:
    return paint(text, _C.BOLD, _C.GREEN, stream=stream)


def fmt_label_path(label: str, path_str: str, stream: TextIO | None = None) -> str:
    """如 `  成片:     ` + 路径（标签灰、路径青）。"""
    if not use_color(stream):
        return f"{label}{path_str}"
    return f"{paint(label, _C.DIM, _C.GRAY, stream=stream)}{paint(path_str, _C.CYAN, stream=stream)}"


def path_for_log(path: Path | str, root: Path | None = None) -> str:
    """
    日志用路径：若在 root 下则输出相对路径；否则过长时压缩为 …/basename。
    """
    p = Path(path)
    try:
        pr = p.resolve()
    except OSError:
        return str(path)
    if root is not None:
        try:
            return pr.relative_to(root.resolve()).as_posix()
        except ValueError:
            pass
    s = pr.as_posix()
    if len(s) > 64:
        return f"…/{pr.name}"
    return s
