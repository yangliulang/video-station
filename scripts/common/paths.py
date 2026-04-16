"""video-work / scripts 根路径（供子目录内脚本统一解析，避免 parent 层数写错）。"""

from __future__ import annotations

from pathlib import Path

__all__ = [
    "video_work_root",
    "scripts_dir",
    "MINIMAX_VOICE_DIR",
    "DEFAULT_MINIMAX_CACHE_DIR_REL",
]

# 相对 video-work：MiniMax T2A MP3、静音拼接、复刻试听等产物目录
MINIMAX_VOICE_DIR = Path("minimax/voice")
# 默认复刻/T2A 增量缓存根（可在配置 minimax.cache.dir 覆盖）
DEFAULT_MINIMAX_CACHE_DIR_REL = Path("minimax/voice/.minimax_cache")


def video_work_root() -> Path:
    """仓库 `video-work` 根目录。"""
    return Path(__file__).resolve().parents[2]


def scripts_dir() -> Path:
    """`scripts/` 目录（含 common、render、minimax 等子文件夹）。"""
    return Path(__file__).resolve().parents[1]
