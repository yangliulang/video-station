#!/usr/bin/env python3
"""
从口播模版一键跑完全流程（与 pipeline_06 相同逻辑）：

  1. 各镜 MiniMax T2A（需 account/minimax.env 中 MINIMAX_TTS_VOICE_ID 或场景 minimax.voice_id / --voice-id）
  2. 输出 voice/<stem>_sNNN.mp3，并写入 scenes[].audio
  3. 写出 scene/.<stem>.pipeline.json
  4. 默认调用 pipeline_07_render_video 成片；也可只拼接并落盘完整口播音频

用法（建议在 video-work 根目录执行）：

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5

  交互式终端：未开 local_tts_debug 时列出 MiniMax 选项（↑↓ 移动，回车；不可用则回退 1/2）；
  若开了 local_tts_debug，则改为询问本机 TTS「强制重新合成 / 允许缓存」（仍共用 --no-minimax-cache，与 pipeline_06 一致）。
  若模版里开了 local_tts_debug / render_debug，会在交互前打印对应说明。
  自动化可加 -y 跳过上述询问（默认允许缓存）；已带 --no-minimax-cache 时不再询问（仍会先打印模版提示）。

  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --voice-id 已有音色ID
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --skip-render
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --audio-only
  python3 scripts/render_from_template.py scene/pipeline_scene_template.json5 --no-minimax-cache

依赖与说明见 scripts/minimax/pipeline_06_minimax_tts_render.py、account/minimax.env、requirements.txt。
"""

from __future__ import annotations

import argparse
import os
import select
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

VIDEO_WORK = Path(__file__).resolve().parent.parent
SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
if str(SCRIPTS / "common") not in sys.path:
    sys.path.insert(0, str(SCRIPTS / "common"))

from load_json_config import load_json_config  # noqa: E402  # type: ignore[import-untyped]
from load_json_config import scene_skips_render_continue  # noqa: E402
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


def _term_cols() -> int:
    try:
        return max(40, shutil.get_terminal_size((80, 24)).columns)
    except OSError:
        return 80


def _cell_advance(ch: str) -> int:
    """终端显示宽度：中日韩等宽字符计 2，其余计 1（与常见等宽终端一致）。"""
    try:
        ea = unicodedata.east_asian_width(ch)
    except (TypeError, ValueError):
        return 1
    if ea in ("W", "F"):
        return 2
    if ea in ("A",):
        return 1
    return 1


def _display_width(s: str) -> int:
    return sum(_cell_advance(c) for c in s)


def _trunc_cells(s: str, max_cells: int) -> str:
    """按显示宽度截断，超出则加省略号（避免中文按 len 截断仍换行导致「阶梯」错位）。"""
    if max_cells < 1:
        return ""
    if _display_width(s) <= max_cells:
        return s
    if max_cells == 1:
        return "…"
    budget = max_cells - 1
    out: list[str] = []
    used = 0
    for c in s:
        adv = _cell_advance(c)
        if used + adv > budget:
            break
        out.append(c)
        used += adv
    return "".join(out) + "…"


def _minimax_menu_paint(sel: int) -> None:
    """在备用屏幕内整屏重绘；每行按列宽截断，禁止自动换行。"""
    w = _term_cols()
    title = _trunc_cells("MiniMax T2A 缓存策略 *", w)
    hint = _trunc_cells("↑↓ / j·k 移动 · 回车确认 · Esc=本地缓存(默认)", w)
    inner = w - 2
    row_remote = _trunc_cells("□ remote — 强制远程合成，不复用 minimax 旁路缓存", inner)
    row_local = _trunc_cells("□ local — 使用本地缓存；指纹命中则跳过 API（默认）", inner)
    lines: list[str] = [
        f"\033[1;94m{title}\033[0m",
        f"\033[2m{hint}\033[0m",
        "",
    ]
    for i, text in enumerate((row_remote, row_local)):
        if i == sel:
            lines.append(f"\033[94m>\033[0m \033[7m{text}\033[0m")
        else:
            lines.append(f"  {text}")
    sys.stderr.write("\033[2J\033[H")
    for line in lines:
        sys.stderr.write("\r\033[K" + line + "\n")
    sys.stderr.flush()


def _read_menu_key_unix(fd: int) -> str:
    """up / down / enter / esc / j / k / eof / unknown。"""
    b = os.read(fd, 1)
    if not b:
        return "eof"
    o = b[0]
    if o in (10, 13):
        return "enter"
    if o == 3:
        return "interrupt"
    if o == 27:  # ESC 或方向键前缀
        r, _, _ = select.select([fd], [], [], 0.06)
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
    if o in (106, 74):  # j
        return "down"
    if o in (107, 75):  # k
        return "up"
    return "unknown"


def _prompt_minimax_voice_list_ui_unix() -> bool | None:
    fd = sys.stdin.fileno()
    try:
        import termios
        import tty
    except ImportError:
        return None
    try:
        old = termios.tcgetattr(fd)
    except (OSError, termios.error):  # type: ignore[attr-defined]
        return None

    sel = 1
    result: bool | None = None
    user_interrupt = False
    try:
        tty.setraw(fd)
        sys.stderr.write("\033[?1049h\033[2J\033[H\033[?25l")
        sys.stderr.flush()
        _minimax_menu_paint(sel)
        while True:
            key = _read_menu_key_unix(fd)
            if key == "interrupt":
                user_interrupt = True
                break
            if key == "enter":
                result = sel == 0
                break
            if key == "up":
                sel = 0
                _minimax_menu_paint(sel)
            elif key == "down":
                sel = 1
                _minimax_menu_paint(sel)
            elif key == "esc":
                result = False
                break
            elif key == "eof":
                result = False
                break
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        except (OSError, termios.error):  # type: ignore[attr-defined]
            pass
        sys.stderr.write("\033[?25h\033[?1049l")
        sys.stderr.flush()

    if user_interrupt:
        sys.stderr.write("\n已中断，退出脚本执行。\n")
        sys.stderr.flush()
        raise SystemExit(130)

    if result is not None:
        sys.stderr.write(f"→ 已选：{'远程 T2A' if result else '本地缓存'}\n")
        if result:
            sys.stderr.write(
                "  追加参数：--no-minimax-cache（不读侧车跳过 API；合成成功后仍写 *.minimax.meta.json）\n"
            )
        else:
            sys.stderr.write(
                "  追加参数：无（未传 --no-minimax-cache；读侧车命中则跳过 API）\n"
            )
        sys.stderr.flush()
    return result


def _prompt_minimax_voice_list_ui_win() -> bool | None:
    try:
        import msvcrt
    except ImportError:
        return None

    sel = 1
    result: bool | None = None
    try:
        sys.stderr.write("\033[?1049h\033[2J\033[H\033[?25l")
        sys.stderr.flush()
        _minimax_menu_paint(sel)
        while True:
            ch = msvcrt.getwch()
            if ch in "\r\n":
                result = sel == 0
                break
            if ch == "\x1b":
                result = False
                break
            if ch in "\x00\xe0":
                ch2 = msvcrt.getwch()
                if ch2 == "H":
                    sel = 0
                    _minimax_menu_paint(sel)
                elif ch2 == "P":
                    sel = 1
                    _minimax_menu_paint(sel)
            elif ch in "kK":
                sel = 0
                _minimax_menu_paint(sel)
            elif ch in "jJ":
                sel = 1
                _minimax_menu_paint(sel)
    finally:
        sys.stderr.write("\033[?25h\033[?1049l")
        sys.stderr.flush()

    if result is not None:
        sys.stderr.write(f"→ 已选：{'远程 T2A' if result else '本地缓存'}\n")
        if result:
            sys.stderr.write(
                "  追加参数：--no-minimax-cache（不读侧车跳过 API；合成成功后仍写 *.minimax.meta.json）\n"
            )
        else:
            sys.stderr.write(
                "  追加参数：无（未传 --no-minimax-cache；读侧车命中则跳过 API）\n"
            )
        sys.stderr.flush()
    return result


def _prompt_minimax_voice_list_ui() -> bool | None:
    """类列表 TUI；失败返回 None 以回退为数字输入。"""
    if not sys.stdin.isatty():
        return None
    if sys.platform == "win32":
        return _prompt_minimax_voice_list_ui_win()
    return _prompt_minimax_voice_list_ui_unix()


def _print_template_debug_hints(cfg: dict) -> None:
    """根据模版根级开关在交互前提示含义（与 pipeline_06 / pipeline_07 行为一致）。"""
    if bool(cfg.get("local_tts_debug", False)):
        print("", file=sys.stderr)
        print(
            "模版 · local_tts_debug：本机 TTS，不经过 MiniMax。",
            file=sys.stderr,
        )
    if bool(cfg.get("render_debug", False)):
        print("", file=sys.stderr)
        print(
            "模版 · render_debug：成片关闭 render.cache 增量，全量重算成片缓存相关步骤。",
            file=sys.stderr,
        )


def prompt_minimax_voice_mode(cfg: dict) -> bool:
    """
    询问用户是否强制走远程 T2A（不复用 minimax T2A 缓存）。

    菜单第二项「local / 本地缓存」：不向 pipeline_06 追加任何 CLI 参数，即**不传**
    ``--no-minimax-cache``；**是否读侧车跳过 API** 由 ``minimax.cache``（默认 enabled）与
    ``MINIMAX_VOICE_CACHE`` 决定；远程合成成功后会写入 ``*.minimax.meta.json``。

    Returns:
        True  → 等价于传入 --no-minimax-cache（强制每次请求 API，**不读侧车跳过**；合成成功后仍会写侧车）
        False → 不追加参数；允许按 minimax.cache 读侧车命中则跳过 API
    """
    _print_template_debug_hints(cfg)
    picked = _prompt_minimax_voice_list_ui()
    if picked is not None:
        return picked
    while True:
        try:
            raw = _read_line_crlf_compat(
                "MiniMax [1]远程 [2]本地(默认) — 输入 1/2 回车： ",
            )
        except EOFError:
            sys.stderr.write("\n")
            sys.stderr.flush()
            return False
        choice = _parse_voice_mode_choice(raw)
        if choice is None:
            sys.stderr.write("无效，请输入 1 或 2（空=2）。\n")
            sys.stderr.flush()
            continue
        use_remote = choice == "1"
        sys.stderr.write(f"→ {'远程 T2A' if use_remote else '本地缓存'}\n")
        if use_remote:
            sys.stderr.write(
                "  追加参数：--no-minimax-cache（不读侧车跳过 API；合成成功后仍写 *.minimax.meta.json）\n"
            )
        else:
            sys.stderr.write(
                "  追加参数：无（未传 --no-minimax-cache；读侧车命中则跳过 API）\n"
            )
        sys.stderr.flush()
        return use_remote


def prompt_local_tts_cache_mode(_cfg: dict) -> bool:
    """
    ``local_tts_debug: true`` 时询问本机 TTS（edge_tts / say 等）是否强制重新合成。

    与 MiniMax 分支共用 ``--no-minimax-cache``：在 pipeline_06 中与 ``minimax.cache``、
    本机 ``*.local_tts.meta.json`` 侧车同一套开关。

    Returns:
        True  → 追加 ``--no-minimax-cache``（不读侧车、强制重新合成）
        False → 不追加参数；允许按缓存命中则跳过合成
    """
    print("", file=sys.stderr)
    print(
        "本机 TTS（local_tts_debug）：不向 MiniMax 请求远程 T2A。选项与正式流程共用参数名。",
        file=sys.stderr,
    )
    while True:
        try:
            raw = _read_line_crlf_compat(
                "本机 TTS [1]强制重新合成 [2]允许缓存命中(默认) — 输入 1/2 回车： ",
            )
        except EOFError:
            sys.stderr.write("\n")
            sys.stderr.flush()
            return False
        choice = _parse_voice_mode_choice(raw)
        if choice is None:
            sys.stderr.write("无效，请输入 1 或 2（空=2）。\n")
            sys.stderr.flush()
            continue
        force = choice == "1"
        sys.stderr.write(f"→ {'强制重新合成' if force else '允许缓存命中'}\n")
        if force:
            sys.stderr.write(
                "  追加参数：--no-minimax-cache（不读本机 TTS 侧车；合成后仍写 *.local_tts.meta.json）\n"
            )
        else:
            sys.stderr.write(
                "  追加参数：无（未传 --no-minimax-cache；读侧车命中则跳过合成）\n"
            )
        sys.stderr.flush()
        return force


def build_minimax_argv(
    *,
    no_minimax_cache: bool,
    yes_skip_prompt: bool,
    cfg: dict,
) -> list[str]:
    """根据 CLI 与交互结果构造传给 pipeline_06 的 argv 片段。

    返回 ``[]`` 表示不追加任何与缓存相关的参数（默认允许读侧车）；
    返回 ``[\"--no-minimax-cache\"]`` 表示强制重新合成（MiniMax 即不读侧车、请求 API；
    local_tts_debug 即不读本机 TTS 侧车）。
    """
    if no_minimax_cache:
        return ["--no-minimax-cache"]
    if yes_skip_prompt:
        return []
    if not sys.stdin.isatty():
        return []
    if bool(cfg.get("local_tts_debug", False)):
        if prompt_local_tts_cache_mode(cfg):
            return ["--no-minimax-cache"]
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


def _default_audio_output(cfg: dict) -> Path:
    """按 output_name 同目录生成 `<视频名>_spoken.mp3`（浏览器预览比 m4a 更稳）。"""
    raw = str(cfg.get("output_name") or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ".." in Path(raw).parts:
        raise SystemExit("模版根级 output_name 为空或非法，无法确定拼接口播音频路径")
    rel = Path(raw)
    stem = rel.stem or "video"
    return VIDEO_WORK / "output" / rel.parent / f"{stem}_spoken.mp3"


def _resolve_audio_output(arg: str | None, cfg: dict) -> Path:
    out = Path(arg).expanduser() if arg else _default_audio_output(cfg)
    if not out.is_absolute():
        out = VIDEO_WORK / out
    out = out.resolve()
    output_root = (VIDEO_WORK / "output").resolve()
    try:
        out.relative_to(output_root)
    except ValueError as e:
        raise SystemExit("拼接口播音频必须保存到 video-work/output/ 目录内") from e
    if out.suffix.lower() not in {".mp3", ".m4a", ".mp4"}:
        raise SystemExit("拼接口播音频输出仅支持 .mp3 / .m4a / .mp4")
    return out


def _concat_pipeline_narration(cfg_path: Path, output_path: Path) -> None:
    """按分镜顺序拼接 pipeline_06 落盘的旁白；有 bridge 口播时紧随本镜加入。"""
    pipeline_path = cfg_path.parent / f".{cfg_path.stem}.pipeline.json"
    cfg = load_json_config(pipeline_path)
    scenes = cfg.get("scenes")
    if not isinstance(scenes, list):
        raise SystemExit(f"中间配置 scenes 无效: {pipeline_path}")

    parts: list[Path] = []
    for i, scene in enumerate(scenes, start=1):
        if not isinstance(scene, dict) or scene_skips_render_continue(scene):
            continue
        audio = str(scene.get("audio") or "").strip()
        if not audio:
            raise SystemExit(f"镜{i}未生成 audio，无法拼接完整口播")
        audio_path = (VIDEO_WORK / audio).resolve()
        if not audio_path.is_file():
            raise SystemExit(f"镜{i}音频不存在: {audio}")
        parts.append(audio_path)
        bridge = scene.get("bridge_after")
        if isinstance(bridge, dict):
            bridge_audio = str(bridge.get("_pipeline_bridge_tts_mp3") or "").strip()
            if bridge_audio:
                bridge_path = (VIDEO_WORK / bridge_audio).resolve()
                if not bridge_path.is_file():
                    raise SystemExit(f"镜{i} bridge 口播音频不存在: {bridge_audio}")
                parts.append(bridge_path)

    if not parts:
        raise SystemExit("没有可拼接的口播音频")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("未找到 ffmpeg，无法拼接口播音频")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    filters: list[str] = []
    # 源多为 MiniMax 32k mono mp3；统一到 44.1k mono 再一次编码，避免分段 AAC 时基/浏览器试听异常
    for i, part in enumerate(parts):
        inputs.extend(["-i", str(part)])
        filters.append(
            f"[{i}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=mono[a{i}]"
        )
    labels = "".join(f"[a{i}]" for i in range(len(parts)))
    filters.append(f"{labels}concat=n={len(parts)}:v=0:a=1[outa]")
    ext = output_path.suffix.lower()
    if ext == ".mp3":
        encode = [
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            "-write_xing",
            "1",
        ]
    else:
        encode = [
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
        ]
    cmd = [
        ffmpeg,
        "-y",
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[outa]",
        *encode,
        str(output_path),
    ]
    print(f"\n拼接口播音频 · {len(parts)} 段 → {output_path.relative_to(VIDEO_WORK)}", flush=True)
    proc = subprocess.run(cmd, cwd=str(VIDEO_WORK), check=False)
    if proc.returncode != 0:
        raise SystemExit(proc.returncode)
    print(f"完整口播音频已落盘: {output_path.relative_to(VIDEO_WORK)}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(
        description="模版驱动全流程：MiniMax 分镜 T2A + 成片渲染（需配置 voice_id）",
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
        help="只生成旁白 MP3 与 .pipeline.json，不调用 pipeline_07",
    )
    ap.add_argument(
        "--audio-only",
        action="store_true",
        help="生成各镜旁白后拼接为完整口播音频并落盘，不调用 pipeline_07 渲染视频",
    )
    ap.add_argument(
        "--audio-output",
        type=str,
        default=None,
        metavar="PATH",
        help="完整口播音频路径，须位于 output/ 内；默认取 output_name 同目录的 <stem>_spoken.m4a",
    )
    ap.add_argument(
        "--voice-id",
        type=str,
        default=None,
        metavar="ID",
        help="MiniMax voice_id（覆盖 MINIMAX_TTS_VOICE_ID / minimax.voice_id）",
    )
    ap.add_argument(
        "--no-minimax-cache",
        action="store_true",
        help="不复用侧车缓存：MiniMax 时强制请求 API；local_tts_debug 时强制重合成本机 TTS（若指定则不再交互询问）",
    )
    ap.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="跳过缓存相关交互（MiniMax 远程/本地 或 本机 TTS 强制/允许；默认按允许缓存）",
    )
    ns = ap.parse_args()
    if ns.skip_render and ns.audio_only:
        ap.error("--skip-render 与 --audio-only 不能同时使用")
    if ns.audio_output and not ns.audio_only:
        ap.error("--audio-output 仅可与 --audio-only 一起使用")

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
        skip_render=ns.skip_render or ns.audio_only,
        reuse_voice_id=ns.voice_id,
        argv=argv_for_cache,
    )
    if ns.audio_only:
        _concat_pipeline_narration(
            cfg_path,
            _resolve_audio_output(ns.audio_output, cfg),
        )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.stderr.write("\n已中断，退出脚本执行。\n")
        sys.stderr.flush()
        raise SystemExit(130)
