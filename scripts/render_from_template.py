#!/usr/bin/env python3
"""
从口播模版一键跑完全流程（与 pipeline_06 相同逻辑）：

  1. MiniMax voice_clone（复刻）或复用缓存 / 已有 voice_id
  2. 各镜 T2A → minimax/voice/<stem>_sNNN.mp3，并写入 scenes[].audio
  3. 写出 scene/.<stem>.minimax.pipeline.json
  4. 调用 pipeline_07_render_video 成片（字幕 / 角标 / BGM 等按模版）

用法（建议在 video-work 根目录执行）：

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5

  交互式终端会先列出 MiniMax 选项（仅当 local_tts_debug 不为 true）：↑/↓ 移动，空格或回车
  确认并继续。若模版里开了 local_tts_debug / render_debug，会在相应时机打印对应说明。
  自动化可加 -y 跳过询问（默认走本地缓存）；已带 --no-minimax-cache 时不再询问（仍会先打印上述模版提示）。

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --voice-id 已有音色ID
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --skip-render
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --no-minimax-cache

依赖与说明见 scripts/minimax/pipeline_06_minimax_tts_render.py、account/minimax.env、requirements.txt。
"""

from __future__ import annotations

import argparse
import os
import select
import sys
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(SCRIPTS / "common") not in sys.path:
    sys.path.insert(0, str(SCRIPTS / "common"))

from load_json_config import load_json_config  # noqa: E402  # type: ignore[import-untyped]
from minimax.pipeline_06_minimax_tts_render import run  # noqa: E402


def _read_line_crlf_compat(prompt: str) -> str:
    """
    读一行用户输入；把单独的回车键产生的 \\r（终端常显示为 ^M）也视为行结束。

    部分 IDE / 远程终端只发送 CR (\\r) 而不发送 LF (\\n)，内置 input() 会一直等 \\n，
    界面上只看到 ^M 且脚本不继续。此处对交互式 TTY 用 cbreak 逐字节读取。
    """
    sys.stderr.write(prompt)
    sys.stderr.flush()
    fd = sys.stdin.fileno()

    def _end_visual_line() -> None:
        sys.stderr.write("\n")
        sys.stderr.flush()

    if sys.platform == "win32":
        try:
            import msvcrt
        except ImportError:
            pass
        else:
            buf: list[str] = []
            while True:
                ch = msvcrt.getwch()
                if ch in "\r\n":
                    _end_visual_line()
                    return "".join(buf)
                buf.append(ch)

    try:
        import termios
        import tty
    except ImportError:
        termios = None  # type: ignore[misc]
        tty = None  # type: ignore[misc]

    if termios is not None and tty is not None and os.isatty(fd):
        try:
            old = termios.tcgetattr(fd)
        except (OSError, termios.error):  # type: ignore[attr-defined]
            old = None
        if old is not None:
            try:
                tty.setcbreak(fd)
                data = bytearray()
                while True:
                    chunk = os.read(fd, 1)
                    if not chunk:
                        _end_visual_line()
                        return data.decode("utf-8", errors="replace")
                    if chunk == b"\r":
                        r, _, _ = select.select([fd], [], [], 0)
                        if r:
                            nxt = os.read(fd, 1)
                            if nxt and nxt != b"\n":
                                data.extend(nxt)
                        _end_visual_line()
                        return data.decode("utf-8", errors="replace")
                    if chunk == b"\n":
                        _end_visual_line()
                        return data.decode("utf-8", errors="replace")
                    if chunk == b"\x03":
                        raise KeyboardInterrupt
                    if chunk == b"\x04" and not data:
                        raise EOFError
                    data.extend(chunk)
            finally:
                try:
                    termios.tcsetattr(fd, termios.TCSADRAIN, old)
                except (OSError, termios.error):  # type: ignore[attr-defined]
                    pass

    line = sys.stdin.readline()
    if line.endswith("\n"):
        line = line[:-1]
    if line.endswith("\r"):
        line = line[:-1]
    return line


VOICE_MENU_LINES = (
    "远程 API — 强制 voice_clone（若需要）与 T2A，不复用 minimax 缓存",
    "本地缓存 — 复刻/T2A 指纹命中则跳过请求（默认，省额度、速度快）",
)
# 标题 + 操作说明 + 两行选项
_VOICE_MENU_BLOCK_LINES = 4


def _read_nav_key_unix_raw(fd: int) -> str:
    """在 raw/cbreak 下读取一次按键：up / down / enter / space / esc / eof / unknown。"""
    b = os.read(fd, 1)
    if not b:
        return "eof"
    o = b[0]
    if o in (10, 13):
        return "enter"
    if o == 32:
        return "space"
    if o == 3:
        raise KeyboardInterrupt
    if o == 27:  # ESC
        r, _, _ = select.select([fd], [], [], 0.05)
        if not r:
            return "esc"
        b2 = os.read(fd, 1)
        if b2 == b"[":
            b3 = os.read(fd, 1)
            if b3 == b"A":
                return "up"
            if b3 == b"B":
                return "down"
            return "unknown"
        if b2 == b"O":
            b3 = os.read(fd, 1)
            if b3 == b"A":
                return "up"
            if b3 == b"B":
                return "down"
        return "unknown"
    # 可选：vim j/k
    if o == ord("k"):
        return "up"
    if o == ord("j"):
        return "down"
    return "unknown"


def _read_nav_key_win_msvcrt() -> str:
    import msvcrt

    ch = msvcrt.getwch()
    if ch in "\r\n":
        return "enter"
    if ch == " ":
        return "space"
    if ch in "\x00\xe0":
        ch2 = msvcrt.getwch()
        if ch2 == "H":
            return "up"
        if ch2 == "P":
            return "down"
        return "unknown"
    if ch in "kK":
        return "up"
    if ch in "jJ":
        return "down"
    return "unknown"


def _emit_voice_choice_confirmation(use_remote: bool) -> None:
    if use_remote:
        print(
            "→ 已选：远程 API（不复用 minimax 缓存），开始执行…",
            file=sys.stderr,
        )
    else:
        print("→ 已选：本地缓存，开始执行…", file=sys.stderr)


def _render_voice_menu_block(idx: int, *, first: bool) -> None:
    """在 stderr 上绘制或重绘四行菜单块（不含上方的模版提示）。"""
    title = "MiniMax 语音：请选择本次执行方式"
    hint = "  ↑ / ↓ 移动 · 空格或回车确认并继续"
    lines: list[str] = []
    for i, text in enumerate(VOICE_MENU_LINES):
        if i == idx:
            lines.append(f"  \033[7m❯ {text}\033[0m")
        else:
            lines.append(f"    {text}")
    block = "\n".join([title, hint, lines[0], lines[1]])
    if first:
        print("", file=sys.stderr)
        sys.stderr.write(block + "\n")
    else:
        sys.stderr.write(f"\033[{_VOICE_MENU_BLOCK_LINES}A\r\033[J")
        sys.stderr.write(block + "\n")
    sys.stderr.flush()


def _prompt_voice_menu_tui() -> bool | None:
    """
    箭头菜单选择。成功返回是否远程（True=no cache）；失败返回 None 以便回退到逐行输入。
    """
    fd = sys.stdin.fileno()
    if not os.isatty(fd):
        return None

    if sys.platform == "win32":
        try:
            import msvcrt  # noqa: F401 — 预检，避免菜单绘出后才发现不可用
        except ImportError:
            return None
        idx = 1  # 默认：本地缓存
        _render_voice_menu_block(idx, first=True)
        while True:
            key = _read_nav_key_win_msvcrt()
            if key in ("enter", "space"):
                break
            if key == "up":
                idx = 0
                _render_voice_menu_block(idx, first=False)
            elif key == "down":
                idx = 1
                _render_voice_menu_block(idx, first=False)
        use_remote = idx == 0
        _emit_voice_choice_confirmation(use_remote)
        return use_remote

    try:
        import termios
        import tty
    except ImportError:
        return None

    try:
        old = termios.tcgetattr(fd)
    except (OSError, termios.error):  # type: ignore[attr-defined]
        return None

    idx = 1
    _render_voice_menu_block(idx, first=True)
    done = False
    use_remote = False
    try:
        tty.setraw(fd)
        sys.stderr.write("\033[?25l")
        sys.stderr.flush()
        while True:
            key = _read_nav_key_unix_raw(fd)
            if key in ("enter", "space"):
                use_remote = idx == 0
                done = True
                break
            if key == "up":
                idx = 0
                _render_voice_menu_block(idx, first=False)
            elif key == "down":
                idx = 1
                _render_voice_menu_block(idx, first=False)
            elif key == "eof":
                return None
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        except (OSError, termios.error):  # type: ignore[attr-defined]
            pass
        sys.stderr.write("\033[?25h")
        sys.stderr.flush()

    if not done:
        return None
    _emit_voice_choice_confirmation(use_remote)
    return use_remote


def _parse_voice_mode_choice(raw: str) -> str | None:
    """
    解析用户输入：返回 '1'、'2' 表示选项；None 表示无法识别。
    支持全角 １２；忽略首尾空白；取串中第一个 1 或 2（避免误输「12」被当成 1）。
    """
    s = raw.strip().translate(str.maketrans("１２", "12"))
    if not s:
        return "2"
    if len(s) == 1 and s in "12":
        return s
    # 多字符时只认单独出现的选项，避免 "12" 歧义
    if s in ("1", "2"):
        return s
    for ch in s:
        if ch in "12":
            return ch
    return None


def _print_template_debug_hints(cfg: dict) -> None:
    """根据模版根级开关在交互前提示含义（与 pipeline_06 / pipeline_07 行为一致）。"""
    if bool(cfg.get("local_tts_debug", False)):
        print("", file=sys.stderr)
        print(
            "模版提示 · local_tts_debug=true：旁白走本机 TTS，不调用 MiniMax "
            "voice_clone / 远程 T2A；本脚本若出现 MiniMax 选项菜单，↑/↓ 与缓存策略仍影响本机口播是否复用 minimax.cache。",
            file=sys.stderr,
        )
    if bool(cfg.get("render_debug", False)):
        print("", file=sys.stderr)
        print(
            "模版提示 · render_debug=true：成片阶段关闭 render.cache 增量缓存，"
            "便于排错（全量重算成片侧缓存相关步骤）。",
            file=sys.stderr,
        )


def prompt_minimax_voice_mode(cfg: dict) -> bool:
    """
    询问用户是否强制走远程 API（不复用 minimax 复刻/T2A 缓存）。

    Returns:
        True  → 等价于传入 --no-minimax-cache（远程 voice_clone 如需 + T2A）
        False → 使用本地缓存策略（与默认一致）
    """
    _print_template_debug_hints(cfg)
    picked = _prompt_voice_menu_tui()
    if picked is not None:
        return picked

    print("", file=sys.stderr)
    print("MiniMax 语音：请选择本次执行方式（终端不支持箭头菜单时回退为输入数字）", file=sys.stderr)
    print(
        "  [1] 远程 API — 强制 voice_clone（若需要）与 T2A，不复用 minimax 缓存",
        file=sys.stderr,
    )
    print(
        "  [2] 本地缓存 — 复刻/T2A 指纹命中则跳过请求（默认，省额度、速度快）",
        file=sys.stderr,
    )
    print(
        "输入 1 或 2 后按回车即开始后续流程（直接回车等同 2）。",
        file=sys.stderr,
    )
    while True:
        try:
            raw = _read_line_crlf_compat(
                "请输入 1 或 2（直接回车等同 2）: ",
            )
        except EOFError:
            print("", file=sys.stderr)
            return False
        choice = _parse_voice_mode_choice(raw)
        if choice is None:
            print("无效输入，请只输入 1 或 2（或留空表示 2）。", file=sys.stderr)
            continue
        use_remote = choice == "1"
        _emit_voice_choice_confirmation(use_remote)
        return use_remote


def build_minimax_argv(
    *,
    no_minimax_cache: bool,
    yes_skip_prompt: bool,
    cfg: dict,
) -> list[str]:
    """根据 CLI 与交互结果构造传给 pipeline_06 的 argv 片段。"""
    if no_minimax_cache:
        return ["--no-minimax-cache"]
    if bool(cfg.get("local_tts_debug", False)):
        # 本机 TTS，不经过 MiniMax voice_clone / 远程 T2A，无需询问远程/缓存
        return []
    if yes_skip_prompt:
        return []
    if not sys.stdin.isatty():
        return []
    if prompt_minimax_voice_mode(cfg):
        return ["--no-minimax-cache"]
    return []


def resolve_template_path(arg: str) -> Path:
    """支持：绝对路径、相对当前工作目录、相对 video-work 根目录。"""
    p = Path(arg).expanduser()
    if p.is_file():
        return p.resolve()
    q = VIDEO_WORK / arg
    if q.is_file():
        return q.resolve()
    raise SystemExit(
        f"找不到模版文件: {arg!r}\n"
        f"  已尝试: {p.resolve()}\n"
        f"  与: {q.resolve()}\n"
        "  请在 video-work 下执行，或传入绝对路径。"
    )


def main() -> None:
    ap = argparse.ArgumentParser(
        description="模版驱动全流程：MiniMax 声音复刻 + 分镜 T2A + 成片渲染",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="等价命令: python3 scripts/minimax/pipeline_06_minimax_tts_render.py <模版> [选项]",
    )
    ap.add_argument(
        "template",
        metavar="TEMPLATE",
        help="JSON / JSON5 口播模版路径（须含 scenes[] 与根级 output_name、canvas 等）",
    )
    ap.add_argument(
        "--skip-render",
        action="store_true",
        help="只生成旁白 MP3 与 .minimax.pipeline.json，不调用 pipeline_07",
    )
    ap.add_argument(
        "--voice-id",
        type=str,
        default=None,
        metavar="ID",
        help="已有 MiniMax voice_id 时跳过 voice_clone，仅 T2A",
    )
    ap.add_argument(
        "--no-minimax-cache",
        action="store_true",
        help="不复用复刻/T2A 缓存，强制请求 MiniMax API（若指定则不再交互询问）",
    )
    ap.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="跳过「远程 / 本地缓存」交互询问（默认按本地缓存执行）",
    )
    ns = ap.parse_args()

    cfg_path = resolve_template_path(ns.template)
    cfg = load_json_config(cfg_path.resolve())

    will_prompt_voice = (
        not ns.no_minimax_cache
        and not ns.yes
        and sys.stdin.isatty()
        and not bool(cfg.get("local_tts_debug", False))
    )
    if not will_prompt_voice:
        _print_template_debug_hints(cfg)

    argv_for_cache = build_minimax_argv(
        no_minimax_cache=ns.no_minimax_cache,
        yes_skip_prompt=ns.yes,
        cfg=cfg,
    )

    run(
        cfg_path,
        skip_render=ns.skip_render,
        reuse_voice_id=ns.voice_id,
        argv=argv_for_cache,
    )


if __name__ == "__main__":
    main()
