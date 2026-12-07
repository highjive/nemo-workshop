"""Layout and usability, from opening every screen in turn (2026-11-22, the owner:
"check for any improvements to layout or usability of nemo menu and departments").
Each test fails on the code before D293-D298."""
import os
import sys
import tempfile
import unittest
from unittest import mock

import _sandbox; _sandbox.activate()   # D112: before any nemo import

from nemo import desks


class AHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, _sandbox.home_env(self.tmp.name)); env.start()
        self.addCleanup(env.stop)
        from nemo.config import Config
        self.cfg = Config.load()

    def project(self, folder, name, no_parts=False, firmware=False):
        root = self.cfg.path("paths.projects") / folder
        (root / "firmware").mkdir(parents=True)            # every project is made with one
        (root / "brief.yaml").write_text(f"name: {name}\nno_parts: {str(no_parts).lower()}\n",
                                         encoding="utf-8")
        if firmware:
            (root / "firmware" / "platformio.ini").write_text("[env]\n", encoding="utf-8")


class TestTheListsSayWhatIsThere(AHome):
    def test_d296_projects_sharing_a_name_show_their_folders(self):
        from nemo.gui import controller as C
        self.project("rfid-player", "rfid-music-player")
        self.project("rfid-player-2", "rfid-music-player")
        self.project("plant-alarm", "Plant alarm")
        shown = C.display_names(["plant-alarm", "rfid-player", "rfid-player-2"], self.cfg)
        self.assertEqual(shown, ["Plant alarm", "rfid-music-player (rfid-player)",
                                 "rfid-music-player (rfid-player-2)"])

    def test_d297_a_prop_with_no_board_is_not_listed_for_firmware(self):
        self.project("blunderbuss", "blunderbuss", no_parts=True)
        self.project("rfid-player", "rfid player")
        self.project("weather", "weather", firmware=True)
        for key in ("computer_lab", "bench"):
            entries, problem = desks.entries(key, self.cfg)
            self.assertEqual(problem, "", key)
            self.assertEqual([e.id for e in entries], ["rfid-player", "weather"], key)
        bench = {e.id: e.about for e in desks.entries("bench", self.cfg)[0]}
        self.assertIn("not written yet", bench["rfid-player"])
        self.assertIn("firmware to put on its board", bench["weather"])

    def test_d295_a_department_is_named_as_a_sentence_names_it(self):
        from nemo import companion
        from nemo.staff import DEPARTMENTS
        names = {k: d.name for k, d in DEPARTMENTS.items()}
        self.assertTrue(companion.suggestion("gaming", ["game"], names).startswith("Gaming could"))
        self.assertTrue(companion.suggestion("printshop", ["print"], names)
                        .startswith("The Print Shop could"))


@unittest.skipUnless(_sandbox.has_display(), "needs a display")
class TestTheScreens(AHome):
    def setUp(self):
        super().setUp()
        try:
            from nemo.gui import app as A
        except ImportError:
            self.skipTest("tkinter not installed")
        self.A = A
        self.app = A.NemoApp(); self.app.update(); self.addCleanup(self.app.destroy)

    def room(self, key):
        r = self.app.open_department(key); self.app.update()
        r.end_introductions(); self.app.update()
        return r

    @unittest.skipUnless(sys.platform.startswith("win"), "Windows' maximised state")
    def test_d293_coming_back_from_home_stays_maximised(self):
        self.app.state("zoomed"); self.app.update()
        self.app.withdraw(); self.app.update()               # Home (Nemo Mode) is shown
        self.app.deiconify(); self.app.update()              # back to the Workshop
        self.assertEqual(self.app.state(), "zoomed")

    def test_d294_the_reply_area_shows_only_with_words_in_it(self):
        self.room("library")
        bar = self.app.ask_bar
        self.assertFalse(bar.reply.winfo_ismapped())
        bar.tell("Written.")
        self.app.update()
        self.assertTrue(bar.reply.winfo_ismapped())
        bar.clear(); self.app.update()
        self.assertFalse(bar.reply.winfo_ismapped())

    def test_d295_gaming_is_not_the_gaming(self):
        self.assertEqual(self.room("gaming").title(), "Gaming")
        self.assertEqual(self.room("printshop").title(), "The Print Shop")

    def test_d298_a_game_written_by_the_model_says_so(self):
        self.assertEqual(self.A.KIND_SHOWN["by_model"], "written by the model")

    def test_d300_a_name_wider_than_the_list_gets_a_scroll_bar_under_it(self):
        r = self.room("audio")
        self.assertFalse(r.list_x.winfo_manager())                 # nothing listed
        r.entries = [desks.Entry("x", "a-very-long-story-name-for-children: 01 The Storm Begins "
                                 "on the Night the Lamp Went Out", "", [])]
        r._fit_list_x(); self.app.update()
        self.assertTrue(r.list_x.winfo_ismapped())
        y = r.list_x.winfo_y()
        self.assertGreater(y, r.list_box.winfo_y() + r.list_box.winfo_height() - 1)
        self.assertLess(y, r.new_button.winfo_y())
        r.entries = [desks.Entry("x", "short")]
        r._fit_list_x(); self.app.update()
        self.assertFalse(r.list_x.winfo_manager())

    def test_d301_an_empty_list_is_said_once(self):
        r = self.room("storeroom")
        self.assertEqual(r.entry_title.cget("text"), r.desk.empty)
        self.assertEqual(r.list_note.cget("text"), "")


class TestThePrintShopsList(AHome):
    def model(self, name, pieces=()):
        root = self.cfg.path("paths.models") / name
        (root / "pieces").mkdir(parents=True)
        (root / "model.stl").write_text("solid\n", encoding="utf-8")
        for p in pieces:
            (root / "pieces" / f"{p}.stl").write_text("solid\n", encoding="utf-8")

    def test_d299_pieces_sit_under_their_model_in_number_order(self):
        self.model("card-stand")
        self.model("gun-a", ["piece-10", "pins", "piece-2", "piece-1"])
        entries, problem = desks.entries("printshop", self.cfg)
        self.assertEqual(problem, "")
        labels = [e.label for e in entries]
        at = labels.index("gun-a (Art Studio, 4 to print)")
        self.assertEqual([l.strip() for l in labels[at + 1:at + 5]],
                         ["└ piece 1", "└ piece 2", "└ piece 10", "└ pins"])
        self.assertIn("card-stand (Art Studio)", labels)
        piece = entries[at + 1]
        self.assertEqual(piece.actions[0].argv, ["print", "slice", "gun-a-piece-1"])


if __name__ == "__main__":
    unittest.main()
