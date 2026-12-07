"""Nemo's own voice (owner, 2026-12-05): sherpa-onnx with Kitten (live) and Kokoro's
George (narrator), else the system's voice. The pins are held to NemoDoc, build-iso
and nemodoc; the choice and the fallback run anywhere; the last class makes speech
with the real voices where they are installed (the desktop)."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import neural_voice as N, voice

APP = Path(__file__).resolve().parent.parent


class TestPinned(unittest.TestCase):
    def test_the_requirements_allow_exactly_the_wheels_named(self):
        text = N.REQUIREMENTS.read_text(encoding="utf-8")
        self.assertIn(f"sherpa-onnx=={N.VERSION}", text)
        self.assertIn(f"sherpa-onnx-core=={N.VERSION}", text)
        self.assertEqual(set(re.findall(r"sha256:([0-9a-f]{64})", text)),
                         {sha for _, sha in N.WHEELS.values()})
        self.assertTrue(N.VERSION.startswith("1."), "2.x has no espeak-ng: it skips numbers and names")

    def test_nemodoc_fetches_the_same_voices_and_installs_by_hash(self):
        doc = (APP / "NemoDoc.ps1").read_text(encoding="utf-8-sig")
        for file, size, sha, folder in N.MODELS.values():
            self.assertIn(f'file = "{file}"; sha256 = "{sha}"; bytes = {size}; dir = "{folder}"', doc)
            self.assertIn(N.URL.format(file=file), doc)
        self.assertIn("[switch]$SkipVoice", doc)
        self.assertIn("--require-hashes -r $VoiceReq", doc)
        self.assertIn('Join-Path $AppDir "nemo\\data\\voice-requirements.txt"', doc)

    def test_the_image_carries_them_and_nemodoc_reports_them(self):
        iso = (APP / "install" / "live-build" / "build-iso.sh").read_text(encoding="utf-8")
        self.assertIn("--require-hashes", iso)
        self.assertIn("/opt/nemo/app/nemo/data/voice-requirements.txt", iso)
        for file, _, sha, folder in N.MODELS.values():
            self.assertIn(f'"{folder} {sha}"', iso)
        self.assertIn(Path("/opt/nemo/voice"), N.HOMES)
        self.assertIn("kitten-nano-en-v0_8-int8/model.int8.onnx",
                      (APP / "install" / "linux" / "nemodoc").read_text(encoding="utf-8"))


class TestChoosing(unittest.TestCase):
    def test_the_sandbox_keeps_the_system_voice(self):
        self.assertEqual(os.environ.get("NEMO_NEURAL_VOICE"), "off")
        self.assertIsNone(N.choose("live"))
        self.assertIsNone(N.choose("narrator"))

    def test_the_narrator_falls_back_to_the_live_voice_never_the_reverse(self):
        here = Path("voices")
        with mock.patch.object(N, "engine_ready", return_value=True), \
             mock.patch.object(N, "folder", side_effect=lambda m: here / m if m == "kitten" else None):
            self.assertEqual(N.choose("narrator"), ("kitten", 1, here / "kitten"))
            self.assertEqual(N.choose("live"), ("kitten", 1, here / "kitten"))
        with mock.patch.object(N, "engine_ready", return_value=True), \
             mock.patch.object(N, "folder", side_effect=lambda m: here / m if m == "kokoro" else None):
            self.assertIsNone(N.choose("live"))              # Kokoro is too slow to speak live
            self.assertEqual(N.choose("narrator"), ("kokoro", 26, here / "kokoro"))

    def test_the_speed_steps_and_the_sentences(self):
        self.assertEqual([N.speed(s) for s in voice.RATE_STEPS], [0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3])
        self.assertEqual(N.speed("x"), 1.0)
        self.assertEqual(N.sentences("Ready. Is it? Yes: done"), ["Ready.", "Is it?", "Yes:", "done"])

    def test_a_wrong_call_says_how_and_does_nothing(self):
        self.assertEqual(N.main([]), 2)
        self.assertEqual(N.main(["shout", "0"]), 2)


class TestSpeakUsesIt(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.dict(os.environ, {"NEMO_VOICE": "on"}); self.p.start()
        self.addCleanup(self.p.stop)
        self.addCleanup(voice.stop)

    def popen(self, rc=0):
        proc = mock.Mock(); proc.stdin = mock.Mock(); proc.wait.return_value = rc
        proc.poll.return_value = rc
        return mock.patch("subprocess.Popen", return_value=proc), proc

    def test_live_and_narration_go_to_their_voice_with_the_words_on_stdin(self):
        pick = ("kitten", 1, Path("v"))
        patch, proc = self.popen()
        with mock.patch.object(N, "choose", return_value=pick), patch as po:
            ok, why = voice.speak("Hello there. The design is ready.")
            self.assertTrue(ok, why)
            argv, kw = po.call_args[0][0], po.call_args[1]
            self.assertEqual(argv[1:4], ["-m", "nemo.neural_voice", "live"])
            self.assertNotIn("Hello", " ".join(argv))           # never on the command line
            proc.stdin.write.assert_called_once_with(b"Hello there. The design is ready.")
            self.assertEqual(kw["env"]["NEMO_WAV"], "")
            voice.speak("A chapter.", whole=True, wav=Path("x.wav"))
            self.assertEqual(po.call_args[0][0][3], "narrator")
            self.assertEqual(po.call_args[1]["env"]["NEMO_WAV"], "x.wav")

    def test_when_it_cannot_the_system_voice_says_it(self):
        out = Path(tempfile.mkdtemp()) / "x.wav"
        patch, proc = self.popen(rc=3)
        with mock.patch.object(N, "choose", return_value=("kitten", 1, Path("v"))), patch as po, \
             mock.patch.object(voice, "engine", return_value=("espeak", "espeak-ng")):
            ok, _ = voice.speak("Hello.", wav=out, wait=True)
        self.assertTrue(ok)
        self.assertEqual(po.call_count, 2)                       # Nemo's own, then espeak-ng
        self.assertEqual(po.call_args_list[1][0][0][0], "espeak-ng")

    def test_without_it_nothing_changes(self):
        patch, proc = self.popen()
        with mock.patch.object(N, "choose", return_value=None), patch as po, \
             mock.patch.object(voice, "engine", return_value=("espeak", "espeak-ng")):
            voice.speak("Hello.")
        self.assertEqual(po.call_args[0][0][0], "espeak-ng")


def _installed() -> bool:
    with mock.patch.dict(os.environ, {"NEMO_NEURAL_VOICE": "on"}):
        return N.choose("live") is not None


@unittest.skipUnless(_installed(), "Nemo's own voice is not installed here")
class TestTheRealVoices(unittest.TestCase):
    def setUp(self):
        self.p = mock.patch.dict(os.environ, {"NEMO_NEURAL_VOICE": "on"}); self.p.start()
        self.addCleanup(self.p.stop)

    def made(self, role):
        out = Path(tempfile.mkdtemp()) / f"{role}.wav"
        self.assertEqual(N.run(role, "0", "The ESP32 draws 240 milliamps.", str(out)), 0)
        with wave.open(str(out)) as w:
            return w.getnframes() / w.getframerate(), w.getframerate()

    def test_kitten_speaks(self):
        secs, rate = self.made("live")
        self.assertEqual(rate, 24000)
        self.assertGreater(secs, 1.5)

    def test_george_narrates_where_kokoro_is(self):
        if N.folder("kokoro") is None:
            self.skipTest("Kokoro is not installed here")
        secs, rate = self.made("narrator")
        self.assertEqual(rate, 24000)
        self.assertGreater(secs, 1.5)

    def test_through_speak_in_its_own_process(self):
        out = Path(tempfile.mkdtemp()) / "speak.wav"
        ok, why = voice.speak("Nemo is ready.", wav=out, wait=True)
        self.assertTrue(ok, why)
        self.assertGreater(out.stat().st_size, 20000)


if __name__ == "__main__":
    unittest.main()
