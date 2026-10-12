#!/usr/bin/env python3
"""口播写入 scene JSON5 之后，给函数调用义的「调」钉死第四声。

MiniMax 行内 `调(diao4)` 经常被忽略，仍按词读成 tiáo（拼音易飘）。
复刻稿把「调」换成同音「掉」（只读 diào），字幕 `text` 仍写「调」。

`调用` 是整词，标 `调用(diao4)(yong4)`，不要写成 `掉用`（会拆成两个字）。
禁止拼音在前：`(diao4)调` 会把字吃掉。

用法（在替换口播之后）：

  python3 scripts/topic/apply_minimax_tts_annotations.py \\
    --scene scene/test.json5
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_SCRIPTS_DIR / "common"))

from load_json_config import dump_json_config, load_json_config  # noqa: E402

DEFAULT_SCENE = ROOT / "scene" / "test.json5"
CALL_TOKEN = "\x00CALL\x00"


def annotate_diao4(text: str) -> str:
    """调用 → 调用(diao4)(yong4)；其余「调」→「掉」。禁止拼音在前、禁止掉用。"""
    s = str(text)
    s = s.replace("调用(diao4)(yong4)", "调用")
    s = s.replace("(diao4)调用", "调用")
    s = s.replace("(diao4)调", "调")
    s = s.replace("调(diao4)", "调")
    s = s.replace("调用", CALL_TOKEN)
    s = s.replace("调", "掉")
    s = s.replace(CALL_TOKEN, "调用(diao4)(yong4)")
    # 「不当最终输出」要读 dāng（第一声），不当「不妥当」的 dàng。
    # 行内拼音会被忽略；铛只读 dāng，只写在 tts_text。
    s = s.replace("不当(bu4)(dang1)", "不当")
    s = s.replace("不当最终输出", "不铛最终输出")
    # 「重规划」的「重」读 chóng（第二声），不要读成重量的 zhòng。
    # Tarsier / MiniMax 会忽略 重规划(chong2)(gui1)(hua4)，仍按「重」读第四声。
    # 只在 tts_text 换成只读 chóng 的「崇」，字幕 text 仍写「重」。
    s = s.replace("重规划(chong2)(gui1)(hua4)", "重规划")
    s = s.replace("崇规划", "重规划")
    s = s.replace("重规划", "崇规划")
    return s


def speakable_paths(text: str) -> str:
    """斜杠路径不能进 pronunciation_dict（`/` 是分隔符），只改 tts_text。"""
    s = str(text)
    s = s.replace("/private/tmp/demo-repo", "private tmp demo-repo")
    s = s.replace("/tmp/demo-repo", "tmp demo-repo")
    s = s.replace("/etc/passwd", "etc passwd")
    return s


def build_tts_text(subtitle: str) -> str:
    return speakable_paths(annotate_diao4(subtitle))


def apply_to_scenes(scenes: list) -> tuple[list[int], list[int]]:
    """按字幕 text 重建 tts_text。返回 (写了 tts 的 1-based 镜号, 清掉 tts 的镜号)。"""
    tagged: list[int] = []
    cleared: list[int] = []
    for idx, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        text = str(scene.get("text") or "")
        tts = build_tts_text(text)
        old = scene.get("tts_text")
        if tts != text:
            scene["tts_text"] = tts
            if old != tts:
                tagged.append(idx + 1)
        else:
            if "tts_text" in scene:
                scene.pop("tts_text", None)
                cleared.append(idx + 1)
    return tagged, cleared


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="给 scene JSON5 的函数调用义「调」钉死第四声：tts_text 里「调」改成「掉」，「调用」整词后注音。"
    )
    parser.add_argument(
        "--scene",
        default=str(DEFAULT_SCENE),
        help=f"目标 scene JSON5，默认 {DEFAULT_SCENE}",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只打印将改的镜号，不写盘。",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    scene_path = Path(args.scene).expanduser()
    if not scene_path.is_absolute():
        scene_path = (ROOT / scene_path).resolve()
    if not scene_path.is_file():
        print(f"scene 文件不存在: {scene_path}", file=sys.stderr)
        return 1

    cfg = load_json_config(scene_path)
    scenes = cfg.get("scenes") if isinstance(cfg.get("scenes"), list) else []
    tagged, cleared = apply_to_scenes(scenes)

    print(f"目标: {scene_path}")
    print(f"掉 / 调用注音 / 路径 tts_text: {tagged if tagged else '(无变动)'}")
    if cleared:
        print(f"已清掉多余 tts_text: {cleared}")

    prefix_hits = []
    split_hits = []
    drop_call_hits = []
    leftover_diao_hits = []
    for i, scene in enumerate(scenes, start=1):
        tts = str(scene.get("tts_text") or scene.get("text") or "")
        if "(diao4)调" in tts:
            prefix_hits.append(i)
        if "调(diao4)用" in tts:
            split_hits.append(i)
        if "掉用" in tts:
            drop_call_hits.append(i)
        stripped = tts.replace("调用(diao4)(yong4)", "").replace("调用", "")
        if "调" in stripped:
            leftover_diao_hits.append(i)
    if prefix_hits or split_hits or drop_call_hits or leftover_diao_hits:
        print(
            f"校验失败 拼音在前: {prefix_hits}  拆开调用: {split_hits}  "
            f"掉用: {drop_call_hits}  残留调: {leftover_diao_hits}",
            file=sys.stderr,
        )
        return 1

    if args.dry_run:
        print("(--dry-run) 未写入文件。")
        return 0

    if not tagged and not cleared:
        print("无需写盘。")
        return 0

    dump_json_config(scene_path, cfg)
    print(f"已写入: {scene_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
