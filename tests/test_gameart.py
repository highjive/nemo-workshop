"""The Game Studio's pictures and sounds (owner 2026-12-06: "for godot games are sprites
and graphics handled", then "all of it"; D307-D311). Painting is stood in for; the
cut-out's check is run on real pictures made here; one game is run in the real Godot
with its pictures and sounds where Godot is installed."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import cutout, gameart as GA, gamestudio as G

FOX = ("a platformer called Fox Run where you play as a red fox who collects acorns and "
       "must reach the den, three levels, in a forest")


def thing_on_white(path: Path, colour=(200, 60, 30)) -> Path:
    """A painting of one thing on a plain white ground."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (512, 512), "white")
    ImageDraw.Draw(im).ellipse((150, 120, 360, 400), fill=colour, outline="black", width=6)
    im.save(path)
    return path


def a_scene(path: Path) -> Path:
    """A painting that is a whole scene: grass to every edge, a hole in the middle."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (512, 512), (70, 140, 50))
    ImageDraw.Draw(im).ellipse((180, 200, 330, 330), fill=(60, 40, 20))
    im.save(path)
    return path


def blob(size=(120, 160)):
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((0, 0, size[0] - 1, size[1] - 1), fill=(200, 60, 30, 255))
    return im


class TestWhatIsPainted(unittest.TestCase):
    def test_d307_each_sprite_is_one_thing_on_white_facing_right(self):
        p = GA.sprite_prompts("red fox", "acorns", "the den")
        self.assertIn("a sticker of a red fox, side view facing right", p["player"])
        self.assertIn("one acorn,", p["collect"])
        self.assertIn("a sticker of a den", p["goal"])
        for words in p.values():
            self.assertIn("isolated on a plain white background", words)
            self.assertIn("natural colours", words)
        self.assertEqual(GA.sprite_prompts("owl")["player"].split(",")[0], "a sticker of an owl")
        self.assertEqual(GA.singular("berries"), "berry")
        self.assertEqual(GA.singular("glass"), "glass")

    def test_d308_the_setting_is_read_and_painted_behind(self):
        s = G.design(FOX)
        self.assertEqual(s.setting, "forest")
        self.assertIn("setting: forest (your words)", s.said)
        self.assertIn("a forest", GA.backdrop_prompt("forest"))
        self.assertIn("at night", GA.backdrop_prompt("", "night") + GA.backdrop_prompt("cave", "night"))
        self.assertIn("earth and grass", GA.ground_prompt("forest"))
        self.assertEqual(G.design("a platformer with jumps").setting, "")

    def test_d308_the_ground_tiles_without_a_hard_seam(self):
        from PIL import Image
        im = Image.new("RGB", (96, 96))
        px = im.load()
        for y in range(96):
            for x in range(96):
                px[x, y] = (x * 2, y * 2, 100)          # a left-to-right ramp: a seam if tiled
        t = GA.tileable(im).load()
        for y in range(0, 96, 8):
            left, right = t[0, y], t[95, y]
            self.assertLess(abs(left[0] - right[0]), 20)


class TestTheCutOutsCheck(unittest.TestCase):
    def test_d307_a_scene_is_not_a_thing_and_a_scrap_is_not_either(self):
        with tempfile.TemporaryDirectory() as d:
            good = thing_on_white(Path(d) / "good.png")
            scene = a_scene(Path(d) / "scene.png")
            self.assertGreater(cutout.plain_edge(good), 0.99)
            self.assertLess(cutout.plain_edge(scene), 0.01)
            self.assertTrue(cutout.a_thing(good, blob((210, 280))))
            self.assertFalse(cutout.a_thing(scene, blob((150, 130))))       # a scrap of the scene
            self.assertFalse(cutout.a_thing(good, blob((20, 30))))          # a scrap


class TestASprite(unittest.TestCase):
    def test_d307_a_scene_is_painted_again_then_kept_when_it_is_one_thing(self):
        paints = []

        def paint(cfg, out, prompt, seed, size, say):
            paints.append(seed)
            (a_scene if len(paints) == 1 else thing_on_white)(Path(out))
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(GA, "_paint", side_effect=paint), \
             mock.patch("nemo.cutout.cut", return_value=blob((210, 280))):
            size = GA.make_sprite(None, "player", "words", Path(d), 5)
            self.assertEqual(paints, [5, 105])                   # the next seed
            self.assertTrue((Path(d) / "player.png").is_file())
            self.assertEqual(size, [192, 256])                   # kept at most SPRITE_SIDE
            self.assertEqual(list(Path(d).glob("*.painted.png")), [])

    def test_d307_never_one_thing_means_a_shape(self):
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(GA, "_paint", side_effect=lambda c, o, *a: a_scene(Path(o))), \
             mock.patch("nemo.cutout.cut", return_value=blob()):
            with self.assertRaises(GA.ArtError):
                GA.make_sprite(None, "goal", "words", Path(d), 1)
            self.assertFalse((Path(d) / "goal.png").exists())

    def test_d307_the_players_box_is_its_sprites_shape(self):
        self.assertEqual(GA.Art().player_box(), [32, 44])
        self.assertEqual(GA.Art(sprites={"player": [462, 273]}).player_box(), [60, 44])
        self.assertEqual(GA.Art(sprites={"player": [40, 200]}).player_box(), [24, 44])


class TestSounds(unittest.TestCase):
    def test_d309_four_sounds_made_by_code(self):
        with tempfile.TemporaryDirectory() as d:
            names = GA.make_sounds(Path(d))
            self.assertEqual(names, ["jump", "collect", "goal", "fall"])
            for n in names:
                with wave.open(str(Path(d) / f"{n}.wav")) as w:
                    self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()),
                                     (1, 2, GA.RATE))
                    self.assertGreater(w.getnframes(), GA.RATE * 0.05)


class TestNothingToPaintWith(unittest.TestCase):
    def test_no_painting_means_shapes_and_sounds_said(self):
        with tempfile.TemporaryDirectory() as d:
            art = GA.make(None, Path(d), "fox", paint=False)
            self.assertEqual(art.sprites, {})
            self.assertTrue(any("no pictures" in s for s in art.said))
            self.assertEqual(len(list((Path(d) / "sounds").glob("*.wav"))), 4)
            self.assertEqual(json.loads((Path(d) / "art.json").read_text(encoding="utf-8"))
                             ["sounds"], art.sounds)


class TestTheModelsGames(unittest.TestCase):
    def test_d311_it_is_told_of_the_pictures_and_may_use_them(self):
        self.assertNotIn("no images", G.MODEL_SYSTEM)
        self.assertIn("NemoArt.sprite(<name>, <height>)", G.MODEL_SYSTEM)
        note = G.art_note(GA.Art(sprites={"player": [1, 1], "collect": [1, 1]}, backdrop=True,
                                 sounds=["jump"]))
        self.assertIn('"player", "collect"', note)
        self.assertIn('sounds: "jump"', note)
        self.assertEqual(G.art_note(GA.Art()), "")

    def test_d311_what_it_shows_is_read_from_the_idea(self):
        s = G.model_subjects("a game where you steer a little boat on the sea at night and "
                             "collect stars while avoiding rocks")
        self.assertEqual((s["player"], s["collect"], s["setting"], s["back"]),
                         ("boat", "stars", "sea", "night"))

    def test_d311_its_pictures_are_painted_before_the_model_takes_the_gpu(self):
        from nemo import cli, modes
        order = []
        with mock.patch("nemo.machine.is_desktop", return_value=True), \
             mock.patch.object(modes, "current", return_value=mock.Mock(name="x", running=False)), \
             mock.patch.object(G, "paint_ahead", side_effect=lambda *a, **k: order.append("paint")), \
             mock.patch.object(modes, "start", side_effect=lambda *a: order.append("model") or (True, "up")), \
             mock.patch.object(G, "make", side_effect=G.StudioError("stop here")), \
             redirect_stdout(io.StringIO()):
            cli.cmd_studio(mock.Mock(action="new", words=["a", "boat", "among", "rocks"]),
                           _cfg())
        self.assertEqual(order, ["paint", "model"])

    def test_d311_a_function_with_no_body_gets_pass(self):
        script = ("extends Node2D\n\nfunc _ready():\n\tprint(1)\n\nfunc _physics_process(delta):\n"
                  "\t# moved in _process\n\nfunc other():\n\tpass\n")
        fixed, said = G.slips(script)
        self.assertIn("func _physics_process(delta):\n\tpass\n", fixed)
        self.assertEqual(fixed.count("pass"), 2)
        self.assertTrue(any("'pass' put in 1" in s for s in said))


def _cfg():
    from nemo.config import Config
    return Config.load(Path("/nonexistent"))


def _stand_in_art(cfg, where, player, collect="", goal="", setting="", back="day",
                  sky=(0.5, 0.7, 0.9), seed=1, paint=True, say=print):
    """gameart.make with the Artist stood in for: pictures drawn here, sounds real."""
    from PIL import Image
    folder = where / "sprites"
    folder.mkdir(parents=True, exist_ok=True)
    art = GA.Art(sounds=GA.make_sounds(where / "sounds"))
    for role, size in (("player", (180, 110)), ("collect", (60, 80))):
        blob(size).save(folder / f"{role}.png")
        art.sprites[role] = list(size)
    Image.new("RGB", (256, 144), (40, 120, 60)).save(folder / "backdrop.png")
    Image.new("RGB", (48, 48), (90, 70, 40)).save(folder / "ground.png")
    art.backdrop = art.ground = True
    (where / "art.json").write_text(json.dumps(art.__dict__), encoding="utf-8")
    return art


@unittest.skipUnless(G.godot() is not None, "Godot is not installed here")
class TestARealGameWithPictures(unittest.TestCase):
    def test_d307_d309_godot_runs_it_with_its_pictures_and_sounds(self):
        from nemo.config import Config
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.dict(os.environ, _sandbox.home_env(d)), \
             mock.patch("nemo.machine.is_desktop", return_value=True), \
             mock.patch.object(GA, "make", side_effect=_stand_in_art):
            cfg = Config.load(Path("/nonexistent"))
            with redirect_stdout(io.StringIO()):
                made = G.make(cfg, FOX)
            self.assertTrue(made.check.ok, made.check.lines)
            script = (made.where / "main.gd").read_text(encoding="utf-8")
            self.assertIn('NemoArt.sprite("player", PLAYER_DRAW)', script)
            self.assertIn("const PLAYER_BOX = Vector2(58, 44)", script)
            self.assertIn('NemoArt.play("jump")', script)
            self.assertIn('NemoArt="*res://nemo_art.gd"',
                          (made.where / "project.godot").read_text(encoding="utf-8"))
            self.assertTrue((made.where / "nemo_art.gd").is_file())
            self.assertTrue((made.where / "sprites" / "player.png").is_file())


if __name__ == "__main__":
    unittest.main()
