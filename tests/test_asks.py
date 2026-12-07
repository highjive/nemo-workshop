"""Ask a department (owner, 2026-11-09: "Nemo needs input method in each department
as to what is needed to be done in each department, not being directed back to home
screen"). nemo/asks.py reads the words by code; gui/askbar.py is each department's box."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import asks
from nemo.staff import DEPARTMENTS

P = {"project": "lamp"}


def ask(key, text, ctx=None):
    return asks.answer(key, text, ctx if ctx is not None else {"project": None})


class TestEachDepartmentReadsItsOwnWork(unittest.TestCase):
    def test_every_department_takes_words(self):
        self.assertEqual(set(asks.HANDLERS), set(DEPARTMENTS))
        self.assertEqual(set(asks.CAN_DO), set(DEPARTMENTS))

    def test_the_samples(self):
        cases = [
            ("science", "100 F to C", ["science", "convert", "100 F", "C"]),
            ("science", "what is 3.5 inch in mm?", ["science", "convert", "3.5 inch", "mm"]),
            ("science", "R=? V=5 V I=20 mA", ["science", "formula", "R=?", "V=5 V", "I=20 mA"]),
            ("science", "mean of 3 5 7 9", ["science", "stats", "3", "5", "7", "9"]),
            ("science", "x**2 - 9 = 0", ["science", "solve", "x**2 - 9 = 0"]),
            ("comms", "letter to Ann Smith: thank you for the parts.",
             ["comms", "letter", "Ann Smith", "--body", "thank you for the parts."]),
            ("art_studio", "make a tag saying SHED", ["model", "make", "tag", "Shed Tag", "text=SHED"]),
            ("art_studio", "a box 80 mm wide", ["model", "make", "box", "My Box", "width=80"]),
            ("printshop", "slice the shed key tag", ["print", "slice", "shed key tag"]),
            ("film", "make a film of the canal story", ["film", "make", "canal story"]),
            ("audio", "narrate the fox story", ["audio", "narrate", "fox story"]),
            ("theatre", "play Sailing Away", ["theatre", "play", "Sailing Away"]),
            ("gaming", "play 2048", ["games", "play", "2048"]),
            ("home", "look around", ["home", "survey"]),
            ("storeroom", "add 10 resistors in drawer 2",
             ["store", "add", "resistors", "--qty", "10", "--where", "drawer 2"]),
            ("storeroom", "take 2 resistors", ["store", "take", "resistors", "--qty", "2"]),
            ("doctors", "why is it slow", ["clinic"]),
            ("workshop", "laminate floor 4.2 x 3.6 m", ["wood", "laminate floor 4.2 x 3.6 m"]),
            ("library", "look up canal locks", ["lookup", "canal locks"]),
        ]
        for key, text, argv in cases:
            r = ask(key, text)
            self.assertEqual((r.kind, r.argv), (asks.RUN, argv), (key, text))

    def test_the_open_project_is_worked_on(self):
        self.assertEqual(ask("bench", "flash it", P).argv, ["--project", "lamp", "bench", "flash"])
        self.assertEqual(ask("computer_lab", "build the firmware", P).argv,
                         ["--project", "lamp", "test"])
        self.assertEqual(ask("bench", "flash it").kind, asks.SAY)            # none open: said
        self.assertIn("Open a project first", ask("computer_lab", "test it").say)

    def test_designs_and_stories_start_from_the_words(self):
        r = ask("workshop", "a desk lamp that dims")
        self.assertEqual((r.kind, r.text), (asks.DESIGN, "a desk lamp that dims"))
        r = ask("library", "a story about a fox")
        self.assertEqual((r.kind, r.text), (asks.STORY, "a story about a fox"))

    def test_casting_is_never_done_from_words(self):
        # docs/design-rules.md: never cast to the owner's Chromecast unasked. The control is lit.
        for key in ("theatre", "music"):
            r = ask(key, "cast it to the TV")
            self.assertEqual((r.kind, r.button, r.argv), (asks.WINDOW, "Cast", []))

    def test_what_it_cannot_do_is_said_here(self):
        r = ask("gaming", "make me a cup of tea")
        self.assertEqual(r.kind, asks.SAY)
        self.assertIn("Gaming did not understand that", r.say)
        self.assertIn("'play <game>'", r.say)
        self.assertNotIn("Workshop", r.say)        # no words matched: no false hint
        r = ask("music", "slice the tag for the printer")
        self.assertIn("The Music Room did not understand", r.say)
        self.assertIn("work for the Print Shop", r.say)
        self.assertIn("Type what you would like", ask("science", "  ").say)

    def test_a_sculpture_is_answered_plainly(self):
        # 2026-11-18: "make a 3d sculpture of mona lisa" got "did not understand".
        r = ask("art_studio", "make a 3d sculpture of mona lisa")
        self.assertEqual(r.kind, asks.SAY)
        self.assertNotIn("did not understand", r.say)
        self.assertIn("cannot sculpt a person, a face or a painting", r.say)
        self.assertIn("plaque, box, pot, tag, stand", r.say)
        self.assertEqual(ask("art_studio", "a tag saying SHED").kind, asks.RUN)   # kinds first


@unittest.skipUnless(_sandbox.has_display(), "needs a display")
class TestTheBoxInADepartment(unittest.TestCase):
    def setUp(self):
        try:
            from nemo.gui import app as A
        except ImportError:
            self.skipTest("tkinter not installed")
        self.A = A
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, _sandbox.home_env(self.tmp.name)); env.start()
        self.addCleanup(env.stop)
        self.app = A.NemoApp(); self.app.update(); self.addCleanup(self.app.destroy)

    def wait(self):
        bar, t0 = self.app.ask_bar, time.time()
        while bar.job is not None and time.time() - t0 < 120:
            self.app.update(); time.sleep(0.05)

    def test_each_department_has_its_box_and_answers_there(self):
        from nemo.gui.prompt import PromptWindow
        room = self.app.open_department("science"); self.app.update()
        room.end_introductions(); self.app.update()
        bar = self.app.ask_bar
        self.assertTrue(bar.winfo_ismapped())
        self.assertEqual(bar.label.cget("text"), "Ask Science:")
        bar.send("100 F to C"); self.wait()
        self.assertIn("37.7778", bar.reply.get("1.0", "end"))
        self.assertTrue(room.winfo_exists())                     # still in the department
        self.assertFalse(any(isinstance(w, PromptWindow) for w in self.app.winfo_children()))
        self.app.back_to_workshop(); self.app.update()
        self.assertFalse(bar.winfo_ismapped())                   # gone with the department

    def test_a_departments_own_window_has_it_too(self):
        for key, name in self.A.WINDOW_OF.items():
            self.assertTrue(hasattr(self.A, name), name)                    # a real window
            self.assertEqual(self.A.department_of(type(name, (), {})()), key)
        self.assertIsNone(self.A.department_of(type("NewPartDialog", (), {})()))
        win = self.app.real_window("science"); self.app.update()
        self.assertEqual(self.A.department_of(win), "science")
        self.assertTrue(self.app.ask_bar.winfo_ismapped())

    def test_an_employees_ask_offer_is_the_box_not_home(self):
        from nemo import skills
        from nemo.gui.prompt import PromptWindow
        room = self.app.open_department("library"); self.app.update()
        room.end_introductions(); self.app.update()
        room.show_profile("writer"); self.app.update()
        room.use_skill(skills.Skill("Write me a story", skills.ASK)); self.app.update()
        self.assertFalse(any(isinstance(w, PromptWindow) for w in self.app.winfo_children()))
        self.assertIn("Write me a story: type it here", self.app.ask_bar.reply.get("1.0", "end"))

    def test_casting_lights_the_button_and_presses_nothing(self):
        room = self.app.open_department("theatre"); self.app.update()
        room.end_introductions(); self.app.update()
        with mock.patch("nemo.cast.Session") as session:
            self.app.ask_bar.send("cast the film to the TV")
            for _ in range(10):
                self.app.update(); time.sleep(0.05)
        session.assert_not_called()
        self.assertEqual(self.A.department_of(self.app._embedded), "theatre")


# Stand-ins for `nemo <argv>`: each a short Python program, so no model is needed.
_SLOW = "import time\nfor i in range(40):\n    print('library line', i, flush=True); time.sleep(0.05)\n"
_STORY = (
    "import json, os, sys\n"
    "mark = sys.argv[1]\n"
    "if not os.path.exists(mark):\n"
    "    print('@@NEMO ' + json.dumps({'stage': 'story', 'state': 'needs_model', 'mode': 'talk'}))\n"
    "    print('Writing a story needs the language model. Load one with: nemo mode talk')\n"
    "    sys.exit(3)\n"
    "print('The story is written.')\n")
_MODE = "import sys\nopen(sys.argv[1], 'w').close()\nprint('mode up')\n"


@unittest.skipUnless(_sandbox.has_display(), "needs a display")
class TestEachDepartmentItsOwnDesk(unittest.TestCase):
    """D278: one job and one reply area were shared by every department; D279: a
    story asked for in the box never loaded the model it needs."""

    def setUp(self):
        try:
            from nemo.gui import app as A
        except ImportError:
            self.skipTest("tkinter not installed")
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, _sandbox.home_env(self.tmp.name)); env.start()
        self.addCleanup(env.stop)
        self.app = A.NemoApp(); self.app.update(); self.addCleanup(self.app.destroy)
        room = self.app.open_department("library"); self.app.update()     # makes the box
        room.end_introductions(); self.app.update()
        self.bar = self.app.ask_bar
        self.mark = os.path.join(self.tmp.name, "model-up")
        self.ran = []

    def argv(self, *args):
        import sys
        self.ran.append([a for a in args])
        if args[0] == "mode":
            return [sys.executable, "-c", _MODE, self.mark]
        if args[0] == "story":
            return [sys.executable, "-c", _STORY, self.mark]
        if args[0] == "slow":
            return [sys.executable, "-c", _SLOW]
        from nemo.gui import controller as C
        return C.__dict__["_real_nemo_argv"](*args)

    def pump(self, until, limit=60):
        t0 = time.time()
        while not until() and time.time() - t0 < limit:
            self.app.update(); time.sleep(0.05)

    def text(self):
        return self.bar.reply.get("1.0", "end")

    def test_a_job_stays_in_its_department(self):
        from nemo.gui import controller as C
        C._real_nemo_argv = C.nemo_argv
        self.addCleanup(lambda: delattr(C, "_real_nemo_argv"))
        with mock.patch.object(C, "nemo_argv", side_effect=self.argv):
            self.bar.show_for("library")
            self.bar.run(["slow"])
            self.pump(lambda: "library line 2" in self.text())
            self.bar.show_for("science")
            self.assertNotIn("library line", self.text())            # not carried over
            reply = self.bar.send("100 F to C")
            self.assertIsNotNone(reply)                              # not "still working"
            self.assertNotIn("Still working", self.text())
            self.pump(lambda: not self.bar.busy())
            self.assertIn("37.7778", self.text())
            self.assertNotIn("library line", self.text())            # the library's went home
            self.bar.show_for("library")
            self.assertIn("library line 39", self.text())            # and is there
            self.assertNotIn("37.7778", self.text())

    def test_a_story_loads_the_model_then_carries_on(self):
        from nemo.gui import controller as C
        C._real_nemo_argv = C.nemo_argv
        self.addCleanup(lambda: delattr(C, "_real_nemo_argv"))
        with mock.patch.object(C, "nemo_argv", side_effect=self.argv):
            self.bar.show_for("library")
            self.bar.run(["story", "write", "a-man-and-his-dog"])
            self.pump(lambda: "The story is written." in self.text())
        self.assertIn("Loading the model first", self.text())
        self.assertIn("The story is written.", self.text())
        self.assertEqual([r[0] for r in self.ran], ["story", "mode", "story"])
        self.assertIn("--json", self.ran[0])                         # so the mode is named
        self.assertEqual(self.ran[1], ["mode", "talk"])

    def test_a_model_that_loads_but_does_not_answer_is_not_loaded_again_and_again(self):
        import sys
        from nemo.gui import controller as C
        never = [sys.executable, "-c", _STORY, os.path.join(self.tmp.name, "never")]
        calls = []
        def argv(*args):
            calls.append(args[0])
            return [sys.executable, "-c", "print('up')"] if args[0] == "mode" else never
        with mock.patch.object(C, "nemo_argv", side_effect=argv):
            self.bar.show_for("library")
            self.bar.run(["story", "write", "x"])
            self.pump(lambda: "does not answer" in self.text())
        self.assertEqual(calls, ["story", "mode", "story"])


class TestASoftwareAppIsSaidPlainly(unittest.TestCase):
    """D291 (2026-11-22, Nemo first): a self-hosted video call and multi-streaming app proposal
    went Home -> the Theatre ("video"), which did not understand it; the Film Studio and
    Communications pointed it back to the Theatre; the Game Studio would have built it as a
    game and the Workshop drafted a hardware brief."""

    PROPOSAL = ("For the self-hosted call video app and multi streaming app that is similar to "
                "Streamyard I would require: multi-stream to at least 3 destinations, custom "
                "logos and overlays, up to 8 on-screen participants and 25 audio only, records "
                "locally, cameras capped at 720p/1080p, and a webinar mode to stream films.")

    def test_every_department_says_the_same_plain_thing(self):
        for key in ("theatre", "film", "comms", "studio", "workshop", "computer_lab"):
            r = asks.answer(key, self.PROPOSAL, {})
            self.assertEqual(r.kind, asks.SAY, key)
            self.assertIn("software app", r.say, key)
            self.assertNotIn("sounds like work for", r.say, key)

    def test_ordinary_asks_are_not_taken_for_one(self):
        self.assertEqual(asks.answer("theatre", "play the webinar recording", {}).kind, asks.RUN)
        self.assertEqual(asks.answer("workshop", "an ESP32 plant monitor that sends alerts to "
                                                 "a phone app", {}).kind, asks.DESIGN)
        self.assertEqual(asks.answer("studio", "a platformer where a fox collects berries",
                                     {}).argv[:2], ["studio", "new"])


if __name__ == "__main__":
    unittest.main()
