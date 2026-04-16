"""正文内 <hook id="…">…</hook>：口播/字幕用去钩稿；叠层时间按 B 方案与正文声部比例对齐。"""
from __future__ import annotations

import re
from typing import Any

_HOOK_RE = re.compile(
    r"<hook\s+id\s*=\s*['\"](?P<hid>[^'\"]+)['\"]\s*>(?P<inner>.*?)</hook\s*>",
    re.DOTALL | re.IGNORECASE,
)


def strip_hook_markers(text: str) -> str:
    """去掉所有 hook 标签及钩内内容，用于 TTS / 字幕 / 热词时间轴。"""
    if not text:
        return ""
    return _HOOK_RE.sub("", text).strip()


def parse_hook_markers(text: str) -> tuple[str, list[dict[str, Any]]]:
    """
    返回 (去钩正文, 按出现顺序的钩子元数据)。
    每条含：id, inner, prefix_stripped_len（在「去钩正文」里，该钩之前已出现的字符数，用于比例对时）。
    """
    if not text:
        return "", []
    chunks: list[str] = []
    metas: list[dict[str, Any]] = []
    pos = 0
    for m in _HOOK_RE.finditer(text):
        chunks.append(text[pos : m.start()])
        prefix = len("".join(chunks))
        metas.append(
            {
                "id": m.group("hid").strip(),
                "inner": m.group("inner"),
                "prefix_stripped_len": prefix,
            }
        )
        pos = m.end()
    chunks.append(text[pos:])
    stripped = "".join(chunks).strip()
    return stripped, metas
