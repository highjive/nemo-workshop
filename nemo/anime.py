"""The Anime Studio: a scene or a short from a plan you write and approve
(owner, 2026-11-24: "add it to Nemo", local, of makevoid's Make an Anime).

makevoid's claude-make-an-anime (MIT, github.com/makevoid/claude-make-an-anime)
makes anime through paid cloud models. This is its method with Nemo's own
tools, offline and free; nothing of its code is used:

  one plan, approved     anime.yml: a style bible, a cast (a look and a voice
                         each), places (a look each), and shots (a place, who
                         is in it, what the picture shows, a camera move, the
                         lines). check() reads it in code and says what
                         making it will paint and roughly how long; nothing
                         is painted until it passes.
  sheets first           each place is painted once with no one in it, and
                         every shot there is painted from it, so the room
                         stays the room; each character has a portrait sheet
                         to check their look by.
  voices first           every line is spoken, and its length decides how
                         long its shot runs ("never cut a line short").
                         One voice per character: Nemo's voice moved in
                         pitch and pace by ffmpeg, so it is the same on
                         Windows (one or two voices installed) and NemoIso.
  shots                  a keyframe painted from the place's sheet and the
                         characters' looks, then a camera move (push in,
                         pull out, pan, tilt, or still) and the lines, in
                         time; subtitles beside the film.
  the score              a Music Room track if the plan names one, ducked
                         under the voices.
  one thing at a time    everything is a file with a note of what made it;
                         what is unchanged is not made again, and a retake
                         (make --retake <shot>) paints with a new seed and
                         keeps the old one in rejected/.

What it is not: animation. Each shot is one painted frame that the camera
moves over, as in limited-animation stills. The Animator (OpenToonz) is
for drawing frames by hand. Nothing here asks the language model.
"""
from __future__ import annotations

import array
import difflib
import json
import re
import shutil
import time
import wave
import zlib
from dataclasses import dataclass, field
from pathlib import Path

CAMERA = ("still", "push-in", "pull-out", "pan-left", "pan-right", "tilt-up", "tilt-down")
DEFAULT_STYLE = ("anime film still, clean lineart, soft cel shading, "
                 "hand-painted background, cinematic light, no text")
NARRATOR = "narrator"          # a line spoken by Nemo's own voice, unmoved
RATE = 44100                   # every line and every shot's sound
AIR = 0.5                      # seconds before a shot's first line and after its last
GAP = 0.35                     # between two lines in a shot
MIN_SHOT = 2.0
DEFAULT_SHOT = 3.0             # a shot with no lines and no seconds given
PITCH = (-8, 8)                # semitones a character's voice may move
SPEED = (0.75, 1.35)
SHEET = (512, 512)             # SD-Turbo's own size: a place and a portrait
# A shot is painted from its place's sheet. Tried on the desktop, 2026-11-24, The
# Clockmaker (one workshop, three shots with people, five seeds each): at 896 x 512 the
# painter put the same person in twice in 5 of 6, at 768 x 448 in about 6 of 15, at
# 640 x 384 in 3 of 15, at 704 x 384 in none of 15. With 3 steps, strength picks how
# many run: 0.62 ran one (the room exactly, but no people and the sheet's framing),
# 0.72, 0.80 and 0.88 two, all alike (the people, close-ups that are close, the room's
# look kept but not its exact layout). A shot may ask for its own (strength:).
FRAME = (704, 384)
STRENGTH = 0.72
HOLD_ROOM = 0.62
STEPS = 3
# D305 (owner 2026-12-06: "images are jumbled with one part the lighthouse having
# wiskers"): SD-Turbo blends what one prompt names into one thing. Where the cast
# is in a shot, each one is painted ALONE (a figure sheet), cut out (nemo/cutout.py),
# placed by code on the empty place, and the whole is painted over lightly. Chosen
# by eye on the lighthouse (2026-12-06, new engine): 0.3/3 steps left the paste-up
# as it was; 0.45-0.6/3 one picture but the cat lost its black fur; 0.5/4 turned
# the lighthouse into a man; 0.4/6 one picture, layout kept.
BLEND = 0.40
BLEND_STEPS = 6
FIGURE_HEIGHT = 0.78          # of the frame: a person, feet near the foot
CREATURE_HEIGHT = 0.36        # a cat, a dog, an owl (CREATURES)
FEET_AT = 0.95
STRENGTHS = (0.3, 0.95)
SECONDS_A_PICTURE = 680        # the AH531, a 512 x 512 painting (nemo/artist.py)
PROMPT_WORDS = 60              # past about this, SD-Turbo's reader (77 tokens) cuts it


class AnimeError(RuntimeError):
    pass


@dataclass
class Character:
    id: str
    name: str
    look: str = ""
    pitch: float = 0.0          # semitones up (+) or down (-)
    speed: float = 1.0          # 1.2 = a fifth faster
    speaker: str = ""           # a Kokoro voice of its own (neural_voice.CAST_VOICES); "" = Nemo's, pitched
    guessed: bool = False       # the story did not say he or she: the speaker is a guess


@dataclass
class Place:
    id: str
    look: str = ""


@dataclass
class Line:
    who: str
    say: str


@dataclass
class Shot:
    name: str
    place: str = ""
    who: list[str] = field(default_factory=list)
    picture: str = ""           # what the keyframe shows
    camera: str = "still"
    seconds: float = 0.0        # at least this long; the lines may make it longer
    lines: list[Line] = field(default_factory=list)
    image: str = ""             # a picture of your own instead of a painted one
    strength: float = 0.0       # 0: STRENGTH; HOLD_ROOM keeps the place's sheet exactly


@dataclass
class Plan:
    title: str
    style: str = DEFAULT_STYLE
    cast: dict[str, Character] = field(default_factory=dict)
    places: dict[str, Place] = field(default_factory=dict)
    shots: list[Shot] = field(default_factory=list)
    music: str = ""             # a Music Room track (name or file), ducked under the voices
    draft: bool = False         # made from a story by code: read it before making it


@dataclass
class Made:
    film: Path
    seconds: float
    subtitles: Path | None = None
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- the plan
def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:40]


def studio(cfg, title: str) -> Path:
    from .filmstudio import studio as film_studio
    return film_studio(cfg, "anime") / (_slug(title) or "anime")


def plan_file(cfg, title: str) -> Path:
    return studio(cfg, title) / "anime.yml"


def find(cfg, title: str) -> Path | None:
    """The plan file for `title`, as typed or with or without a leading "The"
    (the ask box drops one): None if there is none."""
    want = _slug(re.sub(r"^\s*the\s+", "", title, flags=re.I))
    exact = plan_file(cfg, title)
    if exact.is_file():
        return exact
    for d in projects(cfg):
        if re.sub(r"^the-", "", d.name) == want:
            return d / "anime.yml"
    return None


def projects(cfg) -> list[Path]:
    root = studio(cfg, "x").parent
    return sorted(p.parent for p in root.glob("*/anime.yml")) if root.is_dir() else []


def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse(d: dict) -> Plan:
    """A plan from anime.yml's data. Only shape is fixed here; check() judges it."""
    if not isinstance(d, dict):
        raise AnimeError("anime.yml is not a plan (it should be title:, cast:, places:, shots:)")
    cast = {}
    for cid, c in (d.get("cast") or {}).items():
        c = c or {}
        voice = c.get("voice") or {}
        cast[str(cid)] = Character(str(cid), str(c.get("name") or cid), str(c.get("look") or ""),
                                   _num(voice.get("pitch", c.get("pitch")), 0.0),
                                   _num(voice.get("speed", c.get("speed")), 1.0),
                                   str(voice.get("speaker") or c.get("speaker") or "").strip(),
                                   bool(voice.get("guessed")))
    places = {str(pid): Place(str(pid), str((p or {}).get("look") or ""))
              for pid, p in (d.get("places") or {}).items()}
    shots = []
    for s in d.get("shots") or []:
        s = s or {}
        who = s.get("who") or []
        lines = [Line(str((x or {}).get("who") or ""), str((x or {}).get("say") or "").strip())
                 for x in (s.get("lines") or [])]
        shots.append(Shot(str(s.get("name") or ""), str(s.get("place") or ""),
                          [str(w) for w in (who if isinstance(who, list) else [who])],
                          str(s.get("picture") or ""), str(s.get("camera") or "still"),
                          _num(s.get("seconds"), 0.0), lines, str(s.get("image") or ""),
                          _num(s.get("strength"), 0.0)))
    return Plan(str(d.get("title") or ""), str(d.get("style") or DEFAULT_STYLE), cast, places,
                shots, str(d.get("music") or ""), bool(d.get("draft")))


def load(path: Path) -> Plan:
    import yaml
    try:
        return parse(yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")) or {})
    except yaml.YAMLError as exc:
        raise AnimeError(f"anime.yml cannot be read: {exc}".splitlines()[0]) from None


def dump(plan: Plan) -> str:
    """anime.yml's text for a plan, in the order a person reads it."""
    import yaml
    d = {"title": plan.title, "style": plan.style}
    if plan.draft:
        d["draft"] = True
    if plan.music:
        d["music"] = plan.music
    d["cast"] = {c.id: {"name": c.name, "look": c.look,
                        "voice": ({"speaker": c.speaker} if c.speaker else {})
                        | ({"guessed": True} if c.guessed else {})
                        | {"pitch": c.pitch, "speed": c.speed}} for c in plan.cast.values()}
    d["places"] = {p.id: {"look": p.look} for p in plan.places.values()}
    d["shots"] = []
    for s in plan.shots:
        x = {"name": s.name}
        if s.place:
            x["place"] = s.place
        if s.who:
            x["who"] = s.who
        x["picture"] = s.picture
        x["camera"] = s.camera
        if s.seconds:
            x["seconds"] = s.seconds
        if s.image:
            x["image"] = s.image
        if s.strength:
            x["strength"] = s.strength
        if s.lines:
            x["lines"] = [{"who": l.who, "say": l.say} for l in s.lines]
        d["shots"].append(x)
    head = ("# Nemo's Anime Studio plan. Change anything, then: nemo anime check \"<title>\"\n"
            "# camera: " + ", ".join(CAMERA) + ". voice: pitch in semitones "
            f"({PITCH[0]} to {PITCH[1]}), speed {SPEED[0]} to {SPEED[1]}, speaker (a voice of its own: "
            + ", ".join(_speakers()) + ").\n"
            "# A line's who is a cast id, or narrator for Nemo's own voice.\n"
            f"# strength (a shot, optional): {HOLD_ROOM} keeps its place exactly but paints no "
            f"one in; {STRENGTH} is the default.\n")
    return head + yaml.safe_dump(d, sort_keys=False, allow_unicode=True, width=100)


def save(cfg, plan: Plan) -> Path:
    path = plan_file(cfg, plan.title)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(plan), encoding="utf-8")
    return path


def example(title: str) -> Plan:
    """A new plan to change: one short original scene, two characters, four shots."""
    plan = Plan(
        title=title,
        style="anime film still, cel shading, warm lamp light, no text",
        cast={"ada": Character("ada", "Ada", "young woman, short red hair, green boiler suit",
                               3.0, 1.05),
              "bram": Character("bram", "Bram", "old man, white beard, round glasses, brown "
                                "cardigan", -4.0, 0.9)},
        places={"workshop": Place("workshop", "clockmaker's workshop at night, workbench, "
                                  "one desk lamp, rain on the window")},
        shots=[
            Shot("wide", "workshop", ["ada"], "wide view, she bends over a brass clock on the "
                 "workbench under the lamp", "push-in", 3.5),
            Shot("bram", "workshop", ["bram"], "medium shot, he watches from an armchair by "
                 "the window, a tea cup in hand", "still",
                 lines=[Line("bram", "It has not ticked in forty years.")]),
            Shot("ada", "workshop", ["ada"], "close-up, she smiles and turns a tiny key in the "
                 "clock", "push-in", lines=[Line("ada", "Then it is about time.")]),
            Shot("clock", "workshop", [], "close-up of a brass clock face, its hands moving",
                 "pull-out", 3.0, [Line(NARRATOR, "And somewhere in the dark, it ticked.")]),
        ])
    from . import neural_voice
    if neural_voice.can_cast():               # else the pitches above, as before
        cast_voices(plan.cast, {"Ada": "she", "Bram": "he"})
    return plan


def from_story(folder: Path) -> Plan:
    """A first plan from a Library story, by code: one shot per Film Studio
    scene, the names it uses as the cast, and what is said in quotes as the
    lines, given to the name in the same sentence (else the narrator). It is
    marked a draft: looks, places and pictures are for you to write."""
    from . import filmstudio as F
    from .stories import names
    film = F.plan_story(Path(folder))
    text = "\n\n".join(s.text for s in film.scenes)
    known = names(text)
    # "Thompson, the lighthouse keeper," is Mr. Thompson, already known.
    extra = {n for n in introduced(text) if not any(k.split()[-1] == n for k in known)}
    people = sorted(known | extra, key=lambda n: text.find(n))[:6]
    gender = he_or_she(Path(folder), text, people)
    cast = {}
    for n, person in enumerate(people):
        cid = _slug(person.split()[-1]) or f"c{n}"
        cast[cid] = Character(cid, person, "", 0.0, 1.0)
    # Told first: a "...," she said. tells who is she (D316), before voices are given.
    lines = [told(scene.text, cast, gender) for scene in film.scenes]
    cast_voices(cast, gender)
    shots = []
    for n, scene in enumerate(film.scenes, 1):
        present = in_scene(scene.text, cast, gender)
        first = F.sentences(scene.text)[0]
        shots.append(Shot(f"s{n:02d}", "", present, " ".join(first.split()[:30]),
                          "push-in" if n % 2 else "pan-right", DEFAULT_SHOT, lines[n - 1]))
    return Plan(film.title, DEFAULT_STYLE, cast, {}, shots, draft=True)


NOT_INTRODUCED = {"now", "still", "soon", "later", "yes", "here", "inside", "outside", "once",
                  "again", "instead", "meanwhile", "beyond", "above", "below", "tonight",
                  "today", "tomorrow", "yesterday", "outside", "somewhere", "everywhere"}


def introduced(text: str) -> set[str]:
    """Names the story introduces as "Luka, the apprentice," (D304): a name that
    only ever begins a sentence is not seen by stories.names(), and the
    clockmaker's story got no cast at all."""
    from .stories import _NOT_NAMES
    found = set()
    # One or two words between the commas: "Now, the lamp was out," is not one.
    for m in re.finditer(r"\b([A-Z][a-z]{2,}),\s+(?:the|a|an|his|her|their)\s+[a-z]+"
                         r"(?:\s+[a-z]+)?,", text):
        word = m.group(1)
        if (word.lower() not in _NOT_NAMES and word.lower() not in NOT_INTRODUCED
                and not word.endswith("ly")):
            found.add(word)
    return found


def in_scene(scene: str, cast: dict, gender: dict[str, str]) -> list[str]:
    """Who is in a scene (D304): each one named in it, and where a scene says
    he or she of someone it does not name ("He climbed the stairs"), the one
    member of the cast who is that. Before, only names counted, and a scene told
    by pronouns was painted with no one in it."""
    out = [cid for cid, c in cast.items() if c.name.split()[-1] in scene]
    for word, says in (("he", r"\b(?:he|him|his)\b"), ("she", r"\b(?:she|her|hers)\b")):
        those = [cid for cid, c in cast.items() if gender.get(c.name) == word]
        if len(those) == 1 and those[0] not in out and re.search(says, scene, re.I):
            out.append(those[0])
    return out[:3]


QUOTE = re.compile(r"[“\"]([^”\"]{2,240})[”\"]")
# "...," said Tobias. / "...," Marta answered. / "...," he whispered.
_SAYS = r"(?:said|says|asked|called|cried|shouted|whispered|replied|answered|added|murmured)"
TAG = re.compile(rf"\s*,?\s*(?:{_SAYS}\s+(?:[A-Z][\w.']*(?:\s+[A-Z][\w']*)?|he|she|they)"
                 rf"|(?:[A-Z][\w.']*(?:\s+[A-Z][\w']*)?|he|she|they)\s+{_SAYS})\s*[.!?,]")
TOLD_CHARS = 220          # the most the narrator says in one line (one subtitle)


_PRONOUN_TAG = re.compile(rf"\s*,?\s*(?:{_SAYS}\s+(he|she)|(he|she)\s+{_SAYS})\b", re.I)


def _last_named(text: str, cast: dict, gender: dict[str, str], pronoun: str) -> str | None:
    """The cast member named last in `text` who may be `pronoun` (is it, or is not
    known to be the other)."""
    best, at = None, -1
    for cid, c in cast.items():
        if gender.get(c.name, pronoun) != pronoun:
            continue
        i = text.rfind(c.name.split()[-1])
        if i > at:
            best, at = cid, i
    return best


def told(scene: str, cast: dict, gender: dict[str, str] | None = None) -> list[Line]:
    """The scene as it is told, in order (D303, 2026-12-05): what is said in
    quotes goes to the name in the same sentence ("...," said Tobias.); else, by a
    pronoun tag ("...," she said.), to the one named last before it who may be she
    (and `gender` learns it); else, straight after a tagged quote, to the same
    speaker ("...," said Elsie. "The flour is swept."); else to a name in the
    sentence before it; else the narrator. The rest is the narrator's, a few
    sentences a line. D316 (2026-12-07): the last two ways were not there, and a
    character's lines went to the narrator. Before D303, only quotes were kept:
    a story with none (the lighthouse cat) made a silent anime that told nothing."""
    gender = gender if gender is not None else {}
    lines: list[Line] = []

    def narrate(prose: str):
        from . import filmstudio as F
        prose = " ".join(prose.split()).strip(" ,;:-—")
        if not re.search(r"[A-Za-z]", prose):
            return
        cur = ""
        for s in F.sentences(prose):
            if cur and len(cur) + 1 + len(s) > TOLD_CHARS:
                lines.append(Line(NARRATOR, cur)); cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            lines.append(Line(NARRATOR, cur))

    at = 0
    last_who, tagged = None, False
    for m in QUOTE.finditer(scene):
        after = re.split(r"[.!?\n“\"]", scene[m.end():m.end() + 80])[0]
        before = re.split(r"[.!?\n”\"]", scene[max(0, m.start() - 120):m.start()])[-1]
        who = next((cid for cid, c in cast.items() if c.name.split()[-1] in after), None)
        pro = _PRONOUN_TAG.match(scene[m.end():])
        if who is None and pro:
            p = (pro.group(1) or pro.group(2)).lower()
            who = _last_named(scene[:m.start()], cast, gender, p)
            if who is not None:
                gender.setdefault(cast[who].name, p)
        if who is None and tagged and last_who and not scene[at:m.start()].strip():
            who = last_who                       # the same speaker goes on
        if who is None:
            who = next((cid for cid, c in cast.items() if c.name.split()[-1] in before), NARRATOR)
        narrate(scene[at:m.start()])
        lines.append(Line(who, m.group(1).strip()))
        at = m.end()
        # "...," said Tobias. is the line's own tag, not more to tell.
        tag = TAG.match(scene[at:])
        tagged = bool(tag)
        if tag:
            at += tag.end()
        last_who = who if who != NARRATOR else None
    narrate(scene[at:])
    return lines


def he_or_she(folder: Path, text: str, people: list[str]) -> dict[str, str]:
    """he or she per name: the story's canon (the Library wrote it), else read
    from the text (stories.pronouns); a name it does not know is left out."""
    out = {}
    try:
        canon = json.loads((Path(folder) / "canon.json").read_text(encoding="utf-8"))
        for name, d in (canon.get("people") or {}).items():
            if d.get("he_she") in ("he", "she"):
                out[name] = d["he_she"]
    except (OSError, ValueError, AttributeError, KeyError):
        pass
    from .stories import pronouns
    for name, p in pronouns(text, set(people)).items():
        out.setdefault(name, p)
    for name, p in said_to_be(text, people).items():
        out.setdefault(name, p)
    return out


# D316 (2026-12-07): with a voice each, a story's Agnes ("A woman stepped out ... Her
# name was Agnes") was cast in a man's voice: stories.pronouns reads only a sentence
# that BEGINS with the name. What a story calls someone says it too.
WOMAN = ("woman", "girl", "lady", "sister", "mother", "daughter", "wife", "aunt", "niece",
         "grandmother", "granddaughter", "queen", "princess", "widow", "mum", "mrs", "miss", "ms")
MAN = ("man", "boy", "gentleman", "brother", "father", "son", "husband", "uncle", "nephew",
       "grandfather", "grandson", "king", "prince", "widower", "dad", "mr", "sir", "lord")


def said_to_be(text: str, people: list[str]) -> dict[str, str]:
    """he or she per name from what the story calls them: "her brother Tom",
    "Her name was Agnes", "a woman named Agnes", "Agnes, the old woman", "Mr. Hobbs".
    Where it says both, the name has none."""
    seen: dict[str, set[str]] = {}
    role = lambda w: "she" if w.lower() in WOMAN else "he" if w.lower() in MAN else ""
    for person in people:
        n = re.escape(person.split()[-1])
        found = []
        found += [role(m) for m in re.findall(rf"\b(\w+)\.?\s+{n}\b", text)]           # brother Tom, Mrs. Hale
        found += ["she" if m.lower() == "her" else "he"
                  for m in re.findall(rf"\b(Her|His|her|his)\s+name\s+(?:was|is)\s+{n}\b", text)]
        found += [role(m) for m in re.findall(rf"\b(\w+)\s+(?:named|called)\s+{n}\b", text)]
        found += [role(m) for m in re.findall(rf"\b{n},\s+(?:the|a|an|his|her)\s+(?:\w+\s+)?(\w+)\b", text)]
        for p in filter(None, found):
            seen.setdefault(person, set()).add(p)
    return {n: next(iter(ps)) for n, ps in seen.items() if len(ps) == 1}


def _speakers() -> tuple[str, ...]:
    from .neural_voice import CAST_VOICES
    return CAST_VOICES["she"] + CAST_VOICES["he"]


def cast_voices(cast: dict, gender: dict[str, str]) -> None:
    """A voice of its own for each character (owner 2026-12-07): one of Kokoro's,
    a he a man's and a she a woman's, no two alike, never the narrator's George.
    Someone neither he nor she takes the next unused voice of either, in turn.
    Where Kokoro is not here, Nemo's own voice pitched (pitch_voices), as before."""
    from . import neural_voice
    if not neural_voice.can_cast():
        pitch_voices(cast, gender)
        return
    free = {k: list(v) for k, v in neural_voice.CAST_VOICES.items()}
    turn = ["she", "he"]
    for c in cast.values():
        g = gender.get(c.name, "")
        if g not in free or not free[g]:
            g = turn[0] if free[turn[0]] else turn[1]
            turn.reverse()
            c.guessed = True
        if not free[g]:              # more people than voices: the rest are pitched
            pitch_voices({c.id: c}, gender)
            continue
        c.speaker, c.pitch = free[g].pop(0), 0.0


def pitch_voices(cast: dict, gender: dict[str, str]) -> None:
    """A voice each (D303): Nemo's narrator is a man's voice, so a he goes
    down and a she up, each next one a step further, so no two are alike.
    Before, the order of first mention chose (the old keeper got +3)."""
    steps = {"he": iter((-3.0, -5.0, -1.5, -6.5, -2.0, -7.5)),
             "she": iter((4.0, 6.0, 2.5, 7.5, 3.0, 5.0)),
             "": iter((1.5, -4.0, 5.0, -2.5, 7.0, -6.0))}
    for c in cast.values():
        c.pitch = next(steps[gender.get(c.name, "")])


# ---------------------------------------------------------------- the Designer
# D304 (2026-12-05, "fix anime and movies making abilities"): a plan drafted from a
# story had no looks, no places and pictures cut from first sentences, and stopped as
# a draft until the owner wrote them all by hand. The model now writes those words,
# held to a schema, and code checks them; code still decides the shots, who is in
# them, the lines, the voices and the camera.
TASK = "story"            # the Library's: local model only, reasoning off
LOOK_WORDS, PLACE_WORDS, PICTURE_WORDS = 15, 20, 25
MOST_PLACES = 4
SLACK = 1.5               # words over the asked number before it goes back
SCENE_CHARS_SHOWN = 450   # of each scene; reading is paid for (CLAUDE.md 4f)


def design_schema(cast_ids: list[str], shots: int) -> dict:
    text = {"type": "string", "minLength": 3, "maxLength": 200}
    shot = {"place": {"type": "integer", "minimum": 1, "maximum": MOST_PLACES},
            "picture": text}
    return {"type": "object", "additionalProperties": False,
            "required": ["cast", "places", "shots"],
            "properties": {
                "cast": {"type": "object", "additionalProperties": False,
                         "required": list(cast_ids),
                         "properties": {c: text for c in cast_ids}},
                "places": {"type": "array", "minItems": 1, "maxItems": MOST_PLACES,
                           "items": text},
                "shots": {"type": "array", "minItems": shots, "maxItems": shots,
                          "items": {"type": "object", "additionalProperties": False,
                                    "required": list(shot), "properties": shot}}}}


# What someone can BE that a painter must not get wrong. A job ("the lighthouse
# keeper") or a place ("in the forest, Clara") is not one.
CREATURES = ("cat", "kitten", "dog", "puppy", "fox", "wolf", "bear", "owl", "bird", "crow",
             "raven", "horse", "pony", "mouse", "rat", "rabbit", "hare", "badger", "otter",
             "squirrel", "hedgehog", "frog", "toad", "fish", "dragon", "robot", "ghost",
             "goat", "sheep", "pig", "cow", "duck", "goose", "hen", "lion", "tiger", "elephant",
             "monkey", "deer", "dolphin", "whale", "spider", "bee", "butterfly", "snake")


def story_says(text: str, name: str) -> list[str]:
    """What the story itself says someone is (D304): "Luna, the cat," and "His
    cat, Luna" give "cat" (the 4B made the cat a girl holding a cat). Only a
    creature on CREATURES counts."""
    said = []
    who = re.escape(name)
    for m in re.finditer(rf"\b{who},\s+(?:the|a|an|his|her|their|its)\s+([a-z][a-z' -]{{1,30}}?)[,.;]",
                         text):
        said.append(m.group(1))
    for m in re.finditer(rf"\b(?:[Tt]he|[Aa]n?|[Hh]is|[Hh]er|[Tt]heir|[Ii]ts)\s+"
                         rf"([a-z][a-z' -]{{1,30}}?),\s+{who}\b", text):
        said.append(m.group(1))
    out = []
    for x in said:
        x = " ".join(x.split())
        if x not in out and len(x.split()) <= 4 and x.split()[-1].lower() in CREATURES:
            out.append(x)
    return out


def design_request(plan: Plan, scenes: list[str], gender: dict[str, str]) -> str:
    text = "\n\n".join(scenes)

    def who(cid, c):
        bits = [gender[c.name]] if c.name in gender else []
        bits += [f"the story says: {x}" for x in story_says(text, c.name)]
        return f"- {cid}: {c.name}" + (f" ({'; '.join(bits)})" if bits else "")
    cast = "\n".join(who(cid, c) for cid, c in plan.cast.items()) or "- (no one is named)"
    told = "\n\n".join(
        f"Scene {n} (we see: {', '.join(plan.cast[c].name for c in shot.who) or 'no one of the cast'}): "
        + " ".join(s.split())[:SCENE_CHARS_SHOWN]
        for n, (s, shot) in enumerate(zip(scenes, plan.shots), 1))
    return f"Story: {plan.title}\n\nCast:\n{cast}\n\nScenes:\n\n{told}"


def review_design(plan: Plan, doc: dict, text: str = "") -> list[str]:
    """What is wrong with the Designer's answer, read in code; [] = use it.
    `text`: the story, for what it calls each one (story_says)."""
    faults = []
    names = [w for c in plan.cast.values() for w in c.name.replace(".", " ").split()
             if len(w) > 2 and w not in ("Mr", "Mrs", "Miss")]

    def words(what: str, s, most: int, named: bool = False):
        s = str(s or "").strip()
        if not s:
            faults.append(f"{what} is empty")
        elif len(s.split()) > most * SLACK:
            # A few words over only costs the painter (check() says so); far over
            # is not following the request.
            faults.append(f"{what} has {len(s.split())} words; at most {most}")
        # A picture may name the cast: prompt_for puts each one's name and look
        # before it. A look or a place may not: the painter knows no names.
        hit = [] if named else [n for n in names if re.search(rf"\b{re.escape(n)}\b", s)]
        if hit:
            faults.append(f"{what} uses the name {hit[0]}: say what they are instead")

    cast = doc.get("cast") or {}
    for cid, c in plan.cast.items():
        words(f"{c.name}'s look", cast.get(cid), LOOK_WORDS)
        look = str(cast.get(cid) or "").lower()
        for called in story_says(text, c.name):
            head = called.split()[-1].lower()
            if not re.search(rf"\b{re.escape(head)}(?:s|es)?\b", look):
                faults.append(f"{c.name}'s look does not say {head}: the story says "
                              f"{c.name} is a {called}")
    places = doc.get("places") or []
    if not 1 <= len(places) <= MOST_PLACES:
        faults.append(f"there are {len(places)} places; give 1 to {MOST_PLACES}")
    for n, p in enumerate(places, 1):
        words(f"place {n}", p, PLACE_WORDS)
    shots = doc.get("shots") or []
    if len(shots) != len(plan.shots):
        faults.append(f"there are {len(shots)} scenes' pictures; give {len(plan.shots)}")
    for n, s in enumerate(shots, 1):
        s = s if isinstance(s, dict) else {}
        try:
            where = int(s.get("place"))
        except (TypeError, ValueError):
            where = 0
        if not 1 <= where <= len(places):
            faults.append(f"scene {n}'s place {s.get('place')!r} is not one of 1 to {len(places)}")
        words(f"scene {n}'s picture", s.get("picture"), PICTURE_WORDS, named=True)
        pic = str(s.get("picture") or "").lower()
        # A picture of the place itself is right where no one is in the scene.
        if (n <= len(plan.shots) and plan.shots[n - 1].who and 1 <= where <= len(places)
                and difflib.SequenceMatcher(
                None, pic, str(places[where - 1]).lower()).ratio() > 0.75):
            faults.append(f"scene {n}'s picture repeats place {where}: say who is there and "
                          "what they are doing")
    return faults


def _plain(s) -> str:
    """The model's words, one line, without the stray quotes and stops it leaves
    at the end ("a stormy sky.',")."""
    return " ".join(str(s).split()).strip(" '\"`,.;:")


SCENE_FAULT = re.compile(r"^scene (\d+)'s ")


def scenes_at_fault(faults: list[str]) -> set[int] | None:
    """The scenes (1 = the first) the faults are about; None if any fault is
    about the whole answer (the cast, the places, its shape)."""
    found = set()
    for f in faults:
        m = SCENE_FAULT.match(f)
        if not m:
            return None
        found.add(int(m.group(1)))
    return found


def use_design(plan: Plan, doc: dict, skip: set[int] = frozenset()) -> None:
    """The Designer's words into the plan. A scene in `skip` keeps the picture
    code cut from its story and is in no place (painted from nothing)."""
    for cid, c in plan.cast.items():
        c.look = _plain(doc["cast"][cid])
    plan.places = {f"place-{n}": Place(f"place-{n}", _plain(p))
                   for n, p in enumerate(doc["places"], 1)}
    for n, (shot, s) in enumerate(zip(plan.shots, doc["shots"]), 1):
        if n in skip:
            continue
        shot.place = f"place-{int(s['place'])}"
        shot.picture = _plain(s["picture"])
    plan.draft = False


def design(plan: Plan, folder: Path, router, say=print) -> list[str]:
    """Have the model write the looks, places and pictures of a plan drafted
    from a story (from_story), checked in code and sent back once. [] = done,
    and the plan is no longer a draft. If after that only some scenes are at
    fault, the rest is used and those keep the sentence code cut (said: one
    weak picture threw away a nine-scene plan). Else the faults, and the plan
    is left as it was (still a draft, to be written by hand)."""
    from . import filmstudio as F
    from .prompts import load_prompt
    scenes = [s.text for s in F.plan_story(Path(folder)).scenes]
    if len(scenes) != len(plan.shots):
        return ["the story has changed since this plan was drafted"]
    names = [c.name for c in plan.cast.values()]
    gender = he_or_she(Path(folder), "\n\n".join(scenes), names)
    system = load_prompt("staff_anime_plan", look_words=LOOK_WORDS, places=MOST_PLACES,
                         place_words=PLACE_WORDS, picture_words=PICTURE_WORDS)
    request = design_request(plan, scenes, gender)
    schema = design_schema(list(plan.cast), len(plan.shots))
    tokens = 80 + 40 * len(plan.cast) + 45 * MOST_PLACES + 55 * len(plan.shots)
    faults: list[str] = []
    for attempt in (1, 2):
        ask = request + (f"\n\nYour last answer could not be used: {'; '.join(faults)}."
                         if faults else "")
        say("Anime Studio: the Designer is writing the looks, places and pictures"
            + (" again" if attempt > 1 else ""))
        reply = router.ask(TASK, system, ask, schema=schema, max_tokens=tokens)
        try:
            text = reply.text
            doc = json.loads(text[text.find("{"):text.rfind("}") + 1])
            faults = (review_design(plan, doc, "\n\n".join(scenes)) if isinstance(doc, dict)
                      else ["it is not an object"])
        except ValueError as exc:
            faults = [f"it is not JSON ({exc})"]
        if not faults:
            use_design(plan, doc)
            return []
        if attempt == 2:
            break
        say("Anime Studio: back to the Designer: " + "; ".join(faults))
    bad = scenes_at_fault(faults)
    if bad is not None and len(bad) < len(plan.shots):
        use_design(plan, doc, skip=bad)
        say("Anime Studio: used the Designer's words but for scene(s) "
            + ", ".join(str(n) for n in sorted(bad)) + ", which keep a sentence from the "
            "story (" + "; ".join(faults) + ")")
        return []
    return faults


# ---------------------------------------------------------------- the check
@dataclass
class Review:
    problems: list[str] = field(default_factory=list)   # stop: nothing is made
    notes: list[str] = field(default_factory=list)      # said, not stopping
    paintings: int = 0

    @property
    def ok(self) -> bool:
        return not self.problems


def prompt_for(plan: Plan, shot: Shot) -> str:
    """The keyframe's words: who is in it first (with the picture first, a
    close-up of Ada lost her red hair), then what it shows, the place, the
    style. SD-Turbo reads about 60 words and cuts the rest."""
    bits = [f"{plan.cast[c].name}, {plan.cast[c].look}" for c in shot.who
            if c in plan.cast and plan.cast[c].look]
    bits.append(shot.picture)
    where = plan.places[shot.place].look if shot.place in plan.places else ""
    # A picture that already says its place is not told it twice (D304: the
    # 4B's "Lighthouse tower with a bright light" was both; words are scarce).
    if where and difflib.SequenceMatcher(None, shot.picture.lower(),
                                         where.lower()).ratio() <= 0.75:
        bits.append(where)
    bits.append(plan.style)
    return ". ".join(b.strip().rstrip(".") for b in bits if b and b.strip())


def place_prompt(plan: Plan, place: Place) -> str:
    return f"{place.look}, empty, no people. {plan.style}"


def figure_prompt(plan: Plan, c: Character) -> str:
    return figure_words(c.look, plan.style)


def portrait_prompt(plan: Plan, c: Character) -> str:
    return (f"character design sheet, {c.look}, full body, standing, plain light background. "
            f"{plan.style}")


def check(plan: Plan, cfg=None, music_found=None) -> Review:
    """The plan read in code, as the Workshop's Inspector reads a brief:
    a problem stops make(), a note is said. Nothing is changed or made."""
    r = Review()
    if not plan.title.strip():
        r.problems.append("the plan has no title")
    if not plan.shots:
        r.problems.append("the plan has no shots")
    if plan.draft:
        r.notes.append("this plan was drafted from a story by code: read the looks, places and "
                       "pictures, then delete the line `draft: true`")
        r.problems.append("it is still a draft (draft: true)")
    for c in plan.cast.values():
        if not c.look:
            r.notes.append(f"{c.name} has no look: the painter will make anyone up")
        if not PITCH[0] <= c.pitch <= PITCH[1]:
            r.problems.append(f"{c.name}'s voice pitch {c.pitch:g} is outside {PITCH[0]} to {PITCH[1]}")
        if not SPEED[0] <= c.speed <= SPEED[1]:
            r.problems.append(f"{c.name}'s voice speed {c.speed:g} is outside {SPEED[0]} to {SPEED[1]}")
    from . import neural_voice
    for c in plan.cast.values():
        if not c.speaker:
            continue
        if neural_voice.speaker_id(c.speaker) is None:
            r.problems.append(f"{c.name}'s speaker {c.speaker!r} is not one of Kokoro's voices "
                              f"({', '.join(_speakers())})")
        elif not neural_voice.can_cast():
            r.problems.append(f"{c.name}'s voice is Kokoro's {c.speaker}, and Kokoro is not installed "
                              "here: install it (NemoDoc), or delete the speaker line to use a pitch")
        elif neural_voice.speaker_id(c.speaker) == neural_voice.ROLES["narrator"][1]:
            r.notes.append(f"{c.name} speaks in the narrator's own voice ({c.speaker})")
        if c.guessed:
            kind = "a woman's" if c.speaker.lower()[1:2] == "f" else "a man's"
            r.notes.append(f"the story does not say whether {c.name} is he or she: {c.speaker} is "
                           f"{kind} voice, a guess. Change the speaker if it is wrong, then delete "
                           "`guessed: true`")
    voices = {}
    for c in plan.cast.values():
        voices.setdefault((c.speaker.lower(), round(c.pitch, 1), round(c.speed, 2)), []).append(c.name)
    for same in voices.values():
        if len(same) > 1:
            r.notes.append(f"{' and '.join(same)} have the same voice: give one a different "
                           "speaker or pitch")
    seen = set()
    for n, s in enumerate(plan.shots, 1):
        label = f"shot {n} ({s.name or 'no name'})"
        if not s.name or _slug(s.name) != s.name.lower():
            r.problems.append(f"{label}: a name is letters, numbers and dashes")
        if s.name in seen:
            r.problems.append(f"{label}: the name is used twice")
        seen.add(s.name)
        if s.camera not in CAMERA:
            r.problems.append(f"{label}: camera {s.camera!r} is not one of {', '.join(CAMERA)}")
        if s.place and s.place not in plan.places:
            r.problems.append(f"{label}: place {s.place!r} is not in places")
        for w in s.who:
            if w not in plan.cast:
                r.problems.append(f"{label}: {w!r} is not in the cast")
        for l in s.lines:
            if l.who != NARRATOR and l.who not in plan.cast:
                r.problems.append(f"{label}: a line's who {l.who!r} is not in the cast "
                                  f"(or {NARRATOR})")
            if not l.say:
                r.problems.append(f"{label}: a line with nothing to say")
        if s.image:
            if not Path(s.image).expanduser().is_file():
                r.problems.append(f"{label}: the picture {s.image} is not there")
        elif not s.picture.strip():
            r.problems.append(f"{label}: nothing to paint (picture:) and no image:")
        else:
            words = len(prompt_for(plan, s).split())
            if words > PROMPT_WORDS:
                r.notes.append(f"{label}: its picture, looks and style come to {words} words; the "
                               f"painter reads about {PROMPT_WORDS} and the style is said last")
            r.paintings += 1
        if s.strength and not STRENGTHS[0] <= s.strength <= STRENGTHS[1]:
            r.problems.append(f"{label}: strength {s.strength:g} is outside "
                              f"{STRENGTHS[0]} to {STRENGTHS[1]}")
        if s.strength and s.strength < 0.67 and s.who:
            r.notes.append(f"{label}: strength {s.strength:g} keeps the room exactly, and "
                           "paints no one into it")
        if s.seconds and s.seconds < MIN_SHOT:
            r.notes.append(f"{label}: {s.seconds:g} s is short; shots are at least {MIN_SHOT:g} s")
    used_places = {s.place for s in plan.shots if s.place and not s.image}
    r.paintings += len(used_places & set(plan.places)) + sum(1 for c in plan.cast.values() if c.look)
    if _placing():
        r.paintings += len({w for s in plan.shots if _placed(plan, s) for w in _cast_in(plan, s)})
    if cfg is not None and r.ok:
        r.paintings = len(pending(cfg, plan))
    if plan.music:
        if music_found is not None and not music_found:
            r.problems.append(f"the music {plan.music!r} is not in the Music Room or on disk")
    return r


def _sheet_inputs(plan: Plan):
    """(file, inputs) for every sheet make() would paint."""
    for pid in sorted({s.place for s in plan.shots if s.place and not s.image}):
        place = plan.places[pid]
        yield (f"sheets/place-{pid}.png",
               {"prompt": place_prompt(plan, place), "seed": _seed(pid), "size": list(SHEET)})
    for c in plan.cast.values():
        if c.look:
            yield (f"sheets/char-{c.id}.png",
                   {"prompt": portrait_prompt(plan, c), "seed": _seed(c.id), "size": list(SHEET)})
    if _placing():
        for cid in sorted({w for s in plan.shots if _placed(plan, s) for w in _cast_in(plan, s)}):
            c = plan.cast[cid]
            yield (f"sheets/fig-{cid}.png",
                   {"prompt": figure_prompt(plan, c), "seed": _seed("fig-" + cid),
                    "size": list(SHEET)})


def _placing() -> bool:
    from . import cutout
    return cutout.available()


def _placed(plan: Plan, s: Shot) -> bool:
    """Is this shot's cast painted alone and placed (D305)? Where it has a place
    and people with looks, and the owner gave it no strength of his own."""
    return bool(s.place and not s.image and not s.strength
                and [w for w in s.who if w in plan.cast and plan.cast[w].look])


def _frame_inputs(work: Path, plan: Plan, s: Shot, take: int) -> dict:
    sheet = work / "sheets" / f"place-{s.place}.png" if s.place else None
    note = sheet.with_name(sheet.name + ".json") if sheet else None
    made = None
    if note is not None and note.is_file():
        try:
            made = json.loads(note.read_text(encoding="utf-8"))["inputs"]
        except (OSError, ValueError, KeyError):
            made = None
    x = {"prompt": prompt_for(plan, s), "seed": _seed(s.name, take), "size": list(FRAME),
         "strength": s.strength or STRENGTH, "sheet": sheet.name if sheet else "",
         "sheet_made": made}
    if _placing() and _placed(plan, s):
        x.update(strength=BLEND, steps=BLEND_STEPS, placed=[
            [w, _made_from(work / "sheets" / f"fig-{w}.png")] for w in _cast_in(plan, s)])
    return x


def _cast_in(plan: Plan, s: Shot) -> list[str]:
    return [w for w in s.who if w in plan.cast and plan.cast[w].look]


def _made_from(path: Path):
    note = path.with_name(path.name + ".json")
    try:
        return json.loads(note.read_text(encoding="utf-8"))["inputs"]
    except (OSError, ValueError, KeyError):
        return None


def where_they_stand(n: int) -> list[float]:
    """Across the frame, left to right, for n of the cast."""
    return {1: [0.5], 2: [0.34, 0.66], 3: [0.22, 0.5, 0.78]}.get(n, [0.5])


def is_creature(look: str) -> bool:
    """A look that names a creature (CREATURES): painted small beside people."""
    return any(re.search(rf"\b{k}s?\b", look.lower()) for k in CREATURES)


def figure_words(look: str, style: str) -> str:
    """One figure, alone, on a plain ground: what the scissors cut out."""
    return (f"{look}, a single figure, full body, alone, centred, plain white background, "
            f"nothing else. {style}")


def compose(work: Path, plan: Plan, s: Shot, out: Path) -> Path:
    """The layout (D305) of one shot: its place sheet and its cast's figure sheets."""
    who = _cast_in(plan, s)
    return lay_out(work / "sheets" / f"place-{s.place}.png",
                   [(work / "sheets" / f"fig-{w}.png", is_creature(plan.cast[w].look))
                    for w in who], out)


def lay_out(place: Path, figures: list[tuple[Path, bool]], out: Path) -> Path:
    """The empty place, fitted to FRAME, and each figure (picture, small?) cut from its
    sheet (only the largest piece: a lamp painted beside the man is not him), scaled by
    what it is, feet on the ground. The Film Studio lays its scenes out with it too."""
    from PIL import Image, ImageOps
    from . import cutout
    bg = ImageOps.fit(Image.open(place).convert("RGB"), FRAME)
    for (sheet, small), x in zip(figures, where_they_stand(len(figures))):
        fig = cutout.largest(cutout.cut(sheet))
        h = round(FRAME[1] * (CREATURE_HEIGHT if small else FIGURE_HEIGHT))
        wide = max(1, round(fig.width * h / fig.height))
        if wide > FRAME[0] * 0.45:
            wide = round(FRAME[0] * 0.45); h = max(1, round(fig.height * wide / fig.width))
        fig = fig.resize((wide, h), Image.Resampling.LANCZOS)
        bg.paste(fig, (round(FRAME[0] * x - wide / 2), round(FRAME[1] * FEET_AT - h)), fig)
    bg.save(out)
    return out


def _largest(rgba):
    from . import cutout
    return cutout.largest(rgba)


def pending(cfg, plan: Plan) -> list[str]:
    """What make() would paint now: sheets and keyframes not made, or made
    from other words. A keyframe whose place sheet is still to be painted
    is counted (it will be painted after it)."""
    work = studio(cfg, plan.title)
    out, new_sheets = [], set()
    for rel, inputs in _sheet_inputs(plan):
        if not _stamp_ok(work / rel, inputs):
            out.append(rel); new_sheets.add(rel)
    takes = _takes(work)
    for s in plan.shots:
        if s.image or not s.picture.strip():
            continue
        rel = f"keyframes/{s.name}.png"
        figs = {f"sheets/fig-{w}.png" for w in s.who}
        if f"sheets/place-{s.place}.png" in new_sheets or figs & new_sheets or not _stamp_ok(
                work / rel, _frame_inputs(work, plan, s, takes.get(s.name, 0))):
            out.append(rel)
    return out


def describe(plan: Plan, r: Review) -> list[str]:
    """What making it will do, for the owner to approve."""
    lines_n = sum(len(s.lines) for s in plan.shots)
    mins = r.paintings * SECONDS_A_PICTURE / 60
    return [f"{plan.title}: {len(plan.shots)} shot(s), {len(plan.cast)} in the cast, "
            f"{len(plan.places)} place(s), {lines_n} line(s)" + (f", music: {plan.music}"
                                                                   if plan.music else ""),
            (f"Making it paints {r.paintings} picture(s) (sheets and keyframes): about "
             f"{mins:.0f} minutes on the AH531, much less on the desktop. What is already "
             "painted from the same words is kept." if r.paintings else
             "Everything is painted already: making it only puts the film together.")]


# ---------------------------------------------------------------- making it
def _stamp_ok(out: Path, inputs: dict) -> bool:
    note = out.with_name(out.name + ".json")
    if not out.is_file() or not note.is_file():
        return False
    try:
        return json.loads(note.read_text(encoding="utf-8")).get("inputs") == inputs
    except (OSError, ValueError):
        return False


def _stamp(out: Path, inputs: dict, **extra) -> None:
    out.with_name(out.name + ".json").write_text(
        json.dumps({"inputs": inputs, **extra}, indent=1), encoding="utf-8")


def _reject(work: Path, out: Path) -> None:
    """A made file that is being replaced goes to rejected/, never deleted."""
    if out.is_file():
        dest = work / "rejected"
        dest.mkdir(exist_ok=True)
        shutil.move(str(out), str(dest / f"{time.strftime('%Y%m%d-%H%M%S')}-{out.name}"))


def _seed(name: str, take: int = 0) -> int:
    return zlib.crc32(name.encode("utf-8")) % 90000 + 1000 * take


def _takes(work: Path) -> dict:
    p = work / "takes.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except ValueError:
        return {}


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def voice_filter(pitch: float, speed: float, rate: int) -> str:
    """ffmpeg's filter moving a voice `pitch` semitones and to `speed`:
    asetrate shifts both pitch and pace, atempo puts the pace back (and
    then sets it); the result is RATE Hz, mono."""
    f = 2 ** (pitch / 12.0)
    tempo = speed / f
    chain = [f"asetrate={round(rate * f)}", f"aresample={RATE}"]
    while tempo < 0.5:                       # atempo takes 0.5 to 2 at a time
        chain.append("atempo=0.5"); tempo /= 0.5
    while tempo > 2.0:
        chain.append("atempo=2.0"); tempo /= 2.0
    chain.append(f"atempo={tempo:.5f}")
    return ",".join(chain) + ",aformat=sample_fmts=s16:channel_layouts=mono"


def speak_line(cfg, plan: Plan, line: Line, out: Path) -> float:
    """One line in its character's voice, as a RATE Hz mono WAV; its length."""
    from . import filmstudio as F, voice
    raw = out.with_name(out.stem + ".raw.wav")
    c = plan.cast.get(line.who)
    ok, why = voice.speak(line.say, wav=raw, wait=True, whole=True,
                          **({"speaker": c.speaker} if c and c.speaker else {}))
    if not ok or not raw.is_file():
        raise AnimeError(f"the voice could not say {line.say[:40]!r}: {why or 'no sound came'}")
    pitch, speed = (c.pitch, c.speed) if c else (0.0, 1.0)
    with wave.open(str(raw), "rb") as w:
        rate = w.getframerate()
    F._run(cfg, ["-i", str(raw), "-af", voice_filter(pitch, speed, rate), "-ar", str(RATE),
                 "-ac", "1", str(out)])
    raw.unlink(missing_ok=True)
    return _wav_seconds(out)


def layout(line_seconds: list[float], at_least: float) -> tuple[list[float], float]:
    """Where each line starts in its shot, and the shot's length: AIR before
    the first, GAP between, AIR after the last; never shorter than asked."""
    starts, t = [], AIR
    for d in line_seconds:
        starts.append(t)
        t += d + GAP
    length = (t - GAP + AIR) if line_seconds else 0.0
    return starts, max(length, at_least or (DEFAULT_SHOT if not line_seconds else 0.0), MIN_SHOT)


def mix_lines(parts: list[tuple[Path, float]], seconds: float, out: Path) -> Path:
    """The lines laid into one RATE Hz mono WAV `seconds` long, each at its
    start (sample by sample; clipped, never wrapped)."""
    total = int(round(seconds * RATE))
    buf = array.array("i", [0]) * total
    for path, start in parts:
        with wave.open(str(path), "rb") as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise AnimeError(f"{path.name} is not 16-bit mono")
            data = array.array("h", w.readframes(w.getnframes()))
        at = int(round(start * RATE))
        for i, v in enumerate(data[:max(0, total - at)]):
            buf[at + i] += v
    pcm = array.array("h", (max(-32768, min(32767, v)) for v in buf))
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return out


def camera_filter(move: str, seconds: float) -> str:
    """The camera over one painted frame, as an ffmpeg filter: the picture
    is cut to 16:9 (never stretched), then zoompan moves over it."""
    from .filmstudio import WIDTH, HEIGHT, FPS
    n = max(1, int(round(seconds * FPS)))
    p = f"min(on/{n},1)"                                   # 0 -> 1 across the shot
    z, x, y = "1", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if move == "push-in":
        z = f"1+0.18*{p}"
    elif move == "pull-out":
        z = f"1.18-0.18*{p}"
    elif move in ("pan-left", "pan-right", "tilt-up", "tilt-down"):
        z = "1.15"
        if move == "pan-left":
            x = f"(iw-iw/zoom)*(1-{p})"
        elif move == "pan-right":
            x = f"(iw-iw/zoom)*{p}"
        elif move == "tilt-up":
            y = f"(ih-ih/zoom)*(1-{p})"
        else:
            y = f"(ih-ih/zoom)*{p}"
    return (f"scale={WIDTH * 2}:{HEIGHT * 2}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH * 2}:{HEIGHT * 2},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={WIDTH}x{HEIGHT}:fps={FPS},format=yuv420p")


def shot_video(cfg, picture: Path, move: str, seconds: float, sound: Path, out: Path) -> None:
    from . import filmstudio as F
    F._run(cfg, ["-framerate", str(F.FPS), "-loop", "1", "-t", f"{seconds:.3f}", "-i", str(picture),
                 "-i", str(sound), "-filter_complex", f"[0:v]{camera_filter(move, seconds)}[v]",
                 "-map", "[v]", "-map", "1:a", *F.ENCODE, "-t", f"{seconds:.3f}", str(out)])


def _paint(cfg, out: Path, prompt: str, seed: int, size, reference: Path | None, say,
           strength: float = STRENGTH, steps: int = STEPS) -> None:
    from . import artist
    kw = {"reference": reference, "strength": strength, "steps": steps} if reference else {}
    artist.paint(out, prompt, cfg, seed=seed, size=size, say=say, signed=False, **kw)


def _card_for(plan: Plan, shot: Shot, out: Path) -> Path:
    from .filmstudio import card
    return card([(" ".join(shot.picture.split()[:10]) or shot.name, 36)], out)


def make(cfg, plan: Plan, paint: bool = True, retake: str = "", say=print,
         music_path: Path | None = None, use_take: dict | None = None) -> Made:
    """The whole short, from an approved plan. Only what changed is made again.
    `retake`: paint that shot again with the next seed. `use_take`: {shot: n}
    goes back to take n (0 is the first): the same words and seed paint the
    same picture again."""
    from . import filmstudio as F, timekeeper
    r = check(plan, cfg, music_found=(music_path is not None) if plan.music else None)
    if not r.ok:
        raise AnimeError("the plan does not pass its check: " + "; ".join(r.problems))
    names = {s.name for s in plan.shots}
    for name in [retake] * bool(retake) + list(use_take or {}):
        if name not in names:
            raise AnimeError(f"no shot called {name!r}")
    began = time.time()
    work = studio(cfg, plan.title)
    for sub in ("sheets", "lines", "keyframes", "shots"):
        (work / sub).mkdir(parents=True, exist_ok=True)
    takes = _takes(work)
    if retake:
        takes[retake] = takes.get(retake, 0) + 1
    for name, n in (use_take or {}).items():
        takes[name] = max(0, int(n))
    if retake or use_take:
        (work / "takes.json").write_text(json.dumps(takes, indent=1), encoding="utf-8")
    painted, notes = 0, []

    # Sheets: the places a painted shot is set in, and each character's portrait.
    for rel, inputs in _sheet_inputs(plan):
        out = work / rel
        if paint and not _stamp_ok(out, inputs):
            say(f"Anime Studio: painting the sheet {out.stem}")
            _reject(work, out)
            _paint(cfg, out, inputs["prompt"], inputs["seed"], SHEET, None, say)
            _stamp(out, inputs); painted += 1

    pieces, subs, t = [], [], float(F.TITLE_SECONDS)
    title_png = F.card([(plan.title, 64)], work / "title.png")
    pieces.append(work / "shots" / "000-title.mp4")
    F._still(cfg, title_png, F.TITLE_SECONDS, pieces[-1])
    for n, s in enumerate(plan.shots, 1):
        say(f"Anime Studio: shot {n} of {len(plan.shots)} ({s.name})")
        # Voices first: the lines decide the shot's length.
        parts = []
        for i, line in enumerate(s.lines):
            c = plan.cast.get(line.who)
            out = work / "lines" / f"{s.name}-{i:02d}.wav"
            inputs = {"say": line.say, "who": line.who,
                      "voice": ([c.pitch, c.speed] + ([c.speaker] if c.speaker else [])) if c
                      else [0, 1]}
            if not _stamp_ok(out, inputs):
                _reject(work, out)
                _stamp(out, inputs, seconds=speak_line(cfg, plan, line, out))
            parts.append(out)
        secs = [_wav_seconds(p) for p in parts]
        starts, length = layout(secs, s.seconds)
        sound = work / "lines" / f"{s.name}.wav"
        mix_lines(list(zip(parts, starts)), length, sound)
        for line, st, d in zip(s.lines, starts, secs):
            who = plan.cast[line.who].name if line.who in plan.cast else ""
            subs.append((t + st, d, (f"{who}: " if who and len(plan.cast) > 1 else "") + line.say))

        # The keyframe.
        if s.image:
            frame = Path(s.image).expanduser()
        else:
            frame = work / "keyframes" / f"{s.name}.png"
            sheet = work / "sheets" / f"place-{s.place}.png" if s.place else None
            take = takes.get(s.name, 0)
            inputs = _frame_inputs(work, plan, s, take)
            if not paint:
                frame = _card_for(plan, s, work / "keyframes" / f"{s.name}.card.png")
            elif not _stamp_ok(frame, inputs):
                say(f"Anime Studio: painting shot {s.name}"
                    + (f" (take {take + 1})" if take else ""))
                _reject(work, frame)
                ref = sheet if sheet and sheet.is_file() else None
                if ref is not None and "placed" in inputs:
                    ref = compose(work, plan, s, work / "keyframes" / f"{s.name}.layout.png")
                _paint(cfg, frame, inputs["prompt"], inputs["seed"],
                       FRAME if ref else SHEET, ref, say, inputs["strength"],
                       inputs.get("steps", STEPS))
                _stamp(frame, inputs); painted += 1

        piece = work / "shots" / f"{n:03d}-{s.name}.mp4"
        shot_video(cfg, frame, s.camera, length, sound, piece)
        pieces.append(piece)
        t += length

    cast_lines = [(f"{c.name}: Kokoro's {c.speaker}" + (f", {c.pitch:+g} semitones" if c.pitch else "")
                   if c.speaker else f"{c.name}: Nemo's voice, {c.pitch:+g} semitones", 26)
                  for c in plan.cast.values()]
    credits = F.card([(plan.title, 44), ("", 16), *cast_lines, ("", 16),
                      ("Painted by Nemo's Artist" if paint else "Cards by the Writer", 26),
                      ("Made in Nemo's Anime Studio", 26),
                      ("After makevoid's Make an Anime (MIT)", 22)], work / "credits.png")
    pieces.append(work / "shots" / "999-credits.mp4")
    F._still(cfg, credits, F.CREDITS_SECONDS, pieces[-1])
    total = t + F.CREDITS_SECONDS

    shelf = F.videos_shelf(cfg)
    shelf.mkdir(parents=True, exist_ok=True)
    film = shelf / f"{F._slug(plan.title)} anime.mp4"
    if music_path is not None:
        joined = work / "joined.mp4"
        F._join(cfg, pieces, joined)
        duck_music(cfg, joined, music_path, total, film, [(a, d) for a, d, _ in subs])
        joined.unlink(missing_ok=True)
        notes.append(f"music: {music_path.name}, ducked under the voices")
    else:
        F._join(cfg, pieces, film)
    srt = write_subtitles(subs, film.with_suffix(".srt"))
    took = time.time() - began
    timekeeper.record("film", "anime", took, True)
    notes.insert(0, f"{len(plan.shots)} shot(s), {total:.0f} s long, made in {took:.0f} s"
                 + (f"; {painted} picture(s) painted" if painted else "; nothing new to paint"))
    return Made(film, total, srt, notes)


MUSIC_DB = -14            # the score under the scene, before ducking
DUCK_DB = -12             # and this much lower while someone speaks
RAMP = 0.25               # seconds it takes to go down before a line and back up after


def duck_curve(spans: list[tuple[float, float]], duck_db: float = DUCK_DB,
               ramp: float = RAMP) -> str:
    """ffmpeg's volume expression for the score: 1 between lines, the duck
    gain during each (start, seconds) span, with straight ramps either side.
    The Studio laid the lines itself, so it knows when they are, and the
    duck is exact and the same every time; a compressor keyed by the voices
    follows how loud they happen to be. Measured (2026-11-28, a 200 Hz score,
    no voice, one 2 s span): 11.9 dB down for the 12 asked."""
    g = 10 ** (duck_db / 20.0)
    if not spans:
        return "1"
    parts = []
    for start, dur in spans:
        a, b = start, start + dur
        up = f"clip((t-{a - ramp:.3f})/{ramp},0,1)"         # 0 before the ramp, 1 at the line
        down = f"clip(({b + ramp:.3f}-t)/{ramp},0,1)"       # 1 to the line's end, 0 after
        parts.append(f"{up}*{down}")
    inside = parts[0]
    for p in parts[1:]:
        inside = f"max({inside},{p})"
    return f"1-{1 - g:.5f}*{inside}"


def duck_music(cfg, film: Path, music: Path, seconds: float, out: Path,
               spans: list[tuple[float, float]] | None = None) -> None:
    """The score looped to the film's length, faded out, and DUCK_DB lower
    during each line (spans: (start, seconds) in the film's time)."""
    from . import filmstudio as F
    fade = max(0.0, seconds - 3)
    curve = duck_curve(spans or [])
    graph = (f"[1:a]volume={MUSIC_DB}dB,atrim=0:{seconds:.3f},afade=t=out:st={fade:.3f}:d=3,"
             f"volume='{curve}':eval=frame,"
             f"aformat=sample_rates=44100:channel_layouts=stereo[m];"
             f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo[v];"
             f"[v][m]amix=inputs=2:normalize=0:duration=first[a]")
    F._run(cfg, ["-i", str(film), "-stream_loop", "-1", "-i", str(music),
                 "-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                 "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                 "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(out)])


def write_subtitles(subs: list[tuple[float, float, str]], out: Path) -> Path:
    from .filmstudio import _stamp as clock
    rows = []
    for n, (start, dur, text) in enumerate(subs, 1):
        rows += [str(n), f"{clock(start)} --> {clock(start + dur)}", text, ""]
    out.write_text("\n".join(rows), encoding="utf-8")
    return out


def find_music(cfg, name: str) -> Path | None:
    """The plan's music: a file, or a Music Room track by name."""
    if not name:
        return None
    p = Path(name).expanduser()
    if p.is_file():
        return p
    try:
        from . import music
        found = music.find(music.tracks(cfg), name)
        return found[0].path if found else None
    except Exception:            # an unreadable shelf: the check says it is missing
        return None
