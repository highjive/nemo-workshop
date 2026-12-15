"""The Art Studio's Renderer: a model's picture made in Blender (owner, 2026-12-15).

He asked whether Blender MCP would help Nemo. It would not: it lets a large chat model
write and run Python inside Blender, and its asset and generation tools are online and
mostly keyed. What could help, he said to add: Blender ITSELF, run headless by Nemo's own
code. Nemo's script (nemo/data/blender/render.py) imports the model's STL, sets one camera,
two lights, a floor and the filament's colour, and renders with Cycles on the CPU. No
language model, no network, no MCP.

Optional, like the Fitter: where Blender is not installed the model is as it was, and
Nemo says so. Nemo does not download Blender. Found: paths.blender, PATH, then
C:/Program Files/Blender Foundation/Blender */blender.exe (newest) or /opt/nemo/blender.

The picture is checked before it is kept: the right size, and the filament's colour on
enough of it (an empty or blank render, as the first trial's was, is refused).

Measured on the desktop (i5-12400F, Blender 4.2.0, 2 threads, 640 x 640, 32 samples):
15-18 s a picture. NOT run on the AH531 or on NemoIso.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "data" / "blender" / "render.py"
SIZE = 640
SAMPLES = 32
TIMEOUT_S = 900
COLOUR = (0.80, 0.30, 0.06)        # an orange filament, in Blender's linear colour
PICTURE = "model-render.png"
SHARE = 0.01                       # at least 1 % of the picture must be the model
NOT_INSTALLED = ("Blender is not installed, so there is no rendered picture: Nemo's own "
                 "drawing (model-iso.png) is the model's picture. Install Blender from "
                 "blender.org to have one; Nemo finds it by itself.")


@dataclass
class Rendered:
    ok: bool
    png: Path | None
    seconds: float
    said: str


def find(cfg=None) -> str | None:
    """Blender's program, or None. NEMO_BLENDER=off hides it (the test sandbox)."""
    if os.environ.get("NEMO_BLENDER", "").lower() == "off":
        return None
    from .platform_probe import find_tool
    given = cfg.get("paths.blender", None) if cfg is not None else None
    return find_tool("blender", given or None)


def threads() -> int:
    """All of a small CPU's threads, half of a big one's (as the Composer)."""
    n = os.cpu_count() or 1
    return n if n <= 4 else n // 2


def command(blender: str, stl: Path, png: Path, size: int = SIZE, samples: int = SAMPLES,
            colour=COLOUR, n: int | None = None) -> list[str]:
    return [blender, "-b", "--factory-startup", "-t", str(n or threads()), "--python", str(SCRIPT),
            "--", str(stl), str(png), str(int(size)), str(int(samples)),
            ",".join(f"{c:g}" for c in colour)]


def is_model(r: int, g: int, b: int) -> bool:
    """A pixel of the filament: orange, well apart from the grey floor and the pale sky."""
    return r > 90 and r - b > 60 and r - g > 25


def check(png: Path, size: int = SIZE) -> str:
    """'' when the picture is fit to keep, else what is wrong with it."""
    try:
        from PIL import Image
    except ImportError:
        return "Pillow is not installed, so the picture could not be checked"
    try:
        with Image.open(png) as im:
            if im.size != (size, size):
                return f"it is {im.size[0]} x {im.size[1]}, not {size} x {size}"
            small = im.convert("RGB").resize((160, 160))
    except OSError as exc:
        return f"it could not be read ({exc})"
    raw = small.tobytes()
    pixels = len(raw) // 3
    share = sum(1 for i in range(0, len(raw), 3) if is_model(raw[i], raw[i + 1], raw[i + 2])) / pixels
    if share < SHARE:
        return (f"the model is not in it (its colour on {share:.1%} of the picture, "
                f"under {SHARE:.0%})")
    return ""


def render(stl: Path, png: Path, cfg=None, size: int = SIZE, samples: int = SAMPLES) -> Rendered:
    """Render `stl` into `png`. A picture that fails its check is deleted, never kept."""
    blender = find(cfg)
    if not blender:
        return Rendered(False, None, 0.0, NOT_INSTALLED)
    stl, png = Path(stl), Path(png)
    if not stl.is_file():
        return Rendered(False, None, 0.0, f"there is no model file at {stl}")
    work = png.with_name(png.stem + ".new.png")
    work.unlink(missing_ok=True)
    start = time.monotonic()
    try:
        p = subprocess.run(command(blender, stl, work, size, samples), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        work.unlink(missing_ok=True)
        return Rendered(False, None, TIMEOUT_S, f"Blender took over {TIMEOUT_S} s and was stopped")
    except OSError as exc:
        return Rendered(False, None, 0.0, f"Blender could not be started ({exc})")
    took = time.monotonic() - start
    said = re.search(r"NEMO RENDER .*", p.stdout or "")
    if p.returncode != 0 or not said or not work.is_file():
        work.unlink(missing_ok=True)
        tail = [ln for ln in (p.stdout + p.stderr).splitlines() if "rror" in ln][-3:]
        return Rendered(False, None, took, f"Blender did not make the picture (exit {p.returncode})"
                        + (": " + " / ".join(tail) if tail else ""))
    fault = check(work, size)
    if fault:
        work.unlink(missing_ok=True)
        return Rendered(False, None, took, f"the picture was not kept: {fault}")
    os.replace(work, png)
    return Rendered(True, png, took, f"rendered in Blender in {took:.0f} s ({size} x {size}, "
                                     f"{samples} samples, {threads()} threads)")


def render_model(cfg, name: str) -> Rendered:
    """The Art Studio model `name`: its model.stl rendered to model-render.png beside it."""
    from . import modelkit
    out = modelkit.folder(cfg, name)
    return render(out / "model.stl", out / PICTURE, cfg)
