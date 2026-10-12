#!/usr/bin/env python3
"""minimax_voice_cache：注音词典按正文命中入指纹。"""

from __future__ import annotations

import unittest

from minimax_voice_cache import (
    applicable_pronunciation_dict,
    t2a_cache_key,
    t2a_identity,
)

FULL_DICT = {
    "tone": [
        # 样貌义 zhǎngxiàng；拼音注音易飘，同音「掌相」钉死
        "长相/掌相",
        # 同音「常」钉死 chang2；拼音混写 MiniMax 易念成「时序列/西教」
        "长序列/常序列",
        "SENet/S E Net",
        "CBAM/C B A M",
        "ECA/E C A",
    ]
}


class ApplicablePronunciationDictTests(unittest.TestCase):
    def test_no_hit_returns_none(self) -> None:
        self.assertIsNone(
            applicable_pronunciation_dict("今天是第四期，整套一共十五期。", FULL_DICT)
        )

    def test_long_sequence_only(self) -> None:
        text = "有的偏底层计算，有的偏图像，有的偏长序列和效率。"
        got = applicable_pronunciation_dict(text, FULL_DICT)
        self.assertEqual(got, {"tone": ["长序列/常序列"]})

    def test_appearance_only(self) -> None:
        text = "麻烦的长相就不太一样了。"
        got = applicable_pronunciation_dict(text, FULL_DICT)
        self.assertEqual(got, {"tone": ["长相/掌相"]})

    def test_senet_hit(self) -> None:
        text = "先看最经典的那条路，叫 SENet。"
        got = applicable_pronunciation_dict(text, FULL_DICT)
        self.assertEqual(got, {"tone": ["SENet/S E Net"]})

    def test_multiple_hits_preserve_order(self) -> None:
        text = "SENet 和 ECA、CBAM 这几条线。"
        got = applicable_pronunciation_dict(text, FULL_DICT)
        self.assertEqual(
            got,
            {"tone": ["SENet/S E Net", "CBAM/C B A M", "ECA/E C A"]},
        )

    def test_invalid_rule_skipped(self) -> None:
        d = {"tone": ["没有斜杠", "长序列/常序列"]}
        got = applicable_pronunciation_dict("偏长序列", d)
        self.assertEqual(got, {"tone": ["长序列/常序列"]})


class T2aIdentityPronunciationScopeTests(unittest.TestCase):
    def _key(self, text: str, pron: dict | None) -> str:
        return t2a_cache_key(
            t2a_identity(
                text,
                "voice-test",
                "speech-2.8-hd",
                pronunciation_dict=pron,
            )
        )

    def test_identity_omits_dict_when_no_hit(self) -> None:
        tid = t2a_identity(
            "今天是第四期",
            "voice-test",
            "speech-2.8-hd",
            pronunciation_dict=FULL_DICT,
        )
        self.assertNotIn("pronunciation_dict", tid)

    def test_identity_keeps_only_hit_rule(self) -> None:
        tid = t2a_identity(
            "有的偏长序列和效率",
            "voice-test",
            "speech-2.8-hd",
            pronunciation_dict=FULL_DICT,
        )
        self.assertEqual(
            tid.get("pronunciation_dict"),
            {"tone": ["长序列/常序列"]},
        )

    def test_unrelated_rule_change_does_not_bust_other_scene(self) -> None:
        text = "麻烦的长相就不太一样了。"
        base = dict(FULL_DICT)
        base["tone"] = list(FULL_DICT["tone"])
        k1 = self._key(text, base)

        tweaked = {
            "tone": [
                "长相/掌相",
                "长序列/(chang2)(xu4)(lie4)",  # 无关分镜的规则被改掉
                "SENet/S E Net",
                "CBAM/C B A M",
                "ECA/E C A",
            ]
        }
        k2 = self._key(text, tweaked)
        self.assertEqual(k1, k2)

    def test_matching_rule_change_busts_that_scene(self) -> None:
        text = "有的偏长序列和效率。"
        k1 = self._key(text, FULL_DICT)
        tweaked = {
            "tone": [
                "长相/掌相",
                "长序列/(chang2)序列",
                "SENet/S E Net",
                "CBAM/C B A M",
                "ECA/E C A",
            ]
        }
        k2 = self._key(text, tweaked)
        self.assertNotEqual(k1, k2)


if __name__ == "__main__":
    unittest.main()
