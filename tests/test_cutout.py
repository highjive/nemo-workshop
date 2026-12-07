"""The Anime Studio's scissors (nemo/cutout.py, D305, 2026-12-06): one pin in
the code, NemoDoc and the image build; off in the sandbox; and, where the model
is installed, a real cut of a figure painted on a plain ground."""
from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import cutout as C

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


class TestOnePin(unittest.TestCase):
    def test_nemodoc_and_the_image_fetch_the_same_file(self):
        url, sha, size = C.SOURCE
        doc = _read("NemoDoc.ps1")
        line = next(x for x in doc.splitlines() if x.startswith("$CutoutFile"))
        self.assertIn(f'sha256 = "{sha}"', line)
        self.assertIn(f"bytes = {size}", line)
        self.assertIn(f'url = "{url}"', line)
        self.assertIn("[switch]$SkipCutout", doc)
        iso = _read("install/live-build/build-iso.sh")
        self.assertIn(f"CUT_SHA={sha}", iso)
        self.assertIn(url, iso)
        self.assertNotIn("\r\n", iso)               # bash in the chroot reads LF only

    def test_onnxruntime_is_pinned_by_hash_for_both_pythons(self):
        req = _read("nemo/data/cutout-requirements.txt")
        self.assertIn("onnxruntime==1.32.0", req)
        self.assertEqual(len(re.findall(r"--hash=sha256:[0-9a-f]{64}", req)), 3)
        for where in ("NemoDoc.ps1", "install/live-build/build-iso.sh"):
            self.assertIn("cutout-requirements.txt", _read(where))


class TestOffInTheSandbox(unittest.TestCase):
    def test_off_means_not_available(self):
        self.assertEqual(os.environ.get("NEMO_CUTOUT"), "off")
        self.assertIsNone(C.model_path())
        self.assertFalse(C.available())


def _installed() -> bool:
    with mock.patch.dict(os.environ, {"NEMO_CUTOUT": "on"}):
        return C.available()


@unittest.skipUnless(_installed(), "the cut-out model is not installed here")
class TestARealCut(unittest.TestCase):
    def test_a_figure_comes_off_its_plain_ground(self):
        # One of Nemo's own figure sheets (an invented keeper), shrunk to 256 square.
        # (A figure drawn by code is no test: the model does not take a stick
        # drawing for a character, and its mask is noise.)
        pic = ROOT / "tests" / "data" / "anime-figure.png"
        with mock.patch.dict(os.environ, {"NEMO_CUTOUT": "on"}):
            cut = C.cut(pic)
            m = C.mask(pic)
        self.assertEqual(cut.mode, "RGBA")
        self.assertLess(cut.width, 256 * 0.7)        # trimmed to him, not the square
        self.assertGreater(cut.height, 256 * 0.85)   # head to feet
        self.assertGreater(cut.getchannel("A").getpixel((cut.width // 2, cut.height // 2)), 200)
        self.assertEqual([m.getpixel(p) for p in ((2, 2), (253, 2), (2, 253), (253, 253))],
                         [0, 0, 0, 0])               # the plain ground is gone


if __name__ == "__main__":
    unittest.main()
