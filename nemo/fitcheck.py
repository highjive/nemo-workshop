"""The Workshop's Fitter: every part fits the enclosure CadQuery made
(owner, 2026-11-29: "add the interference check", after a trial).

SolidCraft (github.com/tangency-labs/solidcraft, MIT OR Apache-2.0) imports
housing.step, the file the enclosure script wrote (not a copy of the
geometry), places each part as a box where layout.json put it, and its
inspect.interference intersects every pair exactly. A part that cuts into a
wall, a rim, a notch's edge or another part is a FAIL that names both and
says how much and where. Touching is not overlapping: every part rests on
the floor.

It is a second, independent check. The layout's own faults() reads numbers;
this reads the solid that will be printed. In the trial (desk-weather-3) it
found an ESP32 board moved 2 mm into its rim as 43.2 mm3, exactly the rim's
1.2 x 18 x 2 mm, and the real layout clear, every pair checked, in 19 ms;
the same under QEMU as a Sandy Bridge without AVX.

Optional, like CADCraft's drawings: where solidcraft-cli is not installed
check() returns None and the step says NOT_INSTALLED as a note, not a check
that could not run, which every guide would list as an open question (D153,
D206). Nothing here asks the model.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from .checks.deterministic import FAIL, PASS, SKIP, Result
from .enclosure import Placed

VERSION = "0.51.2"
# Pinned like every tool: GitHub's own sha256 for each asset (2026-11-29),
# which the release's SHA256SUMS.txt repeats. NemoDoc.ps1 and build-iso.sh
# carry the same; a test holds them together. The command-line build only
# (no window): 94 MB zipped on Windows, 101 MB on Linux.
SOURCES = {
    "windows": ("solidcraft-cli-0.51.2-windows-x64.zip", 94174087,
                "2659d280d1903ec72fc5e9279e5e95b6d77b74e83cedca615eeb789ce54770d1"),
    "linux": ("solidcraft-cli-0.51.2-linux-x86_64.tar.gz", 100998895,
              "20fd6fa8cffbbfbeded6e50c8bba109f34be91ef3d8621b71b8e6a20f9da7e22"),
}
URL = "https://github.com/tangency-labs/solidcraft/releases/download/v{v}/{name}"
HOME_WIN = Path(r"C:\Nemo\tools\solidcraft")
HOME_LINUX = Path("/opt/nemo/solidcraft")
NAME = "parts_fit"
MIN_OVERLAP = 0.01        # mm3: SolidCraft's own line between contact and overlap
TIMEOUT_S = 600           # the AH531 is far slower than the desktop's 0.3 s
NOT_INSTALLED = ("Parts not checked against the housing: SolidCraft (solidcraft-cli) is not "
                 "installed here. NemoDoc installs it (-SkipFitCheck leaves it out).")


def cli() -> Path | None:
    """solidcraft-cli, where NemoDoc (Windows) or build-iso (NemoIso) puts it, or on the PATH."""
    from .platform_probe import find_tool
    if os.environ.get("NEMO_SOLIDCRAFT", "").lower() == "off":    # the test sandbox
        return None
    for p in (HOME_WIN / "solidcraft-cli.exe", HOME_LINUX / "solidcraft-cli"):
        if p.is_file():
            return p
    hit = find_tool("solidcraft-cli")
    return Path(hit) if hit else None


def script(step: Path, placed: list[Placed], wall: float) -> list[dict]:
    """SolidCraft's commands: the housing as CadQuery wrote it, each part
    as a box at its place (corner wall + x, wall + y, on the floor at z =
    wall, as cadquery_script puts its rims), then the check."""
    steps = [{"command": "file.insert_step", "params": {"path": str(Path(step).resolve()),
                                                        "flatten": True}}]
    for a in placed:
        steps.append({"command": "solid.box", "params": {
            "length": a.dx, "width": a.dy, "height": a.dz,
            "corner": [round(wall + a.x, 6), round(wall + a.y, 6), round(wall, 6)],
            "operation": "new", "body_name": a.ref}})
    steps.append({"command": "inspect.interference", "params": {}})
    return steps


def judge(results: list, refs: set[str]) -> Result:
    """What the run's --results say: PASS, or FAIL naming each overlap.
    A pair SolidCraft could not check is a FAIL too: not checked is not clear."""
    if not results or not isinstance(results, list):
        return Result(NAME, FAIL, "SolidCraft gave no results")
    housing = set()
    first = results[0] if isinstance(results[0], dict) else {}
    housing.update(first.get("created_bodies") or first.get("bodies") or [])
    check = results[-1] if isinstance(results[-1], dict) else {}
    if "interferences" not in check:
        return Result(NAME, FAIL, "SolidCraft's interference check gave no answer")

    def who(name: str) -> str:
        return "the housing" if name in housing else name

    found = []
    for i in check.get("interferences", []):
        vol = float(i.get("volume_mm3", 0.0))
        if vol < MIN_OVERLAP:
            continue
        a, b = who(i.get("a", "?")), who(i.get("b", "?"))
        if b in refs and a not in refs:
            a, b = b, a
        c = i.get("center") or [0, 0, 0]
        found.append(f"{a} cuts {vol:.1f} mm3 into {b} near "
                     f"({c[0]:.1f}, {c[1]:.1f}, {c[2]:.1f}) mm")
    unchecked = [f"{who(u.get('a', '?'))} and {who(u.get('b') or '-')}: {u.get('reason', '')}"
                 for u in check.get("unchecked", [])]
    if found or unchecked:
        return Result(NAME, FAIL, "; ".join(found + [f"not checked: {u}" for u in unchecked]))
    n = check.get("checked", len(refs) + 1)
    return Result(NAME, PASS, f"every part fits the housing as printed: no overlap among "
                              f"{n} bodies (SolidCraft {VERSION})")


def check(step: Path, layout: Path, parts, wall: float, exe: Path | None = None,
          run=subprocess.run) -> Result | None:
    """The Fitter's check of one enclosure, or None where SolidCraft is not
    installed (a note, NOT_INSTALLED). Its script and SolidCraft's answer are
    kept beside the housing (fit-check.json, fit-result.json)."""
    from .enclosure import EnclosureError, placed_from
    exe = exe if exe is not None else cli()
    if exe is None:
        return None
    step, layout = Path(step), Path(layout)
    if not step.is_file():
        return Result(NAME, SKIP, "not checked: there is no housing.step")
    if not layout.is_file():
        return Result(NAME, SKIP, "not checked: no layout.json (the parts' places are not known)")
    try:
        placed = placed_from(json.loads(layout.read_text(encoding="utf-8", errors="replace")), parts)
    except (ValueError, EnclosureError) as exc:
        return Result(NAME, SKIP, f"not checked: the layout cannot be read ({exc})")
    if not placed:
        return Result(NAME, PASS, "no parts take up floor: nothing to fit")
    here = step.parent
    commands = here / "fit-check.json"
    answer = here / "fit-result.json"
    commands.write_text(json.dumps(script(step, placed, wall), indent=1), encoding="utf-8")
    answer.unlink(missing_ok=True)
    try:
        proc = run([str(exe), "run", str(commands), "--results", "--quiet",
                    "--json-out", str(answer)], capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=str(here))
    except subprocess.TimeoutExpired:
        return Result(NAME, FAIL, f"SolidCraft did not finish within {TIMEOUT_S} s")
    except OSError as exc:
        return Result(NAME, SKIP, f"not checked: SolidCraft would not start ({exc})")
    if proc.returncode != 0 or not answer.is_file():
        tail = " ".join(((proc.stderr or "") + (proc.stdout or "")).split())[-240:]
        return Result(NAME, FAIL, f"SolidCraft stopped (exit {proc.returncode})"
                                  + (f": {tail}" if tail else ""))
    try:
        results = json.loads(answer.read_text(encoding="utf-8"))
    except ValueError:
        return Result(NAME, FAIL, "SolidCraft's answer could not be read")
    return judge(results, {a.ref for a in placed})
