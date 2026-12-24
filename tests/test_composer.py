"""The Music Room's Composer (owner 2026-12-06: "build the composer and test on laptop"):
ACE-Step 1.5 through acestep.cpp, built by Nemo from a pinned commit."""
from __future__ import annotations

import json
import math
import os
import re
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import asks, composer as C, staff, toolkit

APP = Path(__file__).resolve().parent.parent


def tone_wav(path: Path, seconds: float, amp: float = 0.3, rate: int = 48000) -> Path:
    n = int(seconds * rate)
    frames = b"".join(struct.pack("<hh", *(2 * [int(amp * 32767 * math.sin(2 * math.pi * 440 * i
                                                                             / rate))]))
                      for i in range(n))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)
    return path


class AHome(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = Path(self.t.name)
        self._env = mock.patch.dict(os.environ, _sandbox.home_env(self.t.name))
        self._env.start()
        from nemo.config import Config
        self.cfg = Config.load(Path("/nonexistent"))
        self.shelf = self.d / "music"
        self._shelf = mock.patch("nemo.music.shelf", return_value=self.shelf)
        self._shelf.start()

    def tearDown(self):
        self._shelf.stop()
        self._env.stop()
        self.t.cleanup()


class TestTheRequest(unittest.TestCase):
    def test_words_given_none_asked_for_or_left_to_it(self):
        sung = C.request("folk song", "[Verse]\nline one", 30)
        self.assertEqual(sung["lyrics"], "[Verse]\nline one")
        self.assertEqual(sung["vocal_language"], "en")
        self.assertEqual(C.request("folk song", None, 30, instrumental=True)["lyrics"],
                         C.INSTRUMENTAL)
        self.assertNotIn("vocal_language", C.request("x", None, 30, instrumental=True))
        self.assertEqual(C.request("folk song", None, 30)["lyrics"], "")    # it writes them
        # Model names left empty: the engine refused a name without .gguf.
        r = C.request("folk song", None, 30)
        self.assertEqual((r["lm_model"], r["synth_model"]), ("", ""))
        self.assertEqual(r["inference_steps"], C.STEPS)

    def test_refused_before_anything_runs(self):
        for args, kw in (((" ", None, 30), {}), (("x", None, 5), {}), (("x", None, 241), {}),
                         (("x", "words", 30), {"instrumental": True})):
            with self.assertRaises(C.ComposerError):
                C.request(*args, **kw)

    def test_the_planners_seed_only_when_one_is_kept(self):
        self.assertNotIn("lm_seed", C.request("x", None, 30))
        self.assertEqual(C.request("x", None, 30, seed=4, lm_seed=99)["lm_seed"], 99)


class TestThreads(unittest.TestCase):
    def test_a_small_cpu_gets_all_a_large_one_half(self):
        env = {k: v for k, v in os.environ.items() if k != "ACE_THREADS"}
        with mock.patch.dict(os.environ, env, clear=True):
            with mock.patch("os.cpu_count", return_value=2):
                self.assertEqual(C.threads(), 2)        # the B960: the engine alone took 1
            with mock.patch("os.cpu_count", return_value=12):
                self.assertEqual(C.threads(), 6)
        with mock.patch.dict(os.environ, {"ACE_THREADS": "3"}):
            self.assertEqual(C.threads(), 3)


class TestTheSoundIsChecked(AHome):
    def test_length_and_silence(self):
        good = tone_wav(self.d / "good.wav", 10.4)
        self.assertEqual(C.check(good, 10), [])
        short = tone_wav(self.d / "short.wav", 7)
        self.assertTrue(any("7.0 s long" in f for f in C.check(short, 10)))
        quiet = tone_wav(self.d / "quiet.wav", 10, amp=0.0)
        self.assertTrue(any("silent" in f for f in C.check(quiet, 10)))
        (self.d / "bad.wav").write_bytes(b"not a wav")
        self.assertTrue(C.check(self.d / "bad.wav", 10))


class TestWhereItLooks(AHome):
    def test_all_four_models_at_their_sizes_or_none(self):
        small = {n: (u, h, 4) for n, (u, h, _s) in C.SOURCES.items()}
        folder = self.d / "models"
        folder.mkdir()
        cfg = SimpleNamespace(get=lambda k, d=None: str(folder) if k == "paths.music_models" else d)
        with mock.patch.dict(C.SOURCES, small):
            for n in list(small)[:-1]:
                (folder / n).write_bytes(b"abcd")
            self.assertIsNone(C.models(cfg))
            (folder / list(small)[-1]).write_bytes(b"abc")          # wrong size
            self.assertIsNone(C.models(cfg))
            (folder / list(small)[-1]).write_bytes(b"abcd")
            self.assertEqual(C.models(cfg), folder)

    def test_missing_says_what_and_where(self):
        cfg = SimpleNamespace(get=lambda k, d=None: d)
        none = [self.d / "none"]
        with mock.patch.object(C, "engine_homes", return_value=none), \
                mock.patch.object(C, "model_homes", return_value=none):
            said = C.missing(cfg)
            with self.assertRaises(C.ComposerError):
                C.compose(cfg, "a folk tune", None, 30)
        self.assertIn("engine", said)
        self.assertIn("model files", said)
        self.assertIn(str(self.d / "none"), said)

    def test_a_configured_place_comes_first(self):
        cfg = SimpleNamespace(get=lambda k, d=None: {"paths.composer": "X:/e",
                                                      "paths.music_models": "X:/m"}.get(k, d))
        self.assertEqual(C.engine_homes(cfg)[0], Path("X:/e"))
        self.assertEqual(C.model_homes(cfg)[0], Path("X:/m"))

    def test_the_stick_is_read_in_place_on_nemoiso(self):
        with mock.patch.object(sys, "platform", "linux"):
            self.assertIn(Path("/run/live/medium/Nemo/models/music"), C.model_homes(None))
            self.assertIn(Path("/opt/nemo/acestep/bin"), C.engine_homes(None))


def fake_engine(seconds_made: float, plan: dict | None = None, fail: str = ""):
    """A stand-in for _run: writes what ace-lm and ace-synth write."""
    calls = []

    def run(argv, cwd, log, timeout):
        calls.append((Path(argv[0]).stem, os.environ.get("ACE_THREADS")))
        log.write_text("ran\n", encoding="utf-8")
        if Path(argv[0]).stem == "ace-lm":
            if fail == "plan":
                return 1
            asked = json.loads((cwd / "request.json").read_text(encoding="utf-8"))
            out = dict(asked, bpm=96, keyscale="D major", timesignature="4",
                       seed=7 if asked["seed"] < 0 else asked["seed"],
                       lm_seed=123 if asked.get("lm_seed", -1) < 0 else asked["lm_seed"],
                       lyrics=asked["lyrics"] or "[Verse]\nits own words")
            out.update(plan or {})
            (cwd / "request0.json").write_text(json.dumps(out), encoding="utf-8")
            return 0
        if fail == "sound":
            return 1
        tone_wav(cwd / "request00.wav", seconds_made)
        return 0
    return run, calls


class TestComposing(AHome):
    def setUp(self):
        super().setUp()
        self._ok = mock.patch.object(C, "missing", return_value="")
        self._ok.start()
        self._eng = mock.patch.object(C, "engine", return_value=self.d / "bin")
        self._eng.start()
        self._mod = mock.patch.object(C, "models", return_value=self.d / "models")
        self._mod.start()

    def tearDown(self):
        self._mod.stop()
        self._eng.stop()
        self._ok.stop()
        super().tearDown()

    def test_a_song_is_kept_with_what_made_it_and_never_overwritten(self):
        run, calls = fake_engine(10.4)
        with mock.patch.object(C, "_run", side_effect=run):
            a = C.compose(self.cfg, "calm folk tune with fiddle", None, 10, say=lambda *_: None)
            b = C.compose(self.cfg, "calm folk tune with fiddle", None, 10, say=lambda *_: None)
        self.assertEqual(a.path, self.shelf / "composed" / "calm folk tune with fiddle.wav")
        self.assertEqual(b.path.name, "calm folk tune with fiddle (2).wav")
        self.assertEqual([c[0] for c in calls], ["ace-lm", "ace-synth"] * 2)
        about = json.loads(a.path.with_suffix(".json").read_text(encoding="utf-8"))
        self.assertEqual(about["asked"]["lyrics"], "")
        self.assertEqual(about["planned"]["lyrics"], "[Verse]\nits own words")
        self.assertEqual((about["seed"], about["lm_seed"], about["planned"]["bpm"]), (7, 123, 96))
        self.assertEqual(about["engine"], C.ENGINE_COMMIT)
        self.assertEqual(list((self.shelf / "composed").glob(".work-*")), [])

    def test_a_failure_says_where_and_keeps_nothing_on_the_shelf(self):
        for fail, said in (("plan", "planner"), ("sound", "sound stage")):
            run, _ = fake_engine(10.4, fail=fail)
            with mock.patch.object(C, "_run", side_effect=run):
                with self.assertRaises(C.ComposerError) as e:
                    C.compose(self.cfg, "a tune", None, 10, say=lambda *_: None)
            self.assertIn(said, str(e.exception))
        self.assertEqual(list((self.shelf / "composed").glob("*.wav")), [])

    def test_a_wrong_length_is_not_put_on_the_shelf(self):
        run, _ = fake_engine(4.0)
        with mock.patch.object(C, "_run", side_effect=run):
            with self.assertRaises(C.ComposerError) as e:
                C.compose(self.cfg, "a tune", None, 10, say=lambda *_: None)
        self.assertIn("4.0 s long", str(e.exception))
        self.assertEqual(list((self.shelf / "composed").glob("*.wav")), [])

    def test_a_song_made_too_long_is_cut_and_faded(self):
        # D323: the planner chose 38 s when 30 were asked, and the song was thrown away.
        run, _ = fake_engine(17.0)
        with mock.patch.object(C, "_run", side_effect=run):
            song = C.compose(self.cfg, "a tune", None, 10, say=lambda *_: None)
        self.assertEqual(C.check(song.path, 10), [])
        self.assertEqual(song.about["seconds"], 10)

    def test_made_again_with_its_own_seeds_and_words(self):
        run, _ = fake_engine(10.4)
        with mock.patch.object(C, "_run", side_effect=run):
            first = C.compose(self.cfg, "sea shanty", "[Verse]\nheave away", 10,
                              say=lambda *_: None)
            with mock.patch.object(C, "compose", wraps=C.compose) as spy:
                C.again(self.cfg, first.path.with_suffix(".json"), say=lambda *_: None)
        kw = spy.call_args.kwargs
        self.assertEqual((kw["seed"], kw["lm_seed"]), (7, 123))
        self.assertEqual(spy.call_args.args[2], "[Verse]\nheave away")
        self.assertFalse(kw["instrumental"])

    def test_the_time_is_kept_by_the_timekeeper(self):
        run, _ = fake_engine(10.4)
        with mock.patch.object(C, "_run", side_effect=run), \
                mock.patch("nemo.timekeeper.record") as rec:
            C.compose(self.cfg, "a tune", None, 10, say=lambda *_: None)
        self.assertEqual(rec.call_args.args[:2], ("music", "compose a song"))
        self.assertTrue(rec.call_args.args[3])


class TestTheThreadCountReachesTheEngine(AHome):
    def test_run_sets_ace_threads(self):
        seen = {}

        def fake(argv, **kw):
            seen.update(kw["env"])
            return SimpleNamespace(returncode=0)
        with mock.patch("subprocess.run", side_effect=fake), \
                mock.patch.object(C, "threads", return_value=2):
            C._run(["x"], self.d, self.d / "log.txt", 10)
        self.assertEqual(seen["ACE_THREADS"], "2")


class TestTheAskBox(unittest.TestCase):
    def test_compose_asks(self):
        for text, argv in (
                ("compose a calm folk tune", ["music", "compose", "calm folk tune"]),
                ("write me a song about a lighthouse keeper",
                 ["music", "compose", "a lighthouse keeper"]),
                ("compose a jazzy piano piece with no words",
                 ["music", "compose", "jazzy piano piece", "--instrumental"]),
                ("make an instrumental song like a sea shanty",
                 ["music", "compose", "a sea shanty", "--instrumental"])):
            r = asks.answer("music", text, {})
            self.assertEqual((r.kind, r.argv), (asks.RUN, argv), text)

    def test_nothing_to_go_on_is_asked_and_play_still_plays(self):
        self.assertEqual(asks.answer("music", "compose", {}).kind, asks.SAY)
        self.assertEqual(asks.answer("music", "play the song", {}).argv, ["music", "play", "song"])


class TestTheRoster(unittest.TestCase):
    def test_the_composer_works_and_its_needs_are_listed(self):
        e = staff.STAFF["music.composer"]
        self.assertTrue(e.working)
        self.assertIn("music.composer", toolkit.NEEDS)


class TestThePinsAgree(unittest.TestCase):
    """composer.py, both build scripts, NemoDoc and fetch-models.sh name the same commit,
    submodule, files and hashes."""

    def test_build_scripts(self):
        for rel in ("install/acestep/build-ace.cmd", "install/linux/build-ace.sh"):
            text = (APP / rel).read_text(encoding="utf-8")
            self.assertIn(C.ENGINE_COMMIT, text, rel)
            self.assertIn(C.GGML_COMMIT, text, rel)
            self.assertIn("threads.patch", text, rel)

    def test_the_patch_is_the_thread_count_only(self):
        patch = (APP / "install/acestep/threads.patch").read_text(encoding="utf-8")
        self.assertIn("ACE_THREADS", patch)
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", patch, re.M), ["src/backend.h"])
        self.assertEqual([l for l in patch.splitlines() if l.startswith("-")
                          and not l.startswith("---")], [])            # adds, never removes

    def test_installers_fetch_the_same_files(self):
        for rel in ("NemoDoc.ps1", "install/linux/fetch-models.sh"):
            p = APP / rel if (APP / rel).is_file() else APP / "install/windows" / rel
            text = p.read_text(encoding="utf-8")
            for name, (url, sha, size) in C.SOURCES.items():
                self.assertIn(sha, text, (rel, name))
                self.assertIn(str(size), text, (rel, name))
                self.assertIn(url.rsplit("/", 1)[0], text, (rel, name))


@unittest.skipUnless(C.engine() and C.models() and (os.cpu_count() or 1) >= 8,
                     "the engine and its models are not installed here (or the CPU is small)")
class TestARealSong(AHome):
    def test_ten_seconds_made_and_checked(self):
        song = C.compose(self.cfg, "short cheerful ukulele tune", None, 10, instrumental=True,
                         seed=1, lm_seed=1, say=lambda *_: None)
        self.assertEqual(C.check(song.path, 10), [])
        self.assertEqual(song.about["planned"]["lyrics"], C.INSTRUMENTAL)


if __name__ == "__main__":
    unittest.main()
