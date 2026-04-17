#!/usr/bin/env python3
"""
删除 video-work 内与管线相关的缓存与可选生成物：

默认删除（存在则整目录移除）：
  - minimax/voice/.minimax_cache   — MiniMax 复刻指纹缓存、整段 T2A、mixin_t2a 等
  - .render_cache                  — pipeline_07 增量渲染缓存

可选：
  --voice-artifacts  删除 minimax/voice 下常见生成物（*.mp3、*.m4a、旁路 meta 等），
                     不碰 account/ 与其它目录

建议在 video-work 根目录执行：
  python3 scripts/tools/clean_pipeline_caches.py
  python3 scripts/tools/clean_pipeline_caches.py -y
  python3 scripts/tools/clean_pipeline_caches.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent
if str(_SCRIPTS / "common") not in sys.path:
    sys.path.insert(0, str(_SCRIPTS / "common"))

from paths import (  # noqa: E402
    DEFAULT_MINIMAX_CACHE_DIR_REL,
    MINIMAX_VOICE_DIR,
    video_work_root,
)


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    try:
        for root, _dirs, files in os.walk(path):
            for name in files:
                fp = Path(root) / name
                try:
                    total += fp.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _file_or_dir_size(path: Path) -> int:
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    return _dir_size(path)


def _fmt_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{n / 1024:.1f} KiB"
    if n < 1024**3:
        return f"{n / 1024**2:.1f} MiB"
    return f"{n / 1024**3:.2f} GiB"


def _safe_under_root(root: Path, p: Path) -> bool:
    try:
        rp = p.resolve()
        rr = root.resolve()
        return rp == rr or rr in rp.parents
    except OSError:
        return False


def _rmtree_safe(root: Path, target: Path) -> tuple[bool, str]:
    if not target.exists():
        return True, "（不存在，跳过）"
    if not _safe_under_root(root, target):
        return False, "拒绝：路径不在 video-work 内"
    sz = _file_or_dir_size(target)
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return True, f"已删除（约 {_fmt_bytes(sz)}）"


_VOICE_ARTIFACT_SUFFIXES = (
    ".mp3",
    ".m4a",
    ".mp3.minimax.meta.json",
    ".m4a.local_tts.meta.json",
)


def _is_voice_artifact(path: Path, voice_dir: Path) -> bool:
    if path.is_dir():
        return False
    try:
        rel = path.relative_to(voice_dir)
    except ValueError:
        return False
    if rel.parts and rel.parts[0] == ".minimax_cache":
        return False
    name = path.name
    if name.startswith("minimax_clone_") and name.endswith(".mp3"):
        return True
    return name.endswith(_VOICE_ARTIFACT_SUFFIXES)


def _iter_voice_artifacts(voice_dir: Path):
    if not voice_dir.is_dir():
        return
    for path in sorted(voice_dir.rglob("*")):
        if _is_voice_artifact(path, voice_dir):
            yield path


def _clean_voice_artifacts(voice_dir: Path) -> list[str]:
    out: list[str] = []
    for path in _iter_voice_artifacts(voice_dir):
        try:
            rel = path.relative_to(voice_dir)
            path.unlink()
            out.append(f"已删除 {MINIMAX_VOICE_DIR / rel}")
        except OSError as e:
            out.append(f"失败 {path}: {e}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="清理渲染与 MiniMax T2A/复刻缓存目录")
    ap.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="不询问，直接删除",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="只列出将删除的路径与估算大小，不执行删除",
    )
    ap.add_argument(
        "--voice-artifacts",
        action="store_true",
        help="额外删除 minimax/voice 下生成的 mp3/m4a 与旁路 meta",
    )
    ns = ap.parse_args()

    root = video_work_root()
    targets: list[Path] = [
        root / DEFAULT_MINIMAX_CACHE_DIR_REL,
        root / ".render_cache",
    ]

    plan: list[str] = []
    for t in targets:
        if not t.exists():
            plan.append(f"{t.relative_to(root)}: （不存在，跳过）")
            continue
        if not _safe_under_root(root, t):
            print(f"拒绝：非法路径 {t}", file=sys.stderr)
            raise SystemExit(1)
        sz = _file_or_dir_size(t)
        plan.append(f"{t.relative_to(root)}: 约 {_fmt_bytes(sz)}")

    voice_extra: list[str] = []
    if ns.voice_artifacts:
        vd = root / MINIMAX_VOICE_DIR
        if vd.is_dir():
            paths = list(_iter_voice_artifacts(vd))
            sz = sum(p.stat().st_size for p in paths)
            voice_extra.append(
                f"{MINIMAX_VOICE_DIR.as_posix()}/ 下将删除生成物 {len(paths)} 个文件（约 {_fmt_bytes(sz)}）"
            )
        else:
            voice_extra.append(f"{MINIMAX_VOICE_DIR.as_posix()}/: （目录不存在）")

    print("将处理以下缓存目录（相对 video-work 根）：")
    print("\n".join(plan))
    if voice_extra:
        print("\n".join(voice_extra))

    if ns.dry_run:
        print("\n[dry-run] 未执行删除。")
        return

    if not ns.yes:
        try:
            ans = input("\n确认删除？(y/N) ").strip().lower()
        except EOFError:
            ans = "n"
        if ans not in ("y", "yes"):
            print("已取消。", file=sys.stderr)
            raise SystemExit(1)

    err = 0
    for t in targets:
        ok, msg = _rmtree_safe(root, t)
        print(f"{t.relative_to(root)}: {msg}")
        if not ok:
            err = 1

    if ns.voice_artifacts:
        for line in _clean_voice_artifacts(root / MINIMAX_VOICE_DIR):
            print(line)

    if err:
        raise SystemExit(1)
    print("完成。")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.stderr.write("\n已中断，退出脚本执行。\n")
        raise SystemExit(130)
