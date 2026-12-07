"""The Game Studio's Artist and Sound Designer (owner 2026-12-06: "for godot games are
sprites and graphics handled", then "all of it"; D307-D311).

Until then every game was drawn in shapes: the fox a red box, the acorns yellow
diamonds, "in a forest" a plain blue sky, and no sound at all.

  Sprites    the player, what is collected and the goal, each painted ALONE by Nemo's
             Artist on a plain ground and cut out (nemo/cutout.py), the largest piece
             kept. A cut-out that covers most of its picture is a scene, not a thing
             (the den, painted as a mound with a fox in it): it is not used, and the
             game draws its shape. Kept at most SPRITE_SIDE pixels.
  Backdrop   the idea's setting painted wide, softened (blurred, faded toward the
             game's sky colour) so the game reads in front of it.
  Ground     a painted texture for the platforms, made to tile.
  Sounds     jump, collect, goal and fall, made by CODE (no tool, no download).

Everything is optional: where the Artist, the model or the cut-out is missing, or a
painting fails, that piece is left out and said, and the game draws shapes and is
silent there. Godot loads it all at run time through Nemo's own autoload NemoArt
(ART_SCRIPT, no import step: Image.load_from_file, AudioStreamWAV.load_from_file;
tried in Godot 4.7.2, 2026-12-06).
"""
from __future__ import annotations

import json
import math
import re
import struct
import wave
from dataclasses import dataclass, field
from pathlib import Path

# "a sticker of ..., isolated on a plain white background" (2026-12-06): asked for "one acorn,
# alone, ... plain white background" SD-Turbo painted it on leaves 3 times in 4, and once
# cyan; as a sticker, 4 in 4 on white and brown. "natural colours", not "flat colours".
STYLE = "2D game sprite, cartoon style, bold outline, natural colours"
TRIES = 3                    # paintings of one sprite before a shape is drawn instead
BACK_STYLE = "2D game background, cartoon style, soft colours, wide landscape, no characters"
SPRITE_SIDE = 256            # the largest side kept of a sprite
BACKDROP = (1024, 576)       # painted; Godot covers the window with it
GROUND_SIDE = 48             # one tile of the platforms' texture
SOFTEN = 0.35                # the backdrop is faded this far toward the sky colour
BLUR = 1.5

# The setting an idea names -> what the backdrop shows, and the ground's material.
SETTINGS = {
    "forest": ("a forest, tall trees, a path, soft light", "earth and grass"),
    "woods": ("a wood, tall trees, a path, soft light", "earth and grass"),
    "jungle": ("a jungle, vines, big leaves, warm light", "mossy earth"),
    "meadow": ("a meadow, flowers, hills, a few trees", "earth and grass"),
    "garden": ("a garden, hedges, flowers, a fence", "earth and grass"),
    "beach": ("a beach, sea, sand, palm trees", "sand"),
    "sea": ("the sea, waves, distant islands", "wet rock"),
    "desert": ("a desert, dunes, cactus, far mountains", "sand"),
    "snow": ("snowy hills, pine trees, falling snow", "snow and ice"),
    "mountain": ("mountains, rocky peaks, clouds", "grey rock"),
    "mountains": ("mountains, rocky peaks, clouds", "grey rock"),
    "cave": ("a cave, rocks, crystals, dim light", "dark rock"),
    "caves": ("caves, rocks, crystals, dim light", "dark rock"),
    "castle": ("a castle, stone walls, towers, banners", "stone bricks"),
    "city": ("a city, buildings, windows, rooftops", "bricks"),
    "space": ("outer space, stars, planets, nebula", "metal plates"),
    "moon": ("the moon's surface, craters, the earth in the sky", "grey moon rock"),
    "underwater": ("under the sea, coral, seaweed, light rays", "sand and shells"),
    "swamp": ("a swamp, reeds, murky water, twisted trees", "mud"),
    "volcano": ("a volcano, lava, smoke, dark rocks", "black rock"),
}
DEFAULT_SETTING = {"day": ("green hills, a few trees, clouds", "earth and grass"),
                   "night": ("hills at night, stars, a moon", "dark stone")}

ROLES = ("player", "collect", "goal")
HEIGHTS = {"player": 52, "collect": 30, "goal": 96}   # drawn height in the game, px


class ArtError(RuntimeError):
    pass


def setting_of(idea: str) -> str:
    """The first SETTINGS word the idea names, or ""."""
    for word in SETTINGS:
        if re.search(rf"\b{word}\b", idea, re.I):
            return word
    return ""


def singular(words: str) -> str:
    """'acorns' -> 'acorn', 'berries' -> 'berry', 'glasses' kept as said."""
    w = words.strip()
    if re.search(r"ies$", w):
        return w[:-3] + "y"
    if re.search(r"(?<![sux])s$", w):
        return w[:-1]
    return w


def _clean(goal: str) -> str:
    return re.sub(r"^the\s+", "", goal.strip(), flags=re.I)


def sprite_prompts(player: str, collect: str = "", goal: str = "") -> dict[str, str]:
    """What the Artist paints for each sprite: the thing alone on white, facing right."""
    alone = "isolated on a plain white background, no shadow, nothing else"
    out = {"player": f"a sticker of {_a(player)}, side view facing right, full body, {alone}. "
                     f"{STYLE}"}
    if collect:
        out["collect"] = f"a sticker of one {singular(collect)}, {alone}. {STYLE}"
    if goal:
        out["goal"] = f"a sticker of {_a(_clean(goal))}, seen from the side, {alone}. {STYLE}"
    return out


def _a(thing: str) -> str:
    """'red fox' -> 'a red fox'; 'an owl', 'the den', 'a small hero' kept."""
    t = thing.strip()
    if re.match(r"(?:a|an|the|one|some)\s", t, re.I):
        return t
    return ("an " if t[:1].lower() in "aeiou" else "a ") + t


def backdrop_prompt(setting: str, back: str = "day") -> str:
    scene = SETTINGS.get(setting, DEFAULT_SETTING.get(back, DEFAULT_SETTING["day"]))[0]
    time_of = ", at night" if back == "night" and "night" not in scene else ""
    return f"{scene}{time_of}. {BACK_STYLE}"


def ground_prompt(setting: str, back: str = "day") -> str:
    stuff = SETTINGS.get(setting, DEFAULT_SETTING.get(back, DEFAULT_SETTING["day"]))[1]
    return f"{stuff} texture, seen from the side, flat, even, seamless, game tile, no objects"


# ------------------------------------------------------------------ painting
@dataclass
class Art:
    sprites: dict[str, list[int]] = field(default_factory=dict)   # role -> [w, h] kept
    backdrop: bool = False
    ground: bool = False
    sounds: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)

    def player_box(self, height: int = 44) -> list[int]:
        """The player's collision box: its sprite's shape, a little inside it."""
        size = self.sprites.get("player")
        if not size:
            return [32, height]
        w = round(height * size[0] / size[1] * 0.8)
        return [max(24, min(72, w)), height]


def _paint(cfg, out: Path, prompt: str, seed: int, size, say) -> None:
    from . import artist
    artist.paint(out, prompt, cfg, seed=seed, size=size, say=say, signed=False)


def make_sprite(cfg, role: str, prompt: str, folder: Path, seed: int, say=print) -> list[int]:
    """Paint, cut out, check and keep one sprite as <folder>/<role>.png; its size. A
    painting that is a scene, not one thing on white (cutout.a_thing), is painted again
    with the next seed, TRIES in all. Raises ArtError saying why none was kept."""
    from PIL import Image
    from . import cutout
    raw = folder / f"{role}.painted.png"
    piece = None
    for n in range(TRIES):
        try:
            _paint(cfg, raw, prompt, seed + 100 * n, (512, 512), say)
            cut = cutout.largest(cutout.cut(raw))
            if cutout.a_thing(raw, cut):
                piece = cut
                break
        except Exception as exc:          # ArtistError, CutoutError: said, not fatal
            raise ArtError(str(exc).split("\n")[0]) from None
        finally:
            raw.unlink(missing_ok=True)
    if piece is None:
        raise ArtError(f"painted {TRIES} times as a whole scene, never one thing to cut out")
    k = min(1.0, SPRITE_SIDE / max(piece.size))
    if k < 1.0:
        piece = piece.resize((max(1, round(piece.width * k)), max(1, round(piece.height * k))),
                             Image.Resampling.LANCZOS)
    piece.save(folder / f"{role}.png")
    return [piece.width, piece.height]


def make_backdrop(cfg, prompt: str, sky, folder: Path, seed: int, say=print) -> None:
    from PIL import Image, ImageEnhance, ImageFilter
    raw = folder / "backdrop.painted.png"
    _paint(cfg, raw, prompt, seed, BACKDROP, say)
    im = Image.open(raw).convert("RGB").filter(ImageFilter.GaussianBlur(BLUR))
    im = ImageEnhance.Color(im).enhance(0.8)
    tint = Image.new("RGB", im.size, tuple(round(c * 255) for c in sky))
    Image.blend(im, tint, SOFTEN).save(folder / "backdrop.png")
    raw.unlink(missing_ok=True)


def tileable(im):
    """A picture made to repeat without a hard seam: its middle cross-faded with
    itself moved by half (the edges then match the middle, which is whole)."""
    from PIL import Image, ImageChops
    w, h = im.size
    moved = ImageChops.offset(im, w // 2, h // 2)
    mask = Image.new("L", (w, h))
    px = mask.load()
    for y in range(h):
        for x in range(w):
            d = max(abs(x - w / 2) / (w / 2), abs(y - h / 2) / (h / 2))
            px[x, y] = round(255 * min(1.0, max(0.0, (d - 0.5) * 2)))
    return Image.composite(moved, im, mask)


def make_ground(cfg, prompt: str, folder: Path, seed: int, say=print) -> None:
    from PIL import Image
    raw = folder / "ground.painted.png"
    _paint(cfg, raw, prompt, seed, (512, 512), say)
    im = Image.open(raw).convert("RGB").resize((GROUND_SIDE * 2, GROUND_SIDE * 2),
                                               Image.Resampling.LANCZOS)
    tileable(im).resize((GROUND_SIDE, GROUND_SIDE), Image.Resampling.LANCZOS).save(
        folder / "ground.png")
    raw.unlink(missing_ok=True)


# ------------------------------------------------------------------ sounds, by code
RATE = 22050


def _tone(freqs, seconds: float, volume: float = 0.45, square: float = 0.3) -> list[float]:
    """A note sliding from freqs[0] to freqs[-1], a little square for a game's sound,
    with a quick start and a fading end."""
    n = int(RATE * seconds)
    out, phase = [], 0.0
    for i in range(n):
        t = i / max(1, n - 1)
        f = freqs[0] + (freqs[-1] - freqs[0]) * t
        phase += 2 * math.pi * f / RATE
        s = math.sin(phase)
        s = (1 - square) * s + square * (1.0 if s >= 0 else -1.0)
        env = min(1.0, i / (RATE * 0.005)) * (1 - t) ** 1.5
        out.append(volume * env * s)
    return out


SOUNDS = {
    "jump": lambda: _tone((330, 720), 0.16),
    "collect": lambda: _tone((880, 880), 0.07) + _tone((1320, 1320), 0.12),
    "goal": lambda: sum((_tone((f, f), 0.11) for f in (523, 659, 784, 1047)), []),
    "fall": lambda: _tone((600, 140), 0.45, square=0.15),
}


def write_wav(samples: list[float], out: Path) -> Path:
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, round(s * 32767))))
                               for s in samples))
    return out


def make_sounds(folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    for name, make in SOUNDS.items():
        write_wav(make(), folder / f"{name}.wav")
    return list(SOUNDS)


# ------------------------------------------------------------------ the whole job
def painting_ready(cfg) -> tuple[bool, str]:
    """Whether sprites can be painted and cut out here, and if not, why."""
    from . import artist, cutout
    try:
        artist.tools(cfg)
    except Exception as exc:
        return False, str(exc).split("\n")[0]
    if not cutout.available():
        return False, "the cut-out model is not installed (NemoDoc fetches it)"
    return True, ""


def make(cfg, where: Path, player: str, collect: str = "", goal: str = "",
         setting: str = "", back: str = "day", sky=(0.55, 0.78, 0.95), seed: int = 1,
         paint: bool = True, say=print) -> Art:
    """Every picture and sound for the game in <where>/sprites and <where>/sounds;
    what was made and what was not, said. Written to <where>/art.json."""
    art = Art()
    sprites = where / "sprites"
    sprites.mkdir(parents=True, exist_ok=True)
    art.sounds = make_sounds(where / "sounds")
    art.said.append("sounds: " + ", ".join(art.sounds) + " (made by code)")
    ok, why = painting_ready(cfg) if paint else (False, "not asked to paint")
    if not ok:
        art.said.append(f"no pictures: {why}; the game draws shapes")
    else:
        for n, (role, prompt) in enumerate(sprite_prompts(player, collect, goal).items()):
            try:
                art.sprites[role] = make_sprite(cfg, role, prompt, sprites, seed + n, say)
                art.said.append(f"{role}: painted and cut out")
            except ArtError as exc:
                art.said.append(f"{role}: not used ({exc}); a shape is drawn")
        try:
            make_backdrop(cfg, backdrop_prompt(setting, back), sky, sprites, seed + 10, say)
            art.backdrop = True
            art.said.append("backdrop: " + (setting or f"{back}, none named") + ", softened")
        except Exception as exc:
            art.said.append(f"backdrop: not painted ({str(exc).splitlines()[0]})")
        try:
            make_ground(cfg, ground_prompt(setting, back), sprites, seed + 11, say)
            art.ground = True
            art.said.append("ground: painted, made to tile")
        except Exception as exc:
            art.said.append(f"ground: not painted ({str(exc).splitlines()[0]})")
    (where / "art.json").write_text(json.dumps(art.__dict__, indent=1), encoding="utf-8")
    return art


def move(staged: Path, where: Path) -> None:
    """Art painted before the model was loaded (it needs the GPU the model takes),
    moved into the game's folder."""
    import shutil
    where.mkdir(parents=True, exist_ok=True)
    for name in ("sprites", "sounds", "art.json"):
        src = staged / name
        if src.exists():
            dest = where / name
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(src), str(dest))
    shutil.rmtree(staged, ignore_errors=True)


def load(where: Path) -> Art:
    try:
        d = json.loads((where / "art.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Art()
    return Art(**{k: d[k] for k in ("sprites", "backdrop", "ground", "sounds", "said") if k in d})


# Godot's side: an autoload every game has (project.godot names it). Loaded at run
# time, so no import step: a game written by code or by the model uses the same calls.
ART_SCRIPT = """# Written by Nemo's Game Studio: the pictures and sounds Nemo made for this game.
extends Node

var _textures = {}
var _sounds = {}


func texture(name):
	if _textures.has(name):
		return _textures[name]
	var path = ProjectSettings.globalize_path("res://sprites/%s.png" % name)
	var tex = null
	if FileAccess.file_exists(path):
		var img = Image.load_from_file(path)
		if img != null:
			tex = ImageTexture.create_from_image(img)
	_textures[name] = tex
	return tex


func sprite(name, height):
	var tex = texture(name)
	if tex == null:
		return null
	var s = Sprite2D.new()
	s.texture = tex
	var k = height / float(tex.get_height())
	s.scale = Vector2(k, k)
	return s


func backdrop(parent):
	var tex = texture("backdrop")
	if tex == null:
		return false
	var layer = CanvasLayer.new()
	layer.layer = -1
	var rect = TextureRect.new()
	rect.texture = tex
	rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	rect.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
	rect.set_anchors_preset(Control.PRESET_FULL_RECT)
	layer.add_child(rect)
	parent.add_child(layer)
	return true


func ground(w, h):
	var tex = texture("ground")
	if tex == null:
		return null
	var rect = TextureRect.new()
	rect.texture = tex
	rect.stretch_mode = TextureRect.STRETCH_TILE
	# Else the rect is never smaller than the tile (the platforms drew 48 px for 24).
	rect.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	rect.size = Vector2(w, h)
	return rect


func play(name):
	if not _sounds.has(name):
		var path = ProjectSettings.globalize_path("res://sounds/%s.wav" % name)
		_sounds[name] = AudioStreamWAV.load_from_file(path) if FileAccess.file_exists(path) else null
	if _sounds[name] == null:
		return
	var player = AudioStreamPlayer.new()
	player.stream = _sounds[name]
	add_child(player)
	player.finished.connect(player.queue_free)
	player.play()
"""
