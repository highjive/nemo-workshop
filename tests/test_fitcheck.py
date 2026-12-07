"""The Workshop's Fitter (owner, 2026-11-29: "add the interference check"):
SolidCraft checks every part against the housing CadQuery wrote. The script,
the judging of its answer and the skips run anywhere; the pins are held to
NemoDoc, build-iso, nemodoc and the update check; the last class runs the
real solidcraft-cli where it is installed (the desktop)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import fitcheck as FC, staff, toolkit, toolupdates
from nemo.checks import FAIL, PASS, SKIP
from nemo.enclosure import Placed
from nemo.parts import Part

APP = Path(__file__).resolve().parent.parent
WALL = 1.2
PLACED = [Placed("bme280", 2.2, 2.2, 15, 13, 3), Placed("esp32c3_devkit", 2.2, 36.6, 52, 18, 11)]
HOUSING = ["Open CASCADE STEP translator 7.9 1"]


def part(ref, size, category="sensor"):
    return Part(ref=ref, name=ref, category=category, logic_v=3.3, supply_v=[3.3],
                current_ma=1, size_mm=size)


PARTS = [part("bme280", [15, 13, 3]), part("esp32c3_devkit", [52, 18, 11], "mcu")]
LAYOUT = {"bme280": {"x_mm": 2.2, "y_mm": 2.2, "turned": False},
          "esp32c3_devkit": {"x_mm": 2.2, "y_mm": 36.6, "turned": False}}


def answer(interferences=(), unchecked=(), checked=3):
    return [{"bodies": HOUSING, "created_bodies": HOUSING, "component_name": "housing"},
            {"id": 1}, {"id": 2},
            {"interferences": list(interferences), "unchecked": list(unchecked), "checked": checked}]


class TestTheScript(unittest.TestCase):
    def test_the_housing_as_written_then_each_part_on_the_floor_then_the_check(self):
        s = FC.script(Path("enclosure/housing.step"), PLACED, WALL)
        self.assertEqual(s[0]["command"], "file.insert_step")
        self.assertTrue(s[0]["params"]["flatten"])
        self.assertTrue(Path(s[0]["params"]["path"]).is_absolute())
        boxes = s[1:-1]
        self.assertEqual([b["params"]["body_name"] for b in boxes], ["bme280", "esp32c3_devkit"])
        esp = boxes[1]["params"]
        # Where cadquery_script puts its rim: wall + x, wall + y, on the floor.
        self.assertEqual(esp["corner"], [3.4, 37.8, 1.2])
        self.assertEqual((esp["length"], esp["width"], esp["height"]), (52, 18, 11))
        self.assertEqual(esp["operation"], "new")
        self.assertEqual(s[-1], {"command": "inspect.interference", "params": {}})


class TestJudging(unittest.TestCase):
    def test_no_overlap_passes(self):
        r = FC.judge(answer(), {"bme280", "esp32c3_devkit"})
        self.assertEqual(r.status, PASS)
        self.assertIn("no overlap among 3 bodies", r.detail)

    def test_an_overlap_names_the_part_the_housing_how_much_and_where(self):
        hit = {"a": HOUSING[0], "b": "esp32c3_devkit", "volume_mm3": 43.2,
               "center": [2.3, 46.8, 2.2]}
        r = FC.judge(answer([hit]), {"bme280", "esp32c3_devkit"})
        self.assertEqual(r.status, FAIL)
        self.assertEqual(r.detail, "esp32c3_devkit cuts 43.2 mm3 into the housing near (2.3, 46.8, 2.2) mm")

    def test_two_parts_that_overlap_are_named_both(self):
        hit = {"a": "bme280", "b": "esp32c3_devkit", "volume_mm3": 5.0, "center": [1, 2, 3]}
        self.assertIn("bme280 cuts 5.0 mm3 into esp32c3_devkit", FC.judge(answer([hit]), {"bme280", "esp32c3_devkit"}).detail)

    def test_a_touch_below_solidcrafts_own_line_is_not_an_overlap(self):
        hit = {"a": HOUSING[0], "b": "bme280", "volume_mm3": 0.001, "center": [0, 0, 0]}
        self.assertEqual(FC.judge(answer([hit]), {"bme280"}).status, PASS)

    def test_not_checked_is_not_clear(self):
        r = FC.judge(answer(unchecked=[{"a": HOUSING[0], "b": "bme280", "reason": "boolean failed"}]),
                     {"bme280"})
        self.assertEqual(r.status, FAIL)
        self.assertIn("not checked: the housing and bme280: boolean failed", r.detail)

    def test_no_answer_is_a_fail_not_a_pass(self):
        self.assertEqual(FC.judge([], {"bme280"}).status, FAIL)
        self.assertEqual(FC.judge([{"bodies": HOUSING}, {"x": 1}], {"bme280"}).status, FAIL)


class TestWhenItCannotCheck(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "housing.step").write_text("ISO-10303-21;", encoding="utf-8")
        (self.d / "layout.json").write_text(json.dumps(LAYOUT), encoding="utf-8")

    def test_not_installed_is_said_and_skipped(self):
        self.assertIsNone(FC.cli())                       # the sandbox turns it off
        # A note, not a skipped check (D153, D206): every guide would list a skip
        # as an open question, on every machine without SolidCraft.
        self.assertIsNone(FC.check(self.d / "housing.step", self.d / "layout.json", PARTS, WALL))
        self.assertIn("SolidCraft (solidcraft-cli) is not installed", FC.NOT_INSTALLED)
        self.assertIn("-SkipFitCheck", FC.NOT_INSTALLED)

    def test_no_layout_or_no_housing_is_skipped(self):
        exe = Path("solidcraft-cli")
        self.assertEqual(FC.check(self.d / "no.step", self.d / "layout.json", PARTS, WALL, exe=exe).status, SKIP)
        r = FC.check(self.d / "housing.step", self.d / "no.json", PARTS, WALL, exe=exe)
        self.assertEqual(r.status, SKIP)
        self.assertIn("no layout.json", r.detail)

    def test_a_run_is_kept_beside_the_housing_and_judged(self):
        def run(argv, **kw):
            out = Path(argv[argv.index("--json-out") + 1])
            out.write_text(json.dumps(answer()), encoding="utf-8")
            return subprocess.CompletedProcess(argv, 0, "", "")
        r = FC.check(self.d / "housing.step", self.d / "layout.json", PARTS, WALL,
                     exe=Path("solidcraft-cli"), run=run)
        self.assertEqual(r.status, PASS, r.detail)
        kept = json.loads((self.d / "fit-check.json").read_text(encoding="utf-8"))
        self.assertEqual(kept[-1]["command"], "inspect.interference")
        self.assertTrue((self.d / "fit-result.json").is_file())

    def test_a_run_that_stops_is_a_fail_with_its_words(self):
        run = lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "error: bad STEP")
        r = FC.check(self.d / "housing.step", self.d / "layout.json", PARTS, WALL,
                     exe=Path("solidcraft-cli"), run=run)
        self.assertEqual(r.status, FAIL)
        self.assertIn("exit 1", r.detail)
        self.assertIn("bad STEP", r.detail)


class TestWiring(unittest.TestCase):
    def test_the_enclosure_step_runs_it_and_owns_its_failure(self):
        src = (APP / "nemo" / "pipeline.py").read_text(encoding="utf-8")
        self.assertIn("fitcheck.check(self.p.housing_stl.with_suffix(\".step\"), layout, parts, wall)", src)
        self.assertIn("notes.append(fitcheck.NOT_INSTALLED)", src)
        self.assertIn("fitcheck.NAME))", src)

    def test_pinned_alike_in_nemodoc_build_iso_nemodoc_and_the_update_check(self):
        doc = (APP / "NemoDoc.ps1").read_text(encoding="utf-8-sig")
        name, size, sha = FC.SOURCES["windows"]
        self.assertIn(f'file = "{name}"; sha256 = "{sha}"; bytes = {size}', doc)
        self.assertIn(FC.URL.format(v=FC.VERSION, name=name), doc)
        self.assertIn("[switch]$SkipFitCheck", doc)
        self.assertIn('Join-Path $ToolsDir "solidcraft\\solidcraft-cli.exe"', doc)
        self.assertEqual(FC.HOME_WIN, Path(r"C:\Nemo\tools\solidcraft"))
        iso = (APP / "install" / "live-build" / "build-iso.sh").read_text(encoding="utf-8")
        lname, _, lsha = FC.SOURCES["linux"]
        self.assertEqual(lname, f"solidcraft-cli-{FC.VERSION}-linux-x86_64.tar.gz")
        self.assertIn(f"SC_V={FC.VERSION}", iso)
        self.assertIn(f"SC_SHA={lsha}", iso)
        self.assertIn('"$ROOT/opt/nemo/solidcraft/solidcraft-cli"', iso)
        self.assertEqual(FC.HOME_LINUX, Path("/opt/nemo/solidcraft"))
        self.assertIn('"$PREFIX/solidcraft/solidcraft-cli" --version',
                      (APP / "install" / "linux" / "nemodoc").read_text(encoding="utf-8"))
        tool = next(t for t in toolupdates.TOOLS if t.key == "solidcraft")
        self.assertEqual((tool.feed, tool.ours()), ("github:tangency-labs/solidcraft", FC.VERSION))

    def test_the_fitter_is_on_the_workshops_roster(self):
        e = staff.STAFF["workshop.fitter"]
        self.assertEqual(e.title, "Fitter")
        self.assertTrue(e.working)
        self.assertIn("workshop.fitter", toolkit.NEEDS)


def _installed() -> Path | None:
    with mock.patch.dict(os.environ, {"NEMO_SOLIDCRAFT": "on"}):
        return FC.cli()


@unittest.skipUnless(_installed(), "solidcraft-cli is not installed here")
class TestTheRealCheck(unittest.TestCase):
    """solidcraft-cli 0.51.2 itself: a housing made by it as a STEP (CadQuery's own
    output was checked by hand, 2026-11-29), then the parts fitted, and moved."""

    @classmethod
    def setUpClass(cls):
        cls.exe = _installed()
        cls.d = Path(tempfile.mkdtemp())
        tray = [{"command": "solid.box", "params": {"length": 90, "width": 60, "height": 20,
                 "corner": [0, 0, 0], "operation": "new", "body_name": "housing"}},
                {"command": "solid.box", "params": {"length": 87.6, "width": 57.6, "height": 20,
                 "corner": [WALL, WALL, WALL], "operation": "cut"}}]
        for ref, (x, y, sx, sy) in (("bme280", (2.2, 2.2, 15, 13)), ("esp32c3_devkit", (2.2, 36.6, 52, 18))):
            ox, oy = WALL + x - 1.7, WALL + y - 1.7            # rim_gap 0.5 + rim_wall 1.2
            tray += [{"command": "solid.box", "params": {"length": sx + 3.4, "width": sy + 3.4, "height": 2,
                      "corner": [ox, oy, WALL], "operation": "join", "touching": "one_body"}},
                     {"command": "solid.box", "params": {"length": sx + 1, "width": sy + 1, "height": 2,
                      "corner": [ox + 1.2, oy + 1.2, WALL], "operation": "cut"}}]
        (cls.d / "tray.json").write_text(json.dumps(tray), encoding="utf-8")
        subprocess.run([str(cls.exe), "run", str(cls.d / "tray.json"), "--out", str(cls.d / "housing.step"),
                        "--quiet"], check=True, timeout=300)

    def check(self, layout):
        (self.d / "layout.json").write_text(json.dumps(layout), encoding="utf-8")
        return FC.check(self.d / "housing.step", self.d / "layout.json", PARTS, WALL, exe=self.exe)

    def test_the_parts_in_their_places_fit(self):
        r = self.check(LAYOUT)
        self.assertEqual(r.status, PASS, r.detail)

    def test_a_board_moved_into_its_rim_is_found_and_measured(self):
        moved = json.loads(json.dumps(LAYOUT))
        moved["esp32c3_devkit"]["x_mm"] = 0.2                  # 2 mm into the rim
        r = self.check(moved)
        self.assertEqual(r.status, FAIL)
        # The rim's wall, 1.2 mm thick and 2 mm high, along the board's 18 mm side.
        self.assertIn("esp32c3_devkit cuts 43.2 mm3 into the housing", r.detail)


if __name__ == "__main__":
    unittest.main()
