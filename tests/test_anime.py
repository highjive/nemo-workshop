"""The Anime Studio (owner, 2026-11-24: makevoid's Make an Anime, local).
The plan and its check, timing, voices, the camera, the score's duck, what
is made again and what is not, takes; then a real short with ffmpeg and a
stand-in voice and painter, so nothing is spoken or painted."""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import anime as A, filmstudio as F, staff, toolkit
from test_filmstudio import AHome, fake_voice, probe


def fake_paint(out, prompt, cfg=None, seed=7, say=print, size=(512, 512), **kw):
    """A plain picture the size asked, its colour from the seed."""
    from PIL import Image
    Image.new("RGB", tuple(size), (seed % 251, 90, 140)).save(out)
    return Path(out)


def value(expr: str, t: float) -> float:
    """ffmpeg's expression for the duck, worked out in Python at time t."""
    py = expr.replace("clip(", "_clip(")
    return eval(py, {"__builtins__": {}}, {"_clip": lambda x, a, b: max(a, min(b, x)),
                                           "max": max, "t": t})


class TestThePlan(unittest.TestCase):
    def test_the_example_reads_back_the_same_and_passes_clean(self):
        plan = A.example("The Clockmaker")
        again = A.parse(__import__("yaml").safe_load(A.dump(plan)))
        self.assertEqual(A.dump(again), A.dump(plan))
        r = A.check(again)
        self.assertTrue(r.ok, r.problems)
        self.assertEqual(r.notes, [])                      # the example is its own good model
        self.assertEqual(r.paintings, 4 + 1 + 2)           # keyframes, the place, two portraits

    def test_the_check_stops_what_cannot_be_made(self):
        plan = A.example("X")
        plan.shots[0].camera = "dolly-zoom"
        plan.shots[1].who = ["nobody"]
        plan.shots[2].place = "moon"
        plan.shots[3].lines[0].who = "ghost"
        plan.shots.append(A.Shot("wide", "workshop", picture="again"))
        plan.shots.append(A.Shot("bad name!", "workshop", picture="x"))
        plan.shots.append(A.Shot("blank", "workshop"))
        plan.shots.append(A.Shot("mine", image="no-such.png"))
        plan.shots.append(A.Shot("held", "workshop", picture="x", strength=0.99))
        plan.cast["ada"].pitch = 12
        plan.cast["bram"].speed = 2.0
        r = A.check(plan)
        said = " | ".join(r.problems)
        for want in ("dolly-zoom", "'nobody' is not in the cast", "place 'moon'",
                     "'ghost' is not in the cast", "used twice", "letters, numbers and dashes",
                     "nothing to paint", "no-such.png is not there", "strength 0.99",
                     "pitch 12", "speed 2"):
            self.assertIn(want, said)
        self.assertFalse(r.ok)

    def test_notes_say_without_stopping(self):
        plan = A.example("X")
        plan.cast["bram"].pitch, plan.cast["bram"].speed = 3.0, 1.05   # the same as Ada
        plan.cast["bram"].look = ""
        plan.shots[0].picture = " ".join(["word"] * 70)
        plan.shots[1].strength = A.HOLD_ROOM
        r = A.check(plan)
        self.assertTrue(r.ok, r.problems)
        said = " | ".join(r.notes)
        for want in ("Ada and Bram have the same voice", "Bram has no look",
                     f"reads about {A.PROMPT_WORDS}", "paints no one into it"):
            self.assertIn(want, said)

    def test_a_draft_is_stopped_until_it_is_read(self):
        plan = A.example("X")
        plan.draft = True
        self.assertIn("still a draft", " ".join(A.check(plan).problems))

    def test_the_cast_comes_first_in_a_keyframe(self):
        # A close-up of Ada lost her red hair with the picture first (2026-11-24).
        plan = A.example("X")
        words = A.prompt_for(plan, plan.shots[2])
        self.assertTrue(words.startswith("Ada, young woman, short red hair"), words)
        self.assertLess(words.index("close-up"), words.index("clockmaker's workshop"))
        self.assertTrue(words.endswith(plan.style))


class TestTimeAndSound(unittest.TestCase):
    def test_lines_decide_a_shots_length(self):
        starts, length = A.layout([2.0, 1.0], 0)
        self.assertEqual(starts, [A.AIR, A.AIR + 2.0 + A.GAP])
        self.assertAlmostEqual(length, A.AIR + 2.0 + A.GAP + 1.0 + A.AIR)
        self.assertEqual(A.layout([1.0], 9.0)[1], 9.0)          # never shorter than asked
        self.assertEqual(A.layout([], 0)[1], A.DEFAULT_SHOT)
        self.assertEqual(A.layout([], 1.0)[1], A.MIN_SHOT)

    def test_a_voice_moves_in_pitch_and_keeps_the_pace_asked(self):
        f = A.voice_filter(0, 1.0, 22050)
        self.assertIn("asetrate=22050", f)
        self.assertIn("atempo=1.00000", f)
        # Up an octave: asetrate doubles, so atempo halves to keep the pace.
        self.assertIn("asetrate=44100", A.voice_filter(12, 1.0, 22050))
        self.assertIn("atempo=0.50000", A.voice_filter(12, 1.0, 22050))
        for pitch in (A.PITCH[0], A.PITCH[1]):
            for speed in A.SPEED:
                for t in re.findall(r"atempo=([\d.]+)", A.voice_filter(pitch, speed, 22050)):
                    self.assertTrue(0.5 <= float(t) <= 2.0, (pitch, speed, t))

    def test_lines_are_laid_where_they_start(self):
        d = Path(tempfile.mkdtemp())
        def line(name, v, n):
            p = d / name
            with wave.open(str(p), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(A.RATE)
                w.writeframes(b"".join(int(v).to_bytes(2, "little", signed=True) for _ in range(n)))
            return p
        out = A.mix_lines([(line("a.wav", 1000, 10), 0.0), (line("b.wav", 32000, 10), 0.0001),
                           (line("c.wav", 7, 100), 0.999)], 1.0, d / "m.wav")
        with wave.open(str(out), "rb") as w:
            self.assertEqual(w.getnframes(), A.RATE)
            import array
            s = array.array("h", w.readframes(w.getnframes()))
        self.assertEqual(s[0], 1000)
        self.assertEqual(s[4], 32767)                       # clipped, not wrapped
        self.assertEqual(s[-1], 7)                          # cut at the shot's end
        self.assertEqual(s[A.RATE // 2], 0)

    def test_the_score_goes_down_under_each_line_and_back(self):
        expr = A.duck_curve([(2.0, 1.0), (5.0, 0.5)])
        g = 10 ** (A.DUCK_DB / 20)
        self.assertAlmostEqual(value(expr, 0.0), 1.0)
        self.assertAlmostEqual(value(expr, 2.5), g, places=4)
        self.assertAlmostEqual(value(expr, 2.0 - A.RAMP / 2), 1 - (1 - g) / 2, places=4)
        self.assertAlmostEqual(value(expr, 3.0 + A.RAMP + 0.01), 1.0)
        self.assertAlmostEqual(value(expr, 5.2), g, places=4)
        self.assertEqual(A.duck_curve([]), "1")

    def test_every_camera_move_cuts_to_16_9_and_never_stretches(self):
        for move in A.CAMERA:
            f = A.camera_filter(move, 3.0)
            self.assertIn("force_original_aspect_ratio=increase", f)
            self.assertIn(f"crop={F.WIDTH * 2}:{F.HEIGHT * 2}", f)
            self.assertIn(f"s={F.WIDTH}x{F.HEIGHT}", f)
        self.assertIn("z='1'", A.camera_filter("still", 3.0))
        self.assertIn("x='(iw-iw/zoom)*min(on/90,1)'", A.camera_filter("pan-right", 3.0))
        self.assertIn("1.18-0.18", A.camera_filter("pull-out", 3.0))


class TestFromAStory(AHome):
    def test_names_become_the_cast_and_quotes_their_lines(self):
        d = self.cfg.path("paths.stories") / "the-bell"
        d.mkdir(parents=True)
        (d / "story.md").write_text(
            "# The Bell\n\nThe tower stood over the harbour. At dusk Marta climbed the stairs "
            "with Tobias behind her.\n\n“It has not rung in years,” said Tobias. Marta "
            "smiled. “Then we ring it,” Marta answered.\n", encoding="utf-8")
        plan = A.from_story(d)
        self.assertTrue(plan.draft)
        self.assertEqual(set(plan.cast), {"marta", "tobias"})
        lines = [(l.who, l.say) for s in plan.shots for l in s.lines]
        self.assertIn(("tobias", "It has not rung in years,"), lines)
        self.assertIn(("marta", "Then we ring it,"), lines)
        self.assertNotEqual(plan.cast["marta"].pitch, plan.cast["tobias"].pitch)


class TestAsking(AHome):
    def test_the_film_studios_box_sends_anime_words_here(self):
        from nemo import asks
        said = {t: asks._film(t, {}).argv for t in (
            "make an anime of the-bell", "new anime The Clockmaker", "check anime Clockmaker",
            "make the anime The Clockmaker", "anime", "animate", "render scene opening")}
        self.assertEqual(said["make an anime of the-bell"], ["anime", "story", "the-bell"])
        self.assertEqual(said["new anime The Clockmaker"], ["anime", "new", "The Clockmaker"])
        self.assertEqual(said["check anime Clockmaker"], ["anime", "check", "Clockmaker"])
        self.assertEqual(said["make the anime The Clockmaker"], ["anime", "make", "Clockmaker"])
        self.assertEqual(said["anime"], ["anime", "list"])
        self.assertEqual(said["animate"], ["film", "animate"])           # still the Animator
        self.assertEqual(said["render scene opening"], ["film", "animate", "opening"])

    def test_a_plan_is_found_with_or_without_its_the(self):
        path = A.save(self.cfg, A.example("The Clockmaker"))
        self.assertEqual(A.find(self.cfg, "The Clockmaker"), path)
        self.assertEqual(A.find(self.cfg, "clockmaker"), path)            # the ask box drops "The"
        self.assertIsNone(A.find(self.cfg, "Clock"))


class TestStaff(unittest.TestCase):
    def test_the_anime_director_is_on_the_film_studios_roster(self):
        e = staff.STAFF["film.anime"]
        self.assertTrue(e.working)
        self.assertIn("film.anime", toolkit.NEEDS)


@unittest.skipUnless(_sandbox.has_display(), "no display")
class TestTheWindow(AHome):
    def test_draft_check_new_check_make(self):
        try:
            from nemo.gui import app as G
        except ImportError:
            self.skipTest("tkinter not installed")
        d = self.cfg.path("paths.stories") / "the-bell"
        d.mkdir(parents=True)
        (d / "story.md").write_text("# The Bell\n\nMarta climbed the tower. “Ring it,” "
                                    "said Marta.\n", encoding="utf-8")
        app = G.NemoApp(); app.update()
        try:
            app.cfg = self.cfg
            w = G.FilmStudio(app); app.update()
            self.assertEqual(w.anime.cget("values"), "")             # no plans yet
            # No model up, whatever this machine is running (a loaded game model drafted it).
            with mock.patch("nemo.router.Router.local_up", return_value=False):
                w.anime_story(); app.update()
            self.assertEqual(w.anime.get(), "The Bell")
            self.assertIsNone(w.anime_check())                      # a draft is stopped
            self.assertIn("STOP: it is still a draft", w.out.get("1.0", "end"))
            with mock.patch("tkinter.simpledialog.askstring", return_value="Clockwork"):
                w.anime_new()
            self.assertEqual(w.anime.get(), "Clockwork")
            self.assertIsNotNone(w.anime_check())
            made = A.Made(self.home / "c.mp4", 20.0, None, ["4 shot(s)"])
            with mock.patch.object(A, "make", return_value=made) as mk:
                w.anime_make()
                for _ in range(40):
                    app.update(); app.after(100)
                    if w._job is None and str(w.btn_anime.cget("state")) == "normal":
                        break
            self.assertEqual(mk.call_args.args[1].title, "Clockwork")
            self.assertFalse(mk.call_args.kwargs["paint"])           # unticked: cards
            self.assertEqual(str(w.btn_anime.cget("state")), "normal")
            self.assertIn("c.mp4 on the videos shelf", w.note.cget("text"))
            w.destroy()
        finally:
            app.destroy()


@unittest.skipUnless(F.ffmpeg(), "ffmpeg not installed here")
class TestARealShort(AHome):
    def make(self, plan, **kw):
        with mock.patch("nemo.voice.speak", side_effect=fake_voice), \
             mock.patch("nemo.artist.paint", side_effect=fake_paint):
            return A.make(self.cfg, plan, say=lambda s: None, **kw)

    def test_a_short_is_timed_by_its_lines_and_plays_on_a_chromecast(self):
        from nemo import mediainfo
        plan = A.example("The Clockmaker")
        A.save(self.cfg, plan)
        made = self.make(plan)
        s = probe(made.film)
        video, sound = float(s["video"]["duration"]), float(s["audio"]["duration"])
        # The stand-in voice is 1 s a line, at speed 1.05, 0.9 and 1 (the narrator).
        lines = [1 / 1.05, 1 / 0.9, 1.0]
        want = (F.TITLE_SECONDS + 3.5 + A.layout([lines[1]], 0)[1] + A.layout([lines[0]], 0)[1]
                + max(3.0, A.layout([lines[2]], 0)[1]) + F.CREDITS_SECONDS)
        self.assertAlmostEqual(video, want, delta=0.35)
        self.assertLess(abs(video - sound), 0.25)
        self.assertTrue(mediainfo.verdict(mediainfo.probe(made.film))[0])
        srt = made.subtitles.read_text(encoding="utf-8")
        self.assertIn("Bram: It has not ticked in forty years.", srt)
        self.assertIn("\nAnd somewhere in the dark, it ticked.", srt)     # the narrator, unnamed
        work = A.studio(self.cfg, plan.title)
        self.assertTrue((work / "sheets" / "place-workshop.png").is_file())
        self.assertTrue((work / "sheets" / "char-ada.png").is_file())
        self.assertEqual(A.pending(self.cfg, plan), [])

    def test_only_what_changed_is_made_again_and_takes_are_kept(self):
        plan = A.example("Takes")
        self.make(plan)
        work = A.studio(self.cfg, plan.title)
        with mock.patch("nemo.artist.paint", side_effect=fake_paint) as painter, \
             mock.patch("nemo.voice.speak", side_effect=fake_voice) as voice:
            A.make(self.cfg, plan, say=lambda s: None)
            self.assertEqual(painter.call_count, 0)        # nothing new
            self.assertEqual(voice.call_count, 0)
            plan.shots[1].picture += ", rain on the glass"
            plan.shots[2].lines[0].say = "Then it is time."
            A.make(self.cfg, plan, say=lambda s: None)
            self.assertEqual(painter.call_count, 1)        # that keyframe only
            self.assertEqual(voice.call_count, 1)          # that line only
        rejected = sorted(p.name for p in (work / "rejected").iterdir())
        self.assertTrue(any(n.endswith("bram.png") for n in rejected), rejected)
        self.assertTrue(any(n.endswith("ada-00.wav") for n in rejected), rejected)
        first = (work / "keyframes" / "ada.png").read_bytes()
        self.make(plan, retake="ada")
        self.assertEqual(json.loads((work / "takes.json").read_text())["ada"], 1)
        self.assertNotEqual((work / "keyframes" / "ada.png").read_bytes(), first)
        self.make(plan, use_take={"ada": 0})                 # back to the first: the same picture
        self.assertEqual((work / "keyframes" / "ada.png").read_bytes(), first)
        with self.assertRaises(A.AnimeError):
            self.make(plan, retake="nobody")

    def test_a_plan_that_fails_its_check_makes_nothing(self):
        plan = A.example("Broken")
        plan.shots[0].camera = "spin"
        with self.assertRaises(A.AnimeError):
            self.make(plan)
        self.assertFalse((F.videos_shelf(self.cfg) / "Broken.mp4").exists())

    def test_the_score_plays_under_the_short(self):
        from test_filmstudio import tone
        plan = A.example("Scored")
        song = tone(self.home / "song.wav", 2.0)
        plan.music = str(song)
        made = self.make(plan, music_path=A.find_music(self.cfg, plan.music))
        self.assertIn("ducked under the voices", " ".join(made.notes))
        s = probe(made.film)
        self.assertLess(abs(float(s["video"]["duration"]) - float(s["audio"]["duration"])), 0.25)

    def test_quick_makes_cards_and_paints_nothing(self):
        plan = A.example("Quick")
        with mock.patch("nemo.voice.speak", side_effect=fake_voice), \
             mock.patch("nemo.artist.paint", side_effect=AssertionError("painted")):
            made = A.make(self.cfg, plan, paint=False, say=lambda s: None)
        self.assertTrue(made.film.is_file())


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- D302-D304 (2026-12-05)
WIND = " The wind howled over the sea, and the waves broke on the dark rocks below." * 6
CAT_STORY = (
    "# The Keeper's Cat\n\n"
    "The storm hit the village at night. Mr. Hobbs, the keeper, checked the lamp. "
    "He felt a chill and sat down, pale and weak." + WIND + "\n\n"
    "Pip, the cat, watched from the window. She leapt onto the ledge and climbed the "
    "stairs to the lamp." + WIND + "\n\n"
    "Now, the lamp was out. She pressed the switch with her paw and the light came back."
    + WIND + "\n")


class FakeRouter:
    """Answers each ask with the next of `answers` (dicts made JSON)."""
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def ask(self, task, system, user, **kw):
        self.asked.append((task, system, user, kw))
        return mock.Mock(text=json.dumps(self.answers.pop(0)))


class TestStoryToPlan(AHome):
    """D302-D304: "make an anime of <story>" made seven silent pictures, one of
    them of the words "Mr.", with no looks or places; the cat got a man's
    voice; the clockmaker's apprentice was in no cast."""

    def cat(self, canon=True) -> Path:
        d = self.cfg.path("paths.stories") / "the-keepers-cat"
        d.mkdir(parents=True)
        (d / "story.md").write_text(CAT_STORY, encoding="utf-8")
        if canon:
            (d / "canon.json").write_text(json.dumps({"people": {
                "Mr. Hobbs": {"he_she": "he"}, "Pip": {"he_she": "she"}}}), encoding="utf-8")
        return d

    def test_d302_a_title_or_an_initial_does_not_end_a_sentence(self):
        said = F.sentences("Mr. Hobbs sat down. J. R. Bell came in! Dr. No left? Yes.")
        self.assertEqual(said, ["Mr. Hobbs sat down.", "J. R. Bell came in!", "Dr. No left?",
                                "Yes."])
        plan = A.from_story(self.cat())
        self.assertFalse(any(s.picture.strip() in ("Mr.", "Dr.") for s in plan.shots))

    def test_d303_a_story_with_no_quotes_is_told_by_the_narrator_all_through(self):
        plan = A.from_story(self.cat())
        for s in plan.shots:
            self.assertTrue(s.lines, s.name)
            self.assertTrue(all(l.who == A.NARRATOR for l in s.lines))
        told = " ".join(l.say for s in plan.shots for l in s.lines)
        self.assertIn("Mr. Hobbs, the keeper, checked the lamp.", told)
        self.assertIn("the light came back.", told)
        self.assertTrue(all(len(l.say) <= A.TOLD_CHARS for s in plan.shots for l in s.lines))

    def test_d303_quotes_and_their_tags_are_not_read_by_the_narrator(self):
        cast = {"marta": A.Character("marta", "Marta"), "tobias": A.Character("tobias", "Tobias")}
        lines = A.told("Marta climbed. “It is late,” said Tobias. “Then ring it,” Marta "
                       "answered. Night fell.", cast)
        self.assertEqual([(l.who, l.say) for l in lines], [
            (A.NARRATOR, "Marta climbed."), ("tobias", "It is late,"),
            ("marta", "Then ring it,"), (A.NARRATOR, "Night fell.")])

    def test_d303_he_goes_down_she_goes_up(self):
        plan = A.from_story(self.cat())
        self.assertLess(plan.cast["hobbs"].pitch, 0)               # was +3, the first named
        self.assertGreater(plan.cast["pip"].pitch, 0)
        cast = {k: A.Character(k, k) for k in "abcd"}
        A.pitch_voices(cast, {"a": "he", "b": "he", "c": "she", "d": "she"})
        self.assertEqual(len({c.pitch for c in cast.values()}), 4)

    def test_d304_who_is_in_a_scene_and_who_is_introduced(self):
        plan = A.from_story(self.cat())
        self.assertEqual(set(plan.cast), {"hobbs", "pip"})          # not "Now", not "Hobbs" twice
        self.assertEqual(plan.cast["hobbs"].name, "Mr. Hobbs")
        self.assertIn("pip", plan.shots[-1].who)                    # "She pressed the switch"
        self.assertEqual(A.introduced("Luka, the apprentice, knelt. Now, the lamp was out."),
                         {"Luka"})
        self.assertEqual(A.story_says(CAT_STORY, "Pip"), ["cat"])
        self.assertEqual(A.story_says(CAT_STORY, "Mr. Hobbs"), [])    # a job is not a look

    def good(self, plan) -> dict:
        return {"cast": {"hobbs": "old man, grey beard, oilskin coat",
                         "pip": "small black cat, green eyes"},
                "places": ["lighthouse lamp room at night, rain on the glass",
                           "village harbour in a storm"],
                "shots": [{"place": 2, "picture": "he stands at the window, holding a lamp"},
                          {"place": 1, "picture": "the cat leaps onto the ledge by the window"},
                          {"place": 1, "picture": "the cat presses the switch, the lamp shines"}
                          ][:len(plan.shots)]}

    def test_d304_the_designers_words_are_checked_in_code(self):
        plan = A.from_story(self.cat())
        good = self.good(plan)
        self.assertEqual(A.review_design(plan, good, CAT_STORY), [])
        bad = json.loads(json.dumps(good))
        bad["cast"]["pip"] = "young girl, red coat"                 # the 4B's answer
        bad["cast"]["hobbs"] = "Hobbs, an old man"
        bad["places"].append("a")
        bad["shots"][0]["place"] = 9
        bad["shots"][1]["picture"] = bad["places"][0]               # the place copied
        bad["shots"][-1]["picture"] = " ".join(["word"] * 40)
        faults = " | ".join(A.review_design(plan, bad, CAT_STORY))
        self.assertIn("Pip's look does not say cat", faults)
        self.assertIn("uses the name Hobbs", faults)
        self.assertIn("scene 1's place 9", faults)
        self.assertIn("scene 2's picture repeats place 1", faults)
        self.assertIn("has 40 words", faults)
        schema = A.design_schema(list(plan.cast), len(plan.shots))
        self.assertEqual(schema["properties"]["cast"]["required"], ["hobbs", "pip"])
        self.assertEqual(schema["properties"]["shots"]["minItems"], len(plan.shots))

    def test_d304_design_sends_back_once_then_uses_it(self):
        d = self.cat()
        plan = A.from_story(d)
        bad = self.good(plan); bad["cast"]["pip"] = "a girl"
        router = FakeRouter(bad, self.good(plan))
        self.assertEqual(A.design(plan, d, router, say=lambda s: None), [])
        self.assertFalse(plan.draft)
        self.assertIn("does not say cat", router.asked[1][2])       # told why
        self.assertIn("Pip (she; the story says: cat)", router.asked[0][2])
        self.assertEqual(plan.cast["pip"].look, "small black cat, green eyes")
        self.assertEqual(plan.shots[0].place, "place-2")
        self.assertTrue(A.check(plan).ok, A.check(plan).problems)
        self.assertEqual(router.asked[0][0], "story")

    def test_d304_a_few_bad_scenes_keep_their_sentence_and_the_rest_is_used(self):
        d = self.cat()
        plan = A.from_story(d)
        sentence = plan.shots[1].picture
        bad = self.good(plan); bad["shots"][1]["place"] = 7
        self.assertEqual(A.design(plan, d, FakeRouter(bad, bad), say=lambda s: None), [])
        self.assertEqual(plan.shots[1].picture, sentence)
        self.assertEqual(plan.shots[1].place, "")
        self.assertEqual(plan.shots[0].place, "place-2")
        plan = A.from_story(d)
        worse = self.good(plan); worse["places"] = []
        faults = A.design(plan, d, FakeRouter(worse, worse), say=lambda s: None)
        self.assertTrue(faults)
        self.assertTrue(plan.draft)                                  # left for him to write

    def test_d304_a_picture_that_says_its_place_is_not_told_it_twice(self):
        plan = A.Plan("T", "style", {}, {"p": A.Place("p", "a lighthouse in a storm")},
                      [A.Shot("s", "p", [], "A lighthouse in a storm.")])
        self.assertEqual(A.prompt_for(plan, plan.shots[0]).lower().count("lighthouse"), 1)

    def test_d304_the_film_paints_the_designers_pictures(self):
        d = self.cat()
        film = F.plan_story(d)
        draft = A.from_story(d)
        self.assertEqual(F.design_pictures(film, d, FakeRouter(self.good(draft)),
                                           say=lambda s: None), [])
        self.assertIn("small black cat", film.scenes[1].prompt)
        self.assertIn("leaps onto the ledge", film.scenes[1].prompt)

    def test_d304_the_cli_asks_for_the_model_and_writes_nothing_without_it(self):
        from nemo import cli
        d = self.cat()
        with mock.patch("nemo.router.Router.local_up", return_value=False), \
             mock.patch("nemo.cli.Config.load", return_value=self.cfg), \
             mock.patch("builtins.print") as said:
            rc = cli.main(["anime", "story", d.name, "--json"])
        self.assertEqual(rc, 3)
        out = " ".join(str(c.args[0]) for c in said.call_args_list if c.args)
        self.assertIn('"needs_model"', out)
        self.assertIsNone(A.find(self.cfg, "The Keeper's Cat"))
        with mock.patch("nemo.cli.Config.load", return_value=self.cfg), \
             mock.patch("builtins.print"):
            self.assertEqual(cli.main(["anime", "story", d.name, "--by-code"]), 0)
        self.assertTrue(A.load(A.find(self.cfg, "The Keeper's Cat")).draft)
        from nemo.gui import askbar
        self.assertIn("anime", askbar.JSON_COMMANDS)


@unittest.skipUnless(F.ffmpeg(), "ffmpeg not installed here")
class TestTheShelfName(AHome):
    def test_d304_an_anime_does_not_overwrite_the_film_of_its_story(self):
        plan = A.example("The Bell")
        with mock.patch("nemo.voice.speak", side_effect=fake_voice):
            made = A.make(self.cfg, plan, paint=False, say=lambda s: None)
        self.assertEqual(made.film.name, "The Bell anime.mp4")


# ---------------------------------------------------------------- D305-D306 (2026-12-06)
def fake_cut(picture, out=None):
    """The scissors, standing in: a figure 60 x 180 and, apart from it, a
    smaller piece (a lamp painted beside them), on a clear ground."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (120, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 10, 59, 189), fill=(200, 30, 30, 255))
    d.rectangle((100, 0, 119, 20), fill=(30, 30, 200, 255))
    return im


class Placing:
    """The cut-out model, present (stood in for)."""
    def setUp(self):
        super().setUp()
        for p in (mock.patch("nemo.cutout.available", return_value=True),
                  mock.patch("nemo.cutout.cut", side_effect=fake_cut)):
            p.start()
            self.addCleanup(p.stop)


class TestEachFigureIsPaintedAlone(Placing, AHome):
    """D305 (owner: "images are jumbled with one part the lighthouse having wiskers"):
    a shot with its cast is laid out by code from figures painted alone."""

    def test_a_figure_sheet_each_for_the_cast_in_shots(self):
        plan = A.example("Alone")
        sheets = dict(A._sheet_inputs(plan))
        self.assertIn("sheets/fig-ada.png", sheets)
        self.assertIn("sheets/fig-bram.png", sheets)
        self.assertIn("a single figure", sheets["sheets/fig-ada.png"]["prompt"])
        self.assertIn("plain white background", sheets["sheets/fig-ada.png"]["prompt"])

    def test_a_peopled_shot_is_blended_lightly_and_an_empty_one_is_not(self):
        plan = A.example("Alone")
        work = A.studio(self.cfg, plan.title)
        by = {s.name: s for s in plan.shots}
        peopled = A._frame_inputs(work, plan, by["wide"], 0)
        self.assertEqual((peopled["strength"], peopled["steps"]), (A.BLEND, A.BLEND_STEPS))
        self.assertEqual([w for w, _ in peopled["placed"]], ["ada"])
        empty = A._frame_inputs(work, plan, by["clock"], 0)
        self.assertNotIn("placed", empty)
        self.assertEqual(empty["strength"], A.STRENGTH)

    def test_the_owners_own_strength_is_kept(self):
        plan = A.example("Alone")
        plan.shots[0].strength = 0.6
        inputs = A._frame_inputs(A.studio(self.cfg, plan.title), plan, plan.shots[0], 0)
        self.assertNotIn("placed", inputs)
        self.assertEqual(inputs["strength"], 0.6)

    def test_the_layout_stands_each_one_by_size_on_the_place(self):
        from PIL import Image
        plan = A.example("Alone")
        plan.cast["cat"] = A.Character("cat", "Tib", "small black cat, yellow eyes")
        shot = A.Shot("two", "workshop", ["bram", "cat"], "the two of them by the fire")
        work = A.studio(self.cfg, plan.title)
        (work / "sheets").mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (512, 512), (20, 120, 20)).save(work / "sheets" / "place-workshop.png")
        for w in ("bram", "cat"):
            Image.new("RGB", (512, 512), "white").save(work / "sheets" / f"fig-{w}.png")
        out = A.compose(work, plan, shot, work / "layout.png")
        im = Image.open(out)
        self.assertEqual(im.size, A.FRAME)
        px = im.load()
        W, H = A.FRAME

        def red_rows(cx):
            return [y for y in range(H) if px[cx, y][0] > 150]
        man, cat = red_rows(round(W * 0.34)), red_rows(round(W * 0.66))
        self.assertAlmostEqual(len(man), H * A.FIGURE_HEIGHT * 180 / 180, delta=4)
        self.assertAlmostEqual(len(cat), H * A.CREATURE_HEIGHT, delta=4)
        self.assertAlmostEqual(max(man), H * A.FEET_AT, delta=2)    # feet on the ground
        self.assertAlmostEqual(max(cat), H * A.FEET_AT, delta=2)
        blue = sum(1 for x in range(W) for y in range(H) if px[x, y][2] > 150 and px[x, y][0] < 80)
        self.assertEqual(blue, 0)                   # the lamp beside the figure is left out

    @unittest.skipUnless(F.ffmpeg(), "ffmpeg not installed here")
    def test_the_keyframe_is_painted_from_the_layout(self):
        plan = A.example("Alone")
        calls = []

        def paint(out, prompt, cfg=None, seed=7, say=print, size=(512, 512), **kw):
            calls.append((Path(out).name, kw))
            return fake_paint(out, prompt, cfg, seed, say, size, **kw)
        with mock.patch("nemo.voice.speak", side_effect=fake_voice), \
             mock.patch("nemo.artist.paint", side_effect=paint):
            A.make(self.cfg, plan, say=lambda s: None)
        kw = dict(calls)["wide.png"]
        self.assertEqual(Path(kw["reference"]).name, "wide.layout.png")
        self.assertEqual((kw["strength"], kw["steps"]), (A.BLEND, A.BLEND_STEPS))
        self.assertEqual(Path(dict(calls)["clock.png"]["reference"]).name, "place-workshop.png")
        self.assertIn("fig-ada.png", dict(calls))
        # A new look paints that figure again and its shots, and only those.
        calls.clear()
        plan.cast["bram"].look += ", grey scarf"
        with mock.patch("nemo.voice.speak", side_effect=fake_voice), \
             mock.patch("nemo.artist.paint", side_effect=paint):
            A.make(self.cfg, plan, say=lambda s: None)
        self.assertEqual(sorted(n for n, _ in calls), ["bram.png", "char-bram.png", "fig-bram.png"])


class TestOnlyTheLargestPiece(unittest.TestCase):
    def test_the_smaller_pieces_are_cleared(self):
        im = A._largest(fake_cut(None))
        self.assertEqual(im.size, (60, 180))


@unittest.skipUnless(F.ffmpeg(), "ffmpeg not installed here")
class TestNothingIsSigned(AHome):
    """D306 (owner 2026-12-06: "no signing anime or movies"): every picture of an
    anime and of a film is painted unsigned, and no mark is put on the video."""

    def test_the_anime_and_the_film_are_painted_unsigned(self):
        signed = []

        def paint(out, prompt, cfg=None, seed=7, say=print, size=(512, 512), **kw):
            signed.append(kw.get("signed", True))
            return fake_paint(out, prompt, cfg, seed, say, size)
        plan = A.example("Unsigned")
        with mock.patch("nemo.voice.speak", side_effect=fake_voice),              mock.patch("nemo.artist.paint", side_effect=paint):
            A.make(self.cfg, plan, say=lambda s: None)
            film = F.plan_story(self.story(chapters=1, paras=2))
            F.make_film(self.cfg, film, paint=True, say=lambda s: None)
        self.assertTrue(signed)
        self.assertEqual(set(signed), {False})
        self.assertFalse(hasattr(F, "sign_video"))
