"""D313: the image's builds run one compile job per 2 GB free, not one per core.

build-iso.sh in WSL (12 cores, 8 GB) had sd-cli's compiler killed for memory
with -j "$(nproc)". Every build script now takes JOBS from MemAvailable,
never above the cores, never below one, and NEMO_JOBS set by hand wins.
"""
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import _sandbox; _sandbox.activate()   # D112: before any nemo import

APP = Path(__file__).resolve().parents[1]
SCRIPTS = ["install/linux/build-ace.sh", "install/linux/build-llama.sh",
           "install/linux/build-pcsx.sh", "install/linux/build-sd.sh",
           "install/live-build/build-iso.sh"]


def text(rel):
    return (APP / rel).read_text(encoding="utf-8")


class TestJobs(unittest.TestCase):
    def test_no_build_uses_every_core(self):
        for rel in SCRIPTS:
            with self.subTest(rel):
                self.assertNotRegex(text(rel), r"-j\s*\"?\$\(nproc\)")

    def test_each_takes_jobs_from_memory(self):
        for rel in SCRIPTS:
            with self.subTest(rel):
                s = text(rel)
                self.assertRegex(s, r'(?m)^JOBS="\$\{NEMO_JOBS:-\$\(awk .*MemAvailable')
                self.assertIn('-j "$JOBS"', s)
                # Defined before it is used.
                self.assertLess(s.index("JOBS="), s.index('-j "$JOBS"'))

    def test_the_line_is_the_same_everywhere(self):
        lines = {re.search(r'(?m)^JOBS=.*$', text(rel)).group(0) for rel in SCRIPTS}
        self.assertEqual(len(lines), 1)

    @unittest.skipUnless(shutil.which("bash") and shutil.which("awk"), "no bash here")
    def test_the_sum(self):
        line = re.search(r'(?m)^JOBS=.*$', text(SCRIPTS[0])).group(0)

        def run(meminfo_kb, cores, want=""):
            script = (line.replace("/proc/meminfo", "-").replace('"$(nproc)"', str(cores))
                      + "\necho $JOBS")
            env = None if not want else dict(os.environ, NEMO_JOBS=want)
            # The full path: on Windows a bare "bash" is System32's, which is WSL.
            out = subprocess.run([shutil.which("bash"), "-c", script], input="MemAvailable: %d kB\n" % meminfo_kb,
                                 capture_output=True, text=True, encoding="utf-8", env=env)
            return out.stdout.strip()

        self.assertEqual(run(7_500_000, 12), "3")      # WSL's 8 GB: 3, not 12
        self.assertEqual(run(64_000_000, 12), "12")    # never above the cores
        self.assertEqual(run(1_000_000, 2), "1")       # never below one
        self.assertEqual(run(7_500_000, 12, "5"), "5")  # NEMO_JOBS wins


if __name__ == "__main__":
    unittest.main()
