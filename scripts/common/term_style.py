"""终端日志着色：仅当目标流为 TTY 且未设置 NO_COLOR 时启用。"""
from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TextIO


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


# --- 终端 loading（TTY）：与子进程 stderr 日志区分时优先用 stdout ---

_SPINNER_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")


def tty_spinner_stream() -> TextIO | None:
    """优先 stdout，便于子进程大量写 stderr 时仍能看见动画行。"""
    if sys.stdout.isatty():
        return sys.stdout
    if sys.stderr.isatty():
        return sys.stderr
    return None


class SpinnerThread:
    """在独立线程刷新一行 loading；start 后须调用 stop。"""

    def __init__(self, label: str, stream: TextIO | None = None) -> None:
        self._label = label
        self._stream = stream if stream is not None else tty_spinner_stream()
        self._stop = threading.Event()
        self._th: threading.Thread | None = None

    def start(self) -> None:
        if self._stream is None or not self._stream.isatty():
            return
        self._th = threading.Thread(target=self._run, daemon=True)
        self._th.start()

    def _run(self) -> None:
        assert self._stream is not None
        i = 0
        t0 = time.monotonic()
        while not self._stop.wait(0.09):
            ch = _SPINNER_FRAMES[i % len(_SPINNER_FRAMES)]
            i += 1
            sec = int(time.monotonic() - t0)
            suffix = f"  · {sec}s" if sec else ""
            line = f"\r  {ch}  {self._label}{suffix}"
            self._stream.write(line.ljust(88)[:88])
            self._stream.flush()

    def stop(self) -> None:
        self._stop.set()
        if self._th is not None:
            self._th.join(timeout=2.0)
            self._th = None
        if self._stream is not None and self._stream.isatty():
            self._stream.write("\r" + " " * 96 + "\r")
            self._stream.flush()


def run_with_spinner(fn: Callable[[], Any], *, label: str, stream: TextIO | None = None) -> Any:
    """阻塞执行 fn；stream 为 None 时用 tty_spinner_stream()；无可用 TTY 则直接执行。"""
    stream_resolved = stream if stream is not None else tty_spinner_stream()
    if stream_resolved is None or not stream_resolved.isatty():
        return fn()
    st = SpinnerThread(label, stream_resolved)
    st.start()
    try:
        return fn()
    finally:
        st.stop()
