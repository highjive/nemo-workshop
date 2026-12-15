"""The Art Studio's Renderer: a model's picture made in Blender, headless, by Nemo's own
script (nemo/blender.py; owner, 2026-12-15, "add what could help" after Blender MCP was
judged no help). Optional; a picture is checked before it is kept."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import blender

APP = Path(__file__).resolve().parent.parent


def picture(path: Path, size: int, model_share: float) -> Path:
    """A grey picture with an orange square on `model_share` of it."""
    from PIL import Image
    im = Image.new("RGB", (size, size), (107, 107, 107))
    side = int(size * model_share ** 0.5)
    if side:
        im.paste((204, 90, 20), (0, 0, side, side))
    im.save(path)
    return path


class TestWhereItIsAndWhatItRuns(unittest.TestCase):
    def test_the_sandbox_hides_this_machines_blender(self):
        self.assertIsNone(blender.find())
        done = blender.render(APP / "nothing.stl", Path(tempfile.gettempdir()) / "x.png")
        self.assertFalse(done.ok)
        self.assertEqual(done.said, blender.NOT_INSTALLED)

    def test_the_script_ships_with_nemo(self):
        self.assertTrue(blender.SCRIPT.is_file())
        self.assertIn('"data/blender/*.py"', (APP / "pyproject.toml").read_text(encoding="utf-8"))

    def test_the_command_is_headless_with_its_own_script_and_no_one_elses_settings(self):
        argv = blender.command("blender", Path("m.stl"), Path("m.png"), n=2)
        self.assertEqual(argv[:4], ["blender", "-b", "--factory-startup", "-t"])
        self.assertEqual(argv[argv.index("--python") + 1], str(blender.SCRIPT))
        self.assertEqual(argv[argv.index("--") + 1:], ["m.stl", "m.png", "640", "32", "0.8,0.3,0.06"])

    def test_the_script_turns_millimetres_into_metres(self):
        # Found in the trial: left in millimetres the model stood past the camera's far
        # limit and the picture was empty.
        s = blender.SCRIPT.read_text(encoding="utf-8")
        self.assertIn("model.scale = (0.001, 0.001, 0.001)", s)
        self.assertIn("model.data.shade_flat()", s)     # smooth shading rounded a box's edges
        self.assertNotIn("import requests", s)
        self.assertNotIn("urllib", s)

    def test_threads_like_the_composer(self):
        with mock.patch("os.cpu_count", return_value=2):
            self.assertEqual(blender.threads(), 2)
        with mock.patch("os.cpu_count", return_value=12):
            self.assertEqual(blender.threads(), 6)


class TestThePictureIsCheckedBeforeItIsKept(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)

    def test_a_picture_with_the_model_in_it_passes(self):
        self.assertEqual(blender.check(picture(self.tmp / "a.png", 640, 0.2)), "")

    def test_an_empty_picture_is_refused(self):
        # The first trial render: floor and sky, no model.
        self.assertIn("not in it", blender.check(picture(self.tmp / "a.png", 640, 0.0)))

    def test_a_picture_of_the_wrong_size_is_refused(self):
        self.assertIn("not 640 x 640", blender.check(picture(self.tmp / "a.png", 320, 0.2)))

    def _render_with(self, write):
        stl = self.tmp / "model.stl"
        stl.write_bytes(b"\0" * 84)
        png = self.tmp / "model-render.png"
        png.write_bytes(b"the earlier picture")

        def fake(argv, **kw):
            write(Path(argv[argv.index("--") + 2]))
            return subprocess.CompletedProcess(argv, 0, "NEMO RENDER scene 0.1 s render 1.0 s faces 12\n", "")
        with mock.patch.object(blender, "find", return_value="blender"), \
                mock.patch("subprocess.run", side_effect=fake):
            return blender.render(stl, png), png

    def test_a_good_render_replaces_the_picture(self):
        done, png = self._render_with(lambda p: picture(p, 640, 0.2))
        self.assertTrue(done.ok, done.said)
        self.assertEqual(done.png, png)
        self.assertEqual(blender.check(png), "")
        self.assertFalse(png.with_name("model-render.new.png").exists())

    def test_a_bad_render_is_deleted_and_the_earlier_picture_kept(self):
        done, png = self._render_with(lambda p: picture(p, 640, 0.0))
        self.assertFalse(done.ok)
        self.assertIn("not kept", done.said)
        self.assertEqual(png.read_bytes(), b"the earlier picture")
        self.assertFalse(png.with_name("model-render.new.png").exists())

    def test_no_picture_from_blender_is_said(self):
        done, png = self._render_with(lambda p: None)
        self.assertFalse(done.ok)
        self.assertIn("did not make the picture", done.said)


class TestInTheArtStudio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, _sandbox.home_env(self.tmp.name)); env.start()
        self.addCleanup(env.stop)
        from nemo.config import Config
        self.cfg = Config.load()
        self.model = self.cfg.path("paths.models") / "shed-tag"
        self.model.mkdir(parents=True)
        (self.model / "spec.json").write_text(json.dumps({"name": "Shed Tag", "shapes": []}),
                                              encoding="utf-8")
        (self.model / "checks.json").write_text("[]", encoding="utf-8")
        (self.model / "model.stl").write_bytes(b"\0" * 84)

    def test_the_desk_offers_it_and_shows_the_render_once_there_is_one(self):
        from nemo import desks
        entry = desks.entries("art_studio", self.cfg)[0][0]
        self.assertIn(["model", "render", "Shed Tag"], [a.argv for a in entry.actions])
        self.assertEqual(entry.picture, self.model / "model-iso.png")
        (self.model / "model-iso.png").write_bytes(b"png")
        (self.model / "model-render.png").write_bytes(b"png")
        entry = desks.entries("art_studio", self.cfg)[0][0]
        self.assertEqual(entry.picture, self.model / "model-render.png")

    def test_a_relief_keeps_its_top_view(self):
        from nemo import desks
        self.assertEqual(desks._model_picture(self.model, "relief"), self.model / "model-top.png")
        (self.model / "model-render.png").write_bytes(b"png")
        self.assertEqual(desks._model_picture(self.model, "relief"), self.model / "model-top.png")

    def test_the_ask_box_and_the_command(self):
        from nemo import asks, cli
        r = asks.answer("art_studio", "render the shed tag", {})
        self.assertEqual(r.argv, ["model", "render", "shed tag"])
        self.assertEqual(asks.answer("art_studio", "render", {}).kind, asks.SAY)
        with mock.patch("builtins.print"):
            self.assertEqual(cli.main(["model", "render", "no such model"]), 1)
            self.assertEqual(cli.main(["model", "render", "shed tag"]), 1)   # no Blender here


@unittest.skipUnless(os.environ.get("NEMO_TEST_BLENDER") != "off" and
                     __import__("nemo.platform_probe", fromlist=["find_tool"]).find_tool("blender"),
                     "Blender is not installed here")
class TestARealRender(unittest.TestCase):
    """Blender itself, where it is installed (about 15 s on the desktop)."""

    def test_a_box_is_rendered_and_passes_its_check(self):
        from nemo.render import box_stl
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        stl = box_stl(tmp / "box.stl", 800, 500, 300)   # 800 m unscaled: past the far limit
        with mock.patch.dict(os.environ, {"NEMO_BLENDER": "on"}):
            done = blender.render(stl, tmp / "box.png", size=160, samples=8)
        self.assertTrue(done.ok, done.said)
        self.assertEqual(blender.check(tmp / "box.png", 160), "")


if __name__ == "__main__":
    unittest.main()
