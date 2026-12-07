"""The Artist's scissors (owner 2026-12-06: the anime's pictures were "jumbled
with one part the lighthouse having whiskers"): a character cut out of the
plain background it was painted on, so code can place it in a scene.

SD-Turbo paints in one to three steps and blends whatever one prompt names
into one thing: asked for a cat at a lighthouse it painted the cat's face in
the lantern; asked for a cat and a man it painted a cat in a coat and two
people. So each character is painted ALONE (its sheet), cut out here, placed
by code on the empty place, and only then is the whole picture painted over
lightly to make it one picture (nemo/anime.py).

The model is isnet-anime (SkyTNT/anime-segmentation, Apache-2.0), the file
rembg (MIT) publishes; it is run with onnxruntime directly, as rembg runs it
(its normalisation: mean 0.485/0.456/0.406, std 1, 1024 square; the output
stretched to 0..1), without rembg's own dependencies. On the CPU: a second or
two a picture here.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

MODEL = "isnet-anime.onnx"
# rembg's release v0.0.0; rembg pins md5 6f184e756bb3bd901c8849220a83e38e, which this
# file matched (2026-12-06); the sha256 is of that file.
SOURCE = ("https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx",
          "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99", 176069933)
SIDE = 1024
MEAN = (0.485, 0.456, 0.406)
SOLID = 0.5            # a pixel at least this sure is the character's


class CutoutError(RuntimeError):
    """Why nothing was cut out, and what to do."""


def homes() -> list[Path]:
    return [Path(sys.prefix).parent / "models" / "cutout",
            Path("C:/Nemo/models/cutout"), Path("/opt/nemo/cutout")]


def model_path() -> Path | None:
    if os.environ.get("NEMO_CUTOUT", "") == "off":
        return None
    return next((h / MODEL for h in homes() if (h / MODEL).is_file()), None)


def available() -> bool:
    import importlib.util
    if importlib.util.find_spec("onnxruntime") is None:
        return False
    return model_path() is not None


_session = None


def _run(rgb):
    """The model's mask for an RGB PIL image, 0..1 at SIDE square."""
    global _session
    import numpy as np
    from PIL import Image
    if _session is None:
        path = model_path()
        if path is None:
            raise CutoutError("the cut-out model is not installed (isnet-anime.onnx in "
                              + " or ".join(str(h) for h in homes()) + ")")
        try:
            import onnxruntime as ort
        except ImportError:
            raise CutoutError("onnxruntime is not installed") from None
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        _session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    im = rgb.convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS)
    px = np.asarray(im)
    top = max(int(px.max()), 1)
    x = np.empty((1, 3, SIDE, SIDE), dtype=np.float32)
    for c in range(3):
        x[0, c] = px[:, :, c].astype(np.float32) / top - MEAN[c]
    out = _session.run(None, {_session.get_inputs()[0].name: x})[0][0, 0]
    lo, hi = float(out.min()), float(out.max())
    return (out - lo) / (hi - lo) if hi > lo else out * 0


def mask(picture: Path):
    """The character's mask, an 'L' image the picture's size (255 = theirs)."""
    import numpy as np
    from PIL import Image
    im = Image.open(picture)
    m = _run(im)
    return Image.fromarray((np.clip(m, 0, 1) * 255).astype("uint8"), "L").resize(
        im.size, Image.Resampling.LANCZOS)


def largest(rgba):
    """Only the largest piece of a cut-out (a lamp painted beside a figure is not it)."""
    try:
        import numpy as np
        from scipy import ndimage
    except ImportError:
        return rgba
    from PIL import Image
    a = np.asarray(rgba)
    solid = a[:, :, 3] > 128
    lab, n = ndimage.label(solid)
    if n < 2:
        return rgba
    keep = 1 + int(np.argmax(ndimage.sum(solid, lab, range(1, n + 1))))
    b = a.copy()
    b[:, :, 3] = np.where(lab == keep, b[:, :, 3], 0)
    im = Image.fromarray(b, "RGBA")
    return im.crop(im.getbbox())


EDGE_BAND = 0.06       # of the picture's side: the ring round its edge that is looked at
PLAIN = 0.8            # at least this share of that ring light and grey = a plain ground
LEAST_PIECE = 0.03     # a cut-out smaller than this share of its picture is a scrap


def plain_edge(picture) -> float:
    """The share of the picture's edge ring that is light and grey: its plain ground.
    Measured 2026-12-06 on SD-Turbo's paintings asked for one thing on white: foxes
    and acorns on white 0.89-1.00; the same acorn on scattered leaves 0.28-0.70; a fox
    den, painted every time as a whole scene, 0.00-0.05."""
    from PIL import Image
    im = Image.open(picture).convert("HSV")
    w, h = im.size
    b = max(2, round(min(w, h) * EDGE_BAND))
    px = im.load()
    n = ok = 0
    for y in range(h):
        for x in range(w):
            if b <= x < w - b and b <= y < h - b:
                continue
            _, s, v = px[x, y]
            n += 1
            ok += v >= 185 and s <= 60
    return ok / n if n else 0.0


def a_thing(picture, piece) -> bool:
    """Whether a cut-out is one thing that stood on a plain ground: the picture's edge is
    plain (else it was painted as a scene: what is cut from it is a scrap of it), and the
    piece is no scrap. A size limit was tried first and was wrong both ways: a big fox
    filled 0.73 of its picture, and scraps of a den scene passed."""
    from PIL import Image
    w, h = Image.open(picture).size
    return plain_edge(picture) >= PLAIN and piece.width * piece.height >= LEAST_PIECE * w * h


def cut(picture: Path, out: Path | None = None):
    """The character alone: RGBA, trimmed to them. Raises CutoutError if the
    model found no one (nothing at least SOLID sure)."""
    from PIL import Image
    im = Image.open(picture).convert("RGB")
    m = mask(picture)
    box = m.point(lambda v: 255 if v >= SOLID * 255 else 0).getbbox()
    if box is None:
        raise CutoutError(f"no one was found to cut out of {Path(picture).name}")
    rgba = im.copy()
    rgba.putalpha(m)
    rgba = rgba.crop(box)
    if out is not None:
        rgba.save(out)
    return rgba
