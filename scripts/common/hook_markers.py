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


def minimax_voice_cache_text(text: str) -> str:
    """
    用于 ``pipeline_06`` 的 voice_clone 试听指纹与整段 T2A（``t2a_identity`` 所用口播串）。

    与 :func:`strip_hook_markers` 等价。``is_mixin_timeline`` **不参与**本串——该字段仅
    ``pipeline_07`` 用于时间线分段/叠层；本脚本里复刻与整段 MP3 缓存只认「去钩后的口播稿」。

    因此：任意插入 **非 mixin** 的 ``<hook>``（仅叠层用），只要经本函数得到的文案与此前一致，
    即与「未插钩时的口播定稿」一致，就会继续命中 minimax.cache。若修改 mixin 钩对应的成片逻辑，
    影响的是 pipeline_07 与分段 mixin T2A，不改变上述整段口播缓存键（定稿未变则仍命中）。
    """
    return strip_hook_markers(text)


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


def hook_layout_for_fingerprint(metas: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """
    供成片 render.cache 指纹使用：口播正文以去钩稿为准；每条钩只记 id 与在去钩稿中的起点。
    故意不含钩内文案，便于调试时只改 ``<hook>`` 内展示字而不使缓存失效（叠层时刻仍由 id+位置决定）。
    """
    if not metas:
        return []
    out: list[dict[str, Any]] = []
    for m in metas:
        if not isinstance(m, dict):
            continue
        out.append(
            {
                "id": str(m.get("id", "")).strip(),
                "prefix_stripped_len": int(m.get("prefix_stripped_len", 0)),
            }
        )
    return out
