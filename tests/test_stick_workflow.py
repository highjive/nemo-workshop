"""Building the image and writing the stick (2026-12-07).

One evening's builds were lost to the glue around them, not to Nemo: commands
hand-quoted through PowerShell -> wsl -> bash broke twice, a failed build
printed "exit=0", a squashfs too big for FAT32 was only caught by the copy, a
read-only chkdsk found 22 lost cluster chains on the stick, and the stick
writer lived in a scratch folder (rebuilt from an old transcript). Both steps
are now scripts in install/live-build; these read them, and PowerShell parses
them where it is installed. Neither is run here: one needs WSL and an hour,
the other the owner's stick.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "install" / "live-build"
BUILD = LIVE / "build-in-wsl.ps1"
WRITE = LIVE / "write-stick.ps1"


def read(p: Path) -> str:
    if not p.exists():
        raise unittest.SkipTest(f"{p.name} is not in this layout")
    return p.read_text(encoding="utf-8")


def powershell() -> str | None:
    return shutil.which("powershell") or shutil.which("pwsh")


@unittest.skipUnless(powershell(), "no PowerShell here")
class TestTheyParse(unittest.TestCase):
    def test_both_scripts_parse(self):
        for p in (BUILD, WRITE):
            read(p)
            cmd = ("$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile("
                   f"'{p}', [ref]$null, [ref]$e); $e.Count")
            out = subprocess.run([powershell(), "-NoProfile", "-Command", cmd],
                                 capture_output=True, text=True, encoding="utf-8")
            with self.subTest(p.name):
                self.assertEqual(out.stdout.strip(), "0", out.stdout + out.stderr)


class TestBuildInWsl(unittest.TestCase):
    def setUp(self):
        self.s = read(BUILD)

    def test_only_a_commit_is_built(self):
        self.assertIn("status --porcelain", self.s)
        self.assertIn("Commit first", self.s)
        # The clone must be at exactly that commit, not merely pulled.
        self.assertIn("not $commit", self.s)

    def test_bash_is_given_a_script_file_not_a_quoted_line(self):
        self.assertIn("WriteAllText($script", self.s)
        self.assertIn("UTF8Encoding $false", self.s)          # no BOM for bash
        self.assertIn('-join "`n"', self.s)                     # LF, not CR LF
        self.assertNotRegex(self.s, r"wsl(\.exe)?[^\n]*bash -c")

    def test_a_failed_build_leaves_the_last_good_image(self):
        self.assertIn('".new.iso"', self.s)
        self.assertIn("--out '$(ConvertTo-WslPath $new)'", self.s)
        move = self.s.index("Move-Item $new $Out")
        self.assertLess(self.s.index("$rc -ne 0"), move)
        self.assertIn("is unchanged", self.s)

    def test_the_exit_code_is_the_builds_own(self):
        self.assertIn("rc=`$?", self.s)
        self.assertIn("exit `$rc", self.s)
        self.assertIn("$rc = $LASTEXITCODE", self.s)

    def test_the_pc_is_kept_awake_and_let_go(self):
        self.assertIn("SetThreadExecutionState", self.s)
        let_go = self.s.index("finally")
        self.assertIn("SetThreadExecutionState($ES_CONTINUOUS)", self.s[let_go:])

    def test_it_records_what_was_built(self):
        self.assertIn('".commit.txt"', self.s)
        self.assertIn("build-iso.log", self.s)


class TestWriteStick(unittest.TestCase):
    def setUp(self):
        self.s = read(WRITE)

    def test_only_the_nemoiso_stick(self):
        self.assertIn('-ne "NEMOISO"', self.s)

    def test_the_file_system_is_checked_first(self):
        check = self.s.index('chkdsk "${letter}:"')
        self.assertLess(check, self.s.index("Mount-DiskImage"))
        self.assertIn("$LASTEXITCODE -ne 0", self.s)
        self.assertIn("chkdsk ${letter}: /f", self.s)          # told, never run
        self.assertNotRegex(self.s, r'chkdsk "\$\{letter\}:" /[fFrRxX]')

    def test_the_owners_things_are_kept(self):
        for name in ("NemoData", "bench", "Nemo", "ldlinux.sys", "autorun.inf"):
            self.assertIn(f'"{name}"', self.s)
        self.assertIn('-like "FOUND.*"', self.s)
        self.assertNotIn("Remove-Item", self.s)

    def test_too_big_or_no_room_stops_before_copying(self):
        first_copy = self.s.index("Copy-Item")
        self.assertLess(self.s.index("-ge 4GB"), first_copy)
        self.assertLess(self.s.index("$grow -gt $free"), first_copy)

    def test_every_copy_is_read_back(self):
        after = self.s[self.s.index("Copy-Item"):]
        self.assertIn("Get-FileHash $t.Dst", after)
        self.assertIn("hash differs", after)

    def test_a_dry_run_writes_nothing(self):
        loop = self.s[self.s.index("foreach ($t in $todo)"):]
        self.assertLess(loop.index("if ($DryRun) { continue }"), loop.index("Copy-Item"))


if __name__ == "__main__":
    unittest.main()
