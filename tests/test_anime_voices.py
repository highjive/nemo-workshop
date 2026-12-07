"""A voice of its own for each anime character (owner 2026-12-07: "do both 1 and 2",
VoiceStudio's idea done with the Kokoro Nemo already has), and D316: who says a
line and who is he or she, which real voices made plain."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

import yaml

from nemo import anime as A, neural_voice as N, voice
from test_filmstudio import AHome

MILL = """# The Mill at Harrow Bend

The mill had stood silent all winter. On the first warm morning Elsie pushed open the door, and her brother Tom followed with a lantern.

"Someone has been here," said Elsie. "The flour is swept into a pile, and the stones are clean."

"Nobody comes out this far," Tom answered. "Not since the river changed its course."

A woman stepped out from behind the great wheel. Her name was Agnes, and she had a key on a string around her neck.

"I come every week," said Agnes. "Your grandfather asked me to, before he went away."

Elsie looked at the dry channel under the floor. "Then we had better bring the water back," she said.

Tom laughed and set down his lantern. "Where do we start?" he asked.
"""


def casting(on=True):
    return mock.patch.object(N, "can_cast", return_value=on)


class TestTheVoices(unittest.TestCase):
    def test_the_cast_voices_are_kokoros_english_ones_never_the_narrators(self):
        for kind, names in N.CAST_VOICES.items():
            for name in names:
                self.assertIn(name, N.KOKORO_SPEAKERS)
                self.assertEqual(name[1], "f" if kind == "she" else "m", name)
                self.assertNotEqual(N.KOKORO_SPEAKERS[name], N.ROLES["narrator"][1])
        self.assertEqual(N.KOKORO_SPEAKERS["bm_george"], N.ROLES["narrator"][1])

    def test_he_gets_a_mans_she_a_womans_and_no_two_alike(self):
        cast = {k: A.Character(k, k.title()) for k in ("ann", "bob", "cat", "dan")}
        with casting():
            A.cast_voices(cast, {"Ann": "she", "Bob": "he", "Cat": "she", "Dan": "he"})
        self.assertEqual([c.speaker for c in cast.values()],
                         ["bf_emma", "bm_fable", "bf_isabella", "bm_lewis"])
        self.assertTrue(all(c.pitch == 0 and not c.guessed for c in cast.values()))

    def test_without_kokoro_nemos_own_voice_is_pitched_as_before(self):
        cast = {"ann": A.Character("ann", "Ann"), "bob": A.Character("bob", "Bob")}
        with casting(False):
            A.cast_voices(cast, {"Ann": "she", "Bob": "he"})
        self.assertEqual([c.speaker for c in cast.values()], ["", ""])
        self.assertGreater(cast["ann"].pitch, 0)
        self.assertLess(cast["bob"].pitch, 0)

    def test_someone_neither_he_nor_she_is_a_guess_and_check_says_so(self):
        cast = {"pat": A.Character("pat", "Pat")}
        with casting():
            A.cast_voices(cast, {})
            self.assertTrue(cast["pat"].guessed)
            plan = A.example("X")
            plan.cast = cast
            for s in plan.shots:
                s.who = []
                s.lines = [l for l in s.lines if l.who == A.NARRATOR]
            notes = " ".join(A.check(plan).notes)
        self.assertIn("does not say whether Pat is he or she", notes)
        self.assertIn("a woman's voice, a guess", notes)

    def test_the_plan_keeps_the_speaker_and_the_guess(self):
        with casting():
            plan = A.example("The Clockmaker")
        self.assertEqual(plan.cast["ada"].speaker, "bf_emma")
        self.assertEqual(plan.cast["bram"].speaker, "bm_fable")
        plan.cast["ada"].guessed = True
        again = A.parse(yaml.safe_load(A.dump(plan)))
        self.assertEqual(again.cast["ada"].speaker, "bf_emma")
        self.assertTrue(again.cast["ada"].guessed)
        self.assertFalse(again.cast["bram"].guessed)

    def test_check_stops_a_voice_it_cannot_make(self):
        plan = A.example("X")
        plan.cast["ada"].speaker = "bf_nobody"
        with casting():
            self.assertTrue(any("not one of Kokoro's voices" in p for p in A.check(plan).problems))
        plan.cast["ada"].speaker = "bf_emma"
        with casting(False):
            self.assertTrue(any("Kokoro is not installed" in p for p in A.check(plan).problems))
        plan.cast["bram"].speaker = "bf_emma"
        plan.cast["bram"].pitch, plan.cast["bram"].speed = plan.cast["ada"].pitch, plan.cast["ada"].speed
        with casting():
            self.assertTrue(any("Ada and Bram have the same voice" in n for n in A.check(plan).notes))

    def test_a_line_is_said_in_its_characters_voice_and_the_narrators_in_georges(self):
        plan = A.example("X")
        plan.cast["ada"].speaker = "bf_emma"
        seen = []

        def speak(text, **kw):
            seen.append(kw.get("speaker", ""))
            Path(kw["wav"]).write_bytes(b"")
            return True, ""
        with tempfile.TemporaryDirectory() as t, mock.patch.object(voice, "speak", side_effect=speak), \
                mock.patch("nemo.filmstudio._run"), mock.patch.object(A, "_wav_seconds", return_value=1.0), \
                mock.patch("wave.open"):
            for who in ("ada", A.NARRATOR):
                A.speak_line(None, plan, A.Line(who, "Hello."), Path(t) / f"{who}.wav")
        self.assertEqual(seen, ["bf_emma", ""])


class TestNeverAnotherVoice(unittest.TestCase):
    def test_a_speaker_is_refused_rather_than_said_by_the_system_voice(self):
        with mock.patch.object(N, "can_cast", return_value=False), \
                mock.patch.object(voice, "engine") as system:
            ok, why = voice.speak("Hello.", wav=Path("x.wav"), speaker="bf_emma")
        self.assertFalse(ok)
        self.assertIn("not installed", why)
        system.assert_not_called()
        ok, why = voice.speak("Hello.", wav=Path("x.wav"), speaker="nobody")
        self.assertFalse(ok)

    def test_the_worker_will_not_pass_kitten_off_as_a_character(self):
        with mock.patch.object(N, "choose", return_value=("kitten", 1, Path("k"))), \
                mock.patch.object(N, "_tts") as tts:
            self.assertEqual(N.run("narrator", "0", "Hello.", "x.wav", speaker="bf_emma"), 5)
        tts.assert_not_called()


class TestD316WhoSaysIt(unittest.TestCase):
    def test_a_quote_after_a_tagged_one_is_the_same_speakers(self):
        cast = {"elsie": A.Character("elsie", "Elsie")}
        lines = A.told('"Someone has been here," said Elsie. "The flour is swept."', cast)
        self.assertEqual([(l.who, l.say) for l in lines],
                         [("elsie", "Someone has been here,"), ("elsie", "The flour is swept.")])

    def test_a_pronoun_tag_is_the_one_named_last_who_may_be_that(self):
        cast = {"tom": A.Character("tom", "Tom"), "agnes": A.Character("agnes", "Agnes")}
        gender = {"Tom": "he"}
        lines = A.told('Tom waited. Agnes held up the key. "With the gate," she said. '
                       'Tom laughed. "Where?" he asked.', cast, gender)
        said = [(l.who, l.say) for l in lines if l.who != A.NARRATOR]
        self.assertEqual(said, [("agnes", "With the gate,"), ("tom", "Where?")])
        self.assertEqual(gender["Agnes"], "she")                 # learnt from the tag

    def test_what_a_story_calls_someone_says_he_or_she(self):
        text = ("A woman stepped out. Her name was Agnes. Elsie came in, and her brother Tom "
                "followed. Mr. Hobbs waved. They met a girl named Ivy, and Bert, the old man.")
        self.assertEqual(A.said_to_be(text, ["Agnes", "Tom", "Mr. Hobbs", "Ivy", "Bert", "Elsie"]),
                         {"Agnes": "she", "Tom": "he", "Mr. Hobbs": "he", "Ivy": "she", "Bert": "he"})


class TestD316FromAStory(AHome):
    def test_the_mill_story_is_cast_and_told_right(self):
        d = Path(self.cfg.path("paths.stories")) / "the-mill"
        d.mkdir(parents=True)
        (d / "story.md").write_text(MILL, encoding="utf-8")
        with casting():
            plan = A.from_story(d)
        self.assertEqual({c.name: (c.speaker, c.guessed) for c in plan.cast.values()},
                         {"Elsie": ("bf_emma", False), "Tom": ("bm_fable", False),
                          "Agnes": ("bf_isabella", False)})
        said = [(l.who, l.say) for s in plan.shots for l in s.lines if l.who != A.NARRATOR]
        self.assertEqual(said, [
            ("elsie", "Someone has been here,"),
            ("elsie", "The flour is swept into a pile, and the stones are clean."),
            ("tom", "Nobody comes out this far,"), ("tom", "Not since the river changed its course."),
            ("agnes", "I come every week,"), ("agnes", "Your grandfather asked me to, before he went away."),
            ("elsie", "Then we had better bring the water back,"), ("tom", "Where do we start?")])


@unittest.skipUnless((Path(r"C:\Nemo\models\voice\kokoro-int8-multi-lang-v1_0") / "model.int8.onnx").is_file()
                     and __import__("importlib").util.find_spec("onnxruntime"),
                     "Kokoro and onnxruntime are not on this machine")
class TestTheModelSaysSo(unittest.TestCase):
    def test_the_speaker_ids_are_the_models_own(self):
        import onnxruntime as ort
        s = ort.InferenceSession(r"C:\Nemo\models\voice\kokoro-int8-multi-lang-v1_0\model.int8.onnx",
                                 providers=["CPUExecutionProvider"])
        ids = dict(x.split("->") for x in s.get_modelmeta().custom_metadata_map["speaker2id"].split(","))
        for name, n in N.KOKORO_SPEAKERS.items():
            self.assertEqual(int(ids[name]), n, name)


if __name__ == "__main__":
    unittest.main()
