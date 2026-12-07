"""engine.kv_cache: the KV cache kept in q8_0 rather than f16 (2026-11-24,
from XDA's local-LLM settings advice, measured on the SSE4.2 engine)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import modes, slotcache
from nemo.config import Config


def cfg_with(kv=None) -> Config:
    cfg = Config.load(Path("/nonexistent"))
    if kv is not None:
        cfg.data.setdefault("engine", {})["kv_cache"] = kv
    return cfg


def started_with(cfg):
    """The command modes.start would run for the design mode."""
    state = Path(tempfile.mkdtemp()) / "mode.pid"
    popen = mock.Mock(return_value=mock.Mock(pid=4242, poll=lambda: None))
    with mock.patch.object(modes, "STATE", state), \
         mock.patch.object(modes, "mem_available_mb", return_value=8000), \
         mock.patch.object(modes, "engine_path", return_value="CPU-ENGINE"), \
         mock.patch.object(modes, "llama_binary_runs", return_value=(True, "")), \
         mock.patch.object(modes, "model_path", return_value=Path("qwen3-4b.gguf")), \
         mock.patch.object(modes, "stop"), \
         mock.patch("subprocess.run", return_value=mock.Mock(stdout="", stderr="")), \
         mock.patch("subprocess.Popen", popen), \
         mock.patch.object(modes, "_wait_ready", return_value=True):
        ok, msg = modes.start(cfg, "design")
    assert ok, msg
    return popen.call_args[0][0]


class TestKvCache(unittest.TestCase):
    def test_the_setting_is_read_and_a_typo_falls_back_to_f16(self):
        self.assertIn(modes.kv_type(cfg_with()), modes.KV_TYPES)
        self.assertEqual(modes.kv_type(cfg_with("q8_0")), "q8_0")
        self.assertEqual(modes.kv_type(cfg_with(" Q8_0 ")), "q8_0")
        for bad in ("q4_0", "q8", "", None, "f32"):
            self.assertEqual(modes.kv_type(cfg_with(bad)), "f16", bad)

    def test_a_mode_may_name_its_own(self):
        cfg = cfg_with("f16")
        self.assertEqual(modes.kv_type(cfg, {"kv_cache": "q8_0"}), "q8_0")
        self.assertEqual(modes.kv_type(cfg_with("q8_0"), {"kv_cache": "f16"}), "f16")
        self.assertEqual(modes.kv_type(cfg_with("q8_0"), {}), "q8_0")
        self.assertEqual(modes.kv_type(cfg, {"kv_cache": "bogus"}), "f16")
        cfg.mode("design")["kv_cache"] = "q8_0"   # the table this platform reads
        self.assertEqual(cfg.mode("design").get("kv_cache"), "q8_0")
        cmd = started_with(cfg)
        self.assertEqual(cmd[cmd.index("-ctk") + 1], "q8_0")

    def test_the_laptop_design_mode_has_it_and_no_other_mode_does(self):
        # Owner, 2026-11-24: on for design (Nemo's eval SHIP), not for talk
        # (DON'T SHIP), and not on the desktop's GPU modes (not evaluated).
        from nemo.config import DEFAULTS
        for table in ("modes", "modes_windows"):
            for name, spec in DEFAULTS[table].items():
                want = "q8_0" if name == "design" else "f16"
                self.assertEqual(modes.kv_type(cfg_with(), spec), want, (table, name))
        for name, spec in DEFAULTS["modes_desktop"].items():
            self.assertEqual(modes.kv_type(cfg_with(), spec), "f16", name)
        cmd = started_with(cfg_with())
        self.assertEqual(cmd[cmd.index("-ctk") + 1], "q8_0")

    def test_f16_adds_no_flags(self):
        cfg = cfg_with("f16")
        cfg.mode("design")["kv_cache"] = "f16"
        cmd = started_with(cfg)
        for flag in ("-ctk", "-ctv", "-fa"):
            self.assertNotIn(flag, cmd)

    def test_q8_0_sets_both_halves_and_flash_attention(self):
        # V in q8_0 needs flash attention: without it llama.cpp will not make the context.
        cmd = started_with(cfg_with("q8_0"))
        self.assertEqual(cmd[cmd.index("-ctk") + 1], "q8_0")
        self.assertEqual(cmd[cmd.index("-ctv") + 1], "q8_0")
        self.assertEqual(cmd[cmd.index("-fa") + 1], "on")

    def test_a_saved_reading_is_kept_apart_per_kv_type(self):
        home = Path(tempfile.mkdtemp())
        gguf = home / "m.gguf"
        gguf.write_bytes(b"x" * 10)
        f16 = slotcache.folder_for(home, gguf, 4096)
        self.assertEqual(f16.name, "m-10-c4096")              # the name it always had
        self.assertEqual(slotcache.folder_for(home, gguf, 4096, "f16"), f16)
        self.assertEqual(slotcache.folder_for(home, gguf, 4096, "q8_0").name, "m-10-c4096-kq8_0")

    def test_the_cache_folder_follows_the_setting(self):
        cmd = started_with(cfg_with("q8_0"))
        if "--slot-save-path" in cmd:
            self.assertTrue(cmd[cmd.index("--slot-save-path") + 1].endswith("-kq8_0"))


if __name__ == "__main__":
    unittest.main()
