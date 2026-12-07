"""Sound effects made by code: the Audio department's Sound Engineer (owner 2026-12-06,
"look at improving their skills": there was no sound-effect making). Each effect is a
recipe of tones and shaped noise (the Game Studio's own synth, nemo/gameart.py), so the
same name gives the same file every time; nothing is downloaded and no model is asked.
They go to <storeroom>/audio/effects as 22,050 Hz mono WAV: a rate a DFPlayer plays, so
the Sound Engineer can put them on a card.

`nemo audio effects` lists them; `nemo audio effect <name> [pitch=<x>] [length=<x>]
[as=<file name>]` makes one."""
from __future__ import annotations

import random
from pathlib import Path

from .gameart import RATE, _tone, write_wav

PITCH = (0.5, 2.0)        # how far an effect may be moved up or down (a choice)
LENGTH = (0.25, 4.0)      # how far it may be stretched


def _noise(seconds: float, bright=(0.9, 0.9), volume: float = 0.5, attack: float = 0.005,
           fade: float = 1.5, seed: int = 7) -> list[float]:
    """Noise through a one-pole filter whose brightness slides from bright[0] to
    bright[1] (0 = dull, 1 = hiss); seeded, so it is the same each time."""
    rnd = random.Random(seed)
    n = int(RATE * seconds)
    out, y = [], 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        a = bright[0] + (bright[1] - bright[0]) * t
        y += a * (rnd.uniform(-1, 1) - y)
        env = min(1.0, i / max(1, RATE * attack)) * (1 - t) ** fade
        out.append(volume * env * y)
    return out


def _rest(seconds: float) -> list[float]:
    return [0.0] * int(RATE * seconds)


def _mix(*parts: list[float]) -> list[float]:
    n = max(len(p) for p in parts)
    return [sum(p[i] for p in parts if i < len(p)) for i in range(n)]


def _pure(f1, f2, seconds, volume=0.4):
    return _tone((f1, f2), seconds, volume=volume, square=0.0)


# name -> (what it is, recipe(pitch, length) -> samples)
EFFECTS: dict[str, tuple[str, object]] = {
    "beep": ("a short plain beep",
             lambda p, l: _pure(1000 * p, 1000 * p, 0.15 * l)),
    "chime": ("two notes going up, for something done",
              lambda p, l: _pure(784 * p, 784 * p, 0.25 * l) + _pure(1175 * p, 1175 * p, 0.45 * l)),
    "doorbell": ("ding-dong",
                 lambda p, l: _pure(659 * p, 659 * p, 0.45 * l) + _pure(523 * p, 523 * p, 0.7 * l)),
    "alarm": ("a two-tone alarm, four times",
              lambda p, l: sum((_tone((880 * p, 880 * p), 0.22 * l, square=0.6)
                                + _tone((660 * p, 660 * p), 0.22 * l, square=0.6)
                                for _ in range(4)), [])),
    "error": ("a low buzz, for something wrong",
              lambda p, l: _tone((180 * p, 150 * p), 0.4 * l, square=0.8)),
    "notify": ("a soft rising blip",
               lambda p, l: _pure(600 * p, 1200 * p, 0.18 * l)),
    "click": ("a short click",
              lambda p, l: _noise(0.02 * l, (0.9, 0.5), volume=0.7, attack=0.0005, fade=3)),
    "tick": ("a clock's tick",
             lambda p, l: _pure(2400 * p, 1800 * p, 0.03 * l, volume=0.5)),
    "whoosh": ("air rushing past",
               lambda p, l: _noise(0.7 * l, (0.05 * p, 0.6 * p), volume=0.8, attack=0.25, fade=1.2)),
    "explosion": ("a deep boom fading out",
                  lambda p, l: _mix(_noise(1.4 * l, (0.25 * p, 0.02 * p), volume=1.0, fade=2.5),
                                    _pure(70 * p, 40 * p, 0.8 * l, volume=0.5))),
    "rain": ("steady rain",
             lambda p, l: _noise(4.0 * l, (0.55 * p, 0.55 * p), volume=0.35, attack=0.4, fade=0.15)),
    "coin": ("a bright coin",
             lambda p, l: _tone((988 * p, 988 * p), 0.07 * l) + _tone((1319 * p, 1319 * p), 0.3 * l)),
    "jump": ("a springy jump", lambda p, l: _tone((330 * p, 720 * p), 0.16 * l)),
    "fall": ("a long falling slide", lambda p, l: _tone((600 * p, 140 * p), 0.45 * l, square=0.15)),
    "success": ("four notes up, for a win",
                lambda p, l: sum((_tone((f * p, f * p), 0.11 * l) for f in (523, 659, 784, 1047)), [])),
    "fail": ("three notes down, for a loss",
             lambda p, l: sum((_tone((f * p, f * p), 0.2 * l, square=0.5) for f in (392, 330, 262)), [])),
    "heartbeat": ("two thumps",
                  lambda p, l: _pure(60 * p, 45 * p, 0.12 * l, volume=0.8) + _rest(0.08 * l)
                  + _pure(55 * p, 40 * p, 0.15 * l, volume=0.6) + _rest(0.5 * l)),
}


class EffectError(ValueError):
    pass


def folder(cfg) -> Path:
    from . import audio
    return audio.shelf(cfg, "effects")


def samples(name: str, pitch: float = 1.0, length: float = 1.0) -> list[float]:
    if name not in EFFECTS:
        raise EffectError(f"no effect called {name!r}; they are {', '.join(EFFECTS)}")
    for what, v, (lo, hi) in (("pitch", pitch, PITCH), ("length", length, LENGTH)):
        if not lo <= v <= hi:
            raise EffectError(f"{what} {v:g} is outside {lo:g} to {hi:g}")
    out = EFFECTS[name][1](pitch, length)
    mean = sum(out) / max(1, len(out))
    out = [s - mean for s in out]                     # no offset to thump the speaker
    peak = max((abs(s) for s in out), default=0.0)
    if peak > 0.98:                                   # never clipped
        out = [s * 0.98 / peak for s in out]
    return out


def make(cfg, name: str, pitch: float = 1.0, length: float = 1.0, as_name: str = "") -> Path:
    """Write one effect to the effects shelf; its path. An existing file of that name is
    replaced only when it was made from the same name (it would come out the same)."""
    stem = _safe(as_name) or (name if (pitch, length) == (1.0, 1.0)
                              else f"{name}-p{pitch:g}-l{length:g}")
    out = folder(cfg) / f"{stem}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    return write_wav(samples(name, pitch, length), out)


def _safe(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_ " else "" for c in name).strip()
    return keep.replace(" ", "-")[:60]


def seconds(path: Path) -> float:
    import wave
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def listing() -> list[str]:
    return [f"{n:<10} {what}" for n, (what, _) in EFFECTS.items()]


def dc_free(out: list[float]) -> bool:
    """Whether an effect sits about zero (no offset to thump the speaker)."""
    return abs(sum(out) / max(1, len(out))) < 0.01 if out else True

