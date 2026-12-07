"""Sound effects made by code (owner 2026-12-06, "look at improving their skills": the
Audio department could make none)."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import asks, audio, soundfx as S


class AHome(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, _sandbox.home_env(self.t.name))
        self._env.start()
        from nemo.config import Config
        self.cfg = Config.load(Path("/nonexistent"))

    def tearDown(self):
        self._env.stop()
        self.t.cleanup()


class TestEveryEffect(unittest.TestCase):
    def test_each_is_made_never_clipped_and_the_same_each_time(self):
        for name in S.EFFECTS:
            out = S.samples(name)
            self.assertGreater(len(out), S.RATE * 0.015, name)
            self.assertLessEqual(max(abs(s) for s in out), 0.98, name)
            self.assertGreater(max(abs(s) for s in out), 0.05, name)       # not silent
            self.assertTrue(S.dc_free(out), name)
            self.assertEqual(out, S.samples(name), name)

    def test_pitch_and_length_are_held_to_their_range(self):
        self.assertAlmostEqual(len(S.samples("beep", length=2)) / len(S.samples("beep")), 2, 1)
        for bad in ({"pitch": 3}, {"length": 0.1}):
            with self.assertRaises(S.EffectError):
                S.samples("beep", **bad)
        with self.assertRaises(S.EffectError) as e:
            S.samples("trumpet")
        self.assertIn("beep", str(e.exception))


class TestOnTheShelf(AHome):
    def test_made_as_wav_a_dfplayer_plays(self):
        out = S.make(self.cfg, "chime")
        self.assertEqual(out, audio.shelf(self.cfg, "effects") / "chime.wav")
        with wave.open(str(out)) as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth()), (1, 2))
            self.assertIn(w.getframerate(), audio.DFPLAYER_RATES)
        self.assertEqual(S.make(self.cfg, "beep", pitch=1.5).name, "beep-p1.5-l1.wav")
        self.assertEqual(S.make(self.cfg, "beep", as_name="front door!").name, "front-door.wav")

    def test_the_command(self):
        from nemo import cli
        with mock.patch("builtins.print") as p:
            rc = cli._effect(SimpleNamespace(action="effect", name="rain", files=["length=0.5"]), self.cfg)
        self.assertEqual(rc, 0)
        self.assertIn("2.00 s", p.call_args.args[0])
        with mock.patch("builtins.print") as p:
            self.assertEqual(cli._effect(SimpleNamespace(action="effect", name="rain", files=["loud=1"]),
                                         self.cfg), 2)


class TestTheAskBox(unittest.TestCase):
    def test_asked_for_by_name_or_listed(self):
        r = asks.answer("audio", "make a doorbell sound effect")
        self.assertEqual(r.argv, ["audio", "effect", "doorbell"])
        self.assertEqual(asks.answer("audio", "what sound effects can you make").argv,
                         ["audio", "effects"])


if __name__ == "__main__":
    unittest.main()
