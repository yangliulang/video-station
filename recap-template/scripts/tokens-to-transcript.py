#!/usr/bin/env python3
"""whisper.cpp 全量 token JSON -> hyperframes 归一化 transcript.json

whisper 的 BPE token 会把多字节 UTF-8 字符切到相邻 token 里，
这里按字节流重新拼合，得到逐字（或逐 ASCII 词片）时间戳。

用法: python3 scripts/tokens-to-transcript.py whisper-full.json transcript.json
"""
import json
import sys

src, dst = sys.argv[1], sys.argv[2]
data = json.loads(open(src, "rb").read().decode("utf-8", errors="surrogateescape"))

words = []
for seg in data["transcription"]:
    buf = b""
    buf_start = None
    buf_end = None
    for tok in seg["tokens"]:
        text = tok["text"]
        if text.startswith("[_") and text.endswith("]"):
            continue  # [_BEG_] / [_TT_xxx] 等特殊 token
        # surrogateescape 还原成原始字节
        b = text.encode("utf-8", errors="surrogateescape")
        if buf_start is None:
            buf_start = tok["offsets"]["from"]
        buf += b
        buf_end = tok["offsets"]["to"]
        try:
            s = buf.decode("utf-8")
        except UnicodeDecodeError:
            continue  # 字符还没拼完整，继续吃下一个 token
        s = s.strip()
        if s:
            words.append({
                "text": s,
                "start": round(buf_start / 1000, 3),
                "end": round(buf_end / 1000, 3),
            })
        buf = b""
        buf_start = None
    # 段尾残留的非法字节直接丢弃（极少见）

for i, w in enumerate(words):
    w["id"] = f"w{i}"

with open(dst, "w", encoding="utf-8") as f:
    json.dump(words, f, ensure_ascii=False, indent=1)

print(f"wrote {len(words)} words -> {dst}")
print("first:", "".join(w["text"] for w in words[:20]))
print("last:", "".join(w["text"] for w in words[-20:]))
