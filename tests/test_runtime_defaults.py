"""Execution defaults reuse embedded toolbox definitions without weakening guards."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from lanyue import engine
from lanyue.engine import LegacyEngine


class RuntimeDefaultReuseTests(unittest.TestCase):
    def test_isolated_config_matches_the_previous_62_key_behavior(self):
        # Captured before replacing the local literal dictionary. This guards the
        # observable configuration, not whether the values are spelled out here.
        config = object.__new__(LegacyEngine).validate([], {})
        canonical = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        # 新增 7 个当期双难度活动难度默认值（均为 normal）；其余键名与取值逐字节保留旧指纹护栏。
        seven_new = {"XWUKONG_MODE", "XYAOYAO_MODE", "XYANGJIAN_MODE", "XSHASENG_MODE",
                     "DRAGON_MODE", "FIGHT_GM_MODE", "CHRISTMAS_MODE"}
        from lanyue.catalog import BOSS_KEYS
        extra={key.removeprefix('RUN_ACT_')+'_ROUNDS' for key in BOSS_KEYS}
        self.assertEqual(len(config),83)
        # New opt-in renewal must default to claim-only; previous keys/values intact.
        self.assertEqual(config.pop("PET_COLLECT_MODE"), "claim")
        self.assertEqual(len(config),82)
        self.assertTrue(all(config[k]==1 for k in extra))
        config={k:v for k,v in config.items() if k not in extra}
        self.assertEqual(len(config),71)
        self.assertEqual(hashlib.sha256(json.dumps(config,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(), "4371047f491ed2e5b3c9772bd0eece1dc8d041efd1c89ce06fcf516d58c36768")
        for field in seven_new:
            self.assertEqual(config[field], "normal")
        prev64 = {key: value for key, value in config.items() if key not in seven_new}
        self.assertEqual(len(prev64), 64)
        prev64_digest = hashlib.sha256(json.dumps(prev64, ensure_ascii=False, sort_keys=True,
                                                  separators=(",", ":")).encode("utf-8")).hexdigest()
        self.assertEqual(prev64_digest, "ffe16f74ddc14dc31852583ba9bce3fbc6a6089e38430ef670b7dec84a76ba7e")
        previous = {key: value for key, value in prev64.items()
                    if key not in {"XBAJIE_MODE", "XBAILONG_MODE"}}
        self.assertEqual(len(previous), 62)
        old_digest = hashlib.sha256(json.dumps(previous, ensure_ascii=False, sort_keys=True,
                                               separators=(",", ":")).encode("utf-8")).hexdigest()
        self.assertEqual(old_digest, "076fd68032833482fa85b034f44f70c98ffb02613faf9112b2eca052eabce1d6")

    def test_defaults_have_one_upstream_source_and_explicit_local_patches(self):
        # 57 个内置默认键（新增 PET_COLLECT_MODE）与 26 个隔离安全补丁。
        self.assertEqual(len(engine._TOOLBOX_RUNTIME_KEYS), 57)
        self.assertIn("PET_COLLECT_MODE", engine._TOOLBOX_RUNTIME_KEYS)
        self.assertTrue({"XBAJIE_MODE", "XBAILONG_MODE"} <= engine._TOOLBOX_RUNTIME_KEYS)
        self.assertFalse({"XBAJIE_MODE", "XBAILONG_MODE"} & engine._LANYUE_RUNTIME_PATCHES.keys())
        self.assertEqual(len(engine._LANYUE_RUNTIME_PATCHES), 26)
        self.assertEqual(engine._TOOLBOX_RUNTIME_KEYS & engine._LANYUE_RUNTIME_PATCHES.keys(), set())
        config = engine._toolbox_runtime_defaults()
        self.assertEqual(config, object.__new__(LegacyEngine).validate([], {}))

    def test_mutating_a_validated_config_cannot_change_later_runs(self):
        runner = object.__new__(LegacyEngine)
        first = runner.validate([], {})
        first["ELITE_SWEEP_ROWS"].append({"mid": 1})
        first["STAGE_OVERRIDE"]["forest"] = 1
        second = runner.validate([], {})
        self.assertEqual(second["ELITE_SWEEP_ROWS"], [])
        self.assertEqual(second["STAGE_OVERRIDE"], {"forest": None, "ten": None, "nine": None})

    def test_free_guards_override_permissive_values_in_a_different_embedded_copy(self):
        source = (engine.DEFAULT_APP_DIR / "daily_auto.py").read_text(encoding="utf-8")
        original = "NIGHTMARE_CARD_PAID = False"
        self.assertIn(original, source)
        altered = source.replace(original, "NIGHTMARE_CARD_PAID = True", 1)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "daily_auto.py").write_text(altered, encoding="utf-8")
            config = engine._toolbox_runtime_defaults(tmp)
        self.assertIs(config["NIGHTMARE_CARD_PAID"], False)
        self.assertEqual(config["ARENA_PAID_EXTRA_TIMES"], 0)
        self.assertEqual(config["PET_ARENA_PAID_EXTRA_TIMES"], 0)
        self.assertIs(config["FOREST_AUTO_CRYSTAL"], False)

    def test_missing_upstream_default_fails_instead_of_silently_using_another_value(self):
        with self.assertRaisesRegex(ValueError, "执行默认值不完整"):
            engine._read_toolbox_runtime_defaults.__wrapped__("FLUSHOU_MODE = 'all'\n")


if __name__ == "__main__":
    unittest.main()
