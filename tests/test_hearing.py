"""Nemo's hearing (owner 2026-12-07: "do both 1 and 2", OpenWhisper's model):
Parakeet TDT 110M through sherpa-onnx, listening for the parts library's words, and
spoken.tidy writing part numbers as the library writes them. The words and the
repair run anywhere; the last class hears with the real model where it is installed."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import speech, spoken
from nemo.parts import PartsLibrary

APP = Path(__file__).resolve().parent.parent
PRINTER = "Creality Kobra 3"


def known():
    return spoken.known_codes(PartsLibrary.load(), PRINTER)


class TestTidy(unittest.TestCase):
    """What the trial's recognisers really heard (40 requests, 2026-12-07), and
    what Nemo writes for it."""

    CASES = [
        ("Make me a desk weather display with an ESP thirty two C three and an OLED.",
         "Make me a desk weather display with an ESP32-C3 and an OLED."),
        ("How many hours will a two thousand M AR battery last?",
         "How many hours will a 2000 mAh battery last?"),
        ("How many hours will a two thousand MR battery last?",
         "How many hours will a 2000 mAh battery last?"),
        ("How many hours will a 2000 mR battery last?",           # Whisper
         "How many hours will a 2000 mAh battery last?"),
        ("Add an RC five hundred and twenty two card reader and a DF player to the music box.",
         "Add an RC522 card reader and a DFPlayer to the music box."),
        ("Use a BME two hundred and eighty sensor on the i two C bus.",
         "Use a BME280 sensor on the I2C bus."),
        ("Put a DS one eight B two zero in an SG nine zero servo on the pico.",   # said digit by digit
         "Put a DS18B20 in an SG90 servo on the pico."),
        ("Put a DS eighteen B twenty and an SG ninety servo on the Pico.",
         "Put a DS18B20 and an SG90 servo on the Pico."),
        ("Slice the pot for the Cobra three.", "Slice the pot for the Kobra three."),
        ("Make me a desk weather display with an ESP32C3 and an OLED.",          # Whisper
         "Make me a desk weather display with an ESP32-C3 and an OLED."),
    ]

    def test_part_numbers_and_units_are_written_as_the_library_writes_them(self):
        k = known()
        for heard, want in self.CASES:
            self.assertEqual(spoken.tidy(heard, k, PRINTER), want, heard)

    def test_ordinary_numbers_keep_their_words_and_nothing_is_guessed(self):
        k = known()
        for same in ("Write me a story about two brothers.",
                     "Check in mood six, sleep seven hours.",
                     "Make me a desk weather display with an ESB thirty two C three.",   # ESB: no such code
                     "Use a BME twenty eighty sensor."):                               # not 280: left
            self.assertEqual(spoken.tidy(same, k, PRINTER), same)
        self.assertEqual(spoken.tidy("one hundred cats", k), "100 cats")

    def test_a_code_is_not_joined_across_a_sentence(self):
        self.assertEqual(spoken.tidy("It was DS. Eighteen B twenty came later.", known(), PRINTER),
                         "It was DS. Eighteen B twenty came later.")

    def test_the_printer_is_put_right_only_before_its_number(self):
        k = known()
        self.assertEqual(spoken.tidy("a cobra in the garden", k, PRINTER), "a cobra in the garden")
        self.assertEqual(spoken.tidy("the Cobra three", k, PRINTER), "the Kobra three")

    def test_numbers(self):
        for words, figures in (("thirty two", "32"), ("two thousand", "2000"), ("eighteen", "18"),
                               ("five hundred and twenty two", "522"), ("one eight", "18"),
                               ("two thousand five hundred", "2500"), ("nine zero", "90")):
            got = spoken._number(words.split(), 0)
            self.assertEqual(got, (figures, len(words.split())), words)
        self.assertIsNone(spoken._number(["hundred"], 0))


class TestWordsToListenFor(unittest.TestCase):
    def test_they_come_from_what_nemo_knows_and_carry_no_figures(self):
        words = spoken.listen_for(PartsLibrary.load(), PRINTER)
        for w in ("ESP", "BME", "DS", "SG", "RC", "MPU", "OLED", "RFID", "DF player", "Kobra",
                  "flintlock", "blunderbuss"):
            self.assertIn(w, words)
        self.assertFalse([w for w in words if re.search(r"\d", w)])
        self.assertNotIn("M hz", words)                     # MHz is a unit, not a product name

    def test_the_bpe_vocabulary_is_made_from_the_models_own_tokens(self):
        with tempfile.TemporaryDirectory() as t:
            model = Path(t) / "m"; model.mkdir()
            (model / "tokens.txt").write_text("<unk> 0\n\u2581t 1\n\u2581th 2\nin 3\n<blk> 4\n",
                                              encoding="utf-8")
            out = speech.bpe_vocab(model, Path(t))
            self.assertEqual(out.read_text(encoding="utf-8"), "\u2581t\t-1\n\u2581th\t-2\nin\t-3\n")
            self.assertNotEqual(out.parent, model)           # the model folder may be read-only


class TestChoosing(unittest.TestCase):
    def test_the_sandbox_does_not_hear_with_this_machines_parakeet(self):
        self.assertEqual(os.environ.get("NEMO_PARAKEET"), "off")
        self.assertIsNone(speech.parakeet())

    def test_parakeet_is_found_beside_vosk_and_whisper_comes_first(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / speech.PARAKEET
            d.mkdir()
            for f in ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt"):
                (d / f).write_bytes(b"x")
            with mock.patch.dict(os.environ, {"NEMO_PARAKEET": ""}), \
                    mock.patch.object(speech, "model_dirs", return_value=[Path(t) / speech.MODEL_NAME]):
                self.assertEqual(speech.parakeet(), d)
                with mock.patch.object(speech, "whisper", return_value=None), \
                        mock.patch.object(speech, "_hear_parakeet", return_value="heard") as hear:
                    self.assertEqual(speech._transcribe(Path("x.wav"), None, ""), "heard")
                    hear.assert_called_once()

    def test_every_engines_words_are_tidied(self):
        with mock.patch.object(speech, "_transcribe", return_value="a two thousand MR battery"), \
                mock.patch.object(speech, "_knowledge", return_value=(PartsLibrary.load(), PRINTER)):
            self.assertEqual(speech.transcribe(Path("x.wav")), "a 2000 mAh battery")
        with mock.patch.object(speech, "_transcribe", return_value=""), \
                mock.patch.object(speech, "_knowledge", return_value=(None, "")):
            self.assertEqual(speech.transcribe(Path("x.wav")), "")


class TestPinned(unittest.TestCase):
    def test_nemodoc_and_the_image_fetch_the_same_model_by_hash(self):
        file, size, sha = speech.PARAKEET_SOURCE
        doc = (APP / "NemoDoc.ps1").read_text(encoding="utf-8-sig")
        self.assertIn(f'file = "{file}"; sha256 = "{sha}"; bytes = {size}; dir = "{speech.PARAKEET}"', doc)
        self.assertIn(speech.PARAKEET_URL.format(file=file), doc)
        iso = (APP / "install" / "live-build" / "build-iso.sh").read_text(encoding="utf-8")
        self.assertIn(f"PARAKEET={speech.PARAKEET}", iso)
        self.assertIn(f"PARAKEET_SHA={sha}", iso)
        self.assertIn(f"{speech.PARAKEET}/encoder.int8.onnx",
                      (APP / "install" / "linux" / "nemodoc").read_text(encoding="utf-8"))

    def test_the_credits_name_nvidia_and_its_licence(self):
        from nemo import credits
        self.assertIn(("Parakeet TDT 110M", "hearing speech on the laptop", "NVIDIA", "CC-BY-4.0",
                       "https://huggingface.co/nvidia/parakeet-tdt_ctc-110m"), credits.SYSTEM)


REAL = Path(r"C:\Nemo\models\speech") / speech.PARAKEET


@unittest.skipUnless((REAL / "encoder.int8.onnx").is_file()
                     and __import__("importlib").util.find_spec("sherpa_onnx"),
                     "Parakeet and sherpa-onnx are not on this machine")
class TestRealParakeet(unittest.TestCase):
    def test_it_hears_the_sample_request(self):
        with mock.patch.dict(os.environ, {"NEMO_PARAKEET": ""}), \
                mock.patch.object(speech, "whisper", return_value=None), \
                mock.patch.object(speech, "model_dirs", return_value=[REAL.parent / speech.MODEL_NAME]):
            speech._PARAKEET = None
            heard = speech.transcribe(APP / "tests" / "data" / "speech-lamp.wav")
        self.assertIn("lamp", heard.lower())


if __name__ == "__main__":
    unittest.main()
