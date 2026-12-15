"""Ask a department (owner, 2026-11-09: "Nemo needs input method in each department
as to what is needed to be done in each department, not being directed back to home
screen").

Every department has its own box. What is typed there is read HERE, by code (no
model: docs/design-rules.md 4d), and becomes ONE of:

  run       a `nemo` command the department already has (its own, tested), run in
            the department's bar with its words shown there
  design    a new Workshop project from the words, its brief drafted (the model)
  story     a story filed from the words and written (the model)
  window    the department's own window, with one of its controls lit (never
            pressed: casting to a television never happens unasked)
  say       an answer in words: what it did not understand, and what it can do

Nothing here sends the owner back to the home screen. A request a department
cannot take is answered there, with what it can do and, if another department
does that, which one; going there is the owner's choice.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Reply:
    kind: str                       # run, design, story, window, say
    say: str = ""                   # what the department says first
    argv: list[str] = field(default_factory=list)   # run: nemo's arguments
    button: str = ""                # window: the control to light ("" = just open it)
    text: str = ""                  # design, story: the owner's words


RUN, DESIGN, STORY, WINDOW, SAY = "run", "design", "story", "window", "say"


def _words(text: str) -> str:
    return " ".join(text.strip().split())


def _after(text: str, *verbs: str) -> str:
    """What follows the first of `verbs` (a word or phrase) in `text`, without
    a leading "the", "a", "my", or "called"; "" if none of them is there."""
    for v in verbs:
        m = re.search(rf"\b{v}\b\s*(.*)$", text, re.I)
        if m:
            rest = re.sub(r"^(?:(?:the|a|an|my|called|named|of|for|to)\s+)+", "", m.group(1).strip(),
                          flags=re.I)
            return rest.strip(" .?!\"'“”")
    return ""


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{w}\b", text, re.I) for w in words)


def _project(ctx) -> list[str]:
    p = (ctx or {}).get("project")
    return ["--project", p] if p else []


# --------------------------------------------------------------- departments
def _workshop(t, ctx):
    if _has(t, "floor", "flooring", "laminate", "plank", "planks", "skirting", "scotia"):
        return Reply(RUN, "The Woodworker plans it.", ["wood", t])
    if _has(t, "run", "carry on", "continue", "next step", "build it") and (ctx or {}).get("project"):
        return Reply(RUN, "Running the open project's steps.", [*_project(ctx), "run"])
    if _has(t, "status", "where is it", "how far"):
        return Reply(RUN, "", [*_project(ctx), "status"])
    if _has(t, "second opinion", "look again"):
        return Reply(RUN, "The Second Opinion looks at the wiring.", [*_project(ctx), "second"])
    if _has(t, "circuit board", "pcb"):
        return Reply(RUN, "The PCB Designer makes the board.", [*_project(ctx), "pcb"])
    return Reply(DESIGN, "A new project from your words; the Writer drafts its brief.", text=t)


def _computer_lab(t, ctx):
    if _has(t, "craft anything", "rebuild", "rebuilder"):
        if _has(t, "doctor", "check", "set up", "setup", "ready"):
            return Reply(RUN, "The Rebuilder asks Craft Anything how it is.", ["rebuild", "doctor"])
        return Reply(RUN, "The Rebuilder opens Craft Anything: your own signed-in agent builds.",
                     ["rebuild"])
    if not (ctx or {}).get("project"):
        return Reply(SAY, "Open a project first: the Computer Lab works on the open project's "
                          "firmware.")
    if _has(t, "guide", "explain", "pins"):
        return Reply(RUN, "The Writer writes the firmware guide.", [*_project(ctx), "guide"])
    if _has(t, "next model", "ahead", "load"):
        return Reply(RUN, "", [*_project(ctx), "ahead"])
    return Reply(RUN, "The Tester builds the firmware.", [*_project(ctx), "test"])


def _library(t, ctx):
    if _has(t, "look up", "lookup", "what is", "who was", "who is", "wikipedia"):
        what = _after(t, "look up", "lookup", "what is", "who was", "who is", "wikipedia")
        return Reply(RUN, "The Researcher looks it up.", ["lookup", what or t])
    if _has(t, "list", "my stories", "which stories"):
        return Reply(RUN, "", ["story", "list"])
    return Reply(STORY, "Filed as a story; the Writer plans and writes it.", text=t)


_SCIENCE_ACTIONS = ("convert", "solve", "simplify", "factor", "expand", "differentiate",
                    "integrate", "evaluate", "formula", "formulas", "stats")


def _science(t, ctx):
    low = t.lower()
    first = low.split()[0] if low.split() else ""
    if first in _SCIENCE_ACTIONS:
        rest = t.split(None, 1)[1] if len(t.split()) > 1 else ""
        if first == "convert":
            m = re.match(r"(.+?)\s+(?:to|in|into)\s+(.+)$", rest, re.I)
            return Reply(RUN, "", ["science", "convert", *(m.groups() if m else [rest])])
        if first == "formula":
            return Reply(RUN, "", ["science", "formula", *_formula_items(rest)])
        if first == "stats":
            return Reply(RUN, "", ["science", "stats", *re.findall(r"-?\d+(?:\.\d+)?", rest)])
        return Reply(RUN, "", ["science", first, rest] if rest else ["science", first])
    m = re.match(r"\s*(?:what is|how many|convert)?\s*(-?\d[\d.,]*\s*[^\d\s]+(?:/[^\s]+)?)\s+"
                 r"(?:to|in|into)\s+([^\s?]+)\s*\??$", t, re.I)
    if m:
        return Reply(RUN, "", ["science", "convert", m.group(1).replace(",", ""), m.group(2)])
    if "?" in t and "=" in t:
        return Reply(RUN, "", ["science", "formula", *_formula_items(t)])
    nums = re.findall(r"-?\d+(?:\.\d+)?", t)
    if _has(t, "mean", "average", "spread", "statistics", "stats") and len(nums) >= 2:
        return Reply(RUN, "", ["science", "stats", *nums])
    if "=" in t and re.search(r"[a-z]", t, re.I):
        return Reply(RUN, "", ["science", "solve", t])
    if re.fullmatch(r"[\d\s+\-*/^().,a-z]+", t, re.I) and re.search(r"\d", t):
        return Reply(RUN, "", ["science", "evaluate", t])
    return None


def _formula_items(text: str) -> list[str]:
    """'R=? V=5 V I=20 mA' -> ['R=?', 'V=5 V', 'I=20 mA'] (a value runs to the next name=)."""
    parts = re.split(r"\s+(?=[A-Za-z_]\w*\s*=)", text.strip())
    out = []
    for p in parts:
        p = re.sub(r"\s*=\s*", "=", p.strip(), count=1)
        if p.split("=", 1)[0] and not p.startswith("="):
            out.append(p)
    return out


def _comms(t, ctx):
    m = re.match(r"\s*(?:write\s+)?(?:a\s+)?(letter|email|e-mail|post)\s+(?:to\s+)?([^:]+?)\s*:\s*(.+)$",
                 t, re.I | re.S)
    if m:
        kind = "email" if m.group(1).lower().startswith("e") else m.group(1).lower()
        return Reply(RUN, "The Writer drafts it; nothing is sent.",
                     ["comms", kind, m.group(2).strip(), "--body", m.group(3).strip()])
    if _has(t, "letter", "email", "e-mail"):
        return Reply(SAY, "Say who it is to and what it says, after a colon: letter to Ann "
                          "Smith: thank you for the parts.")
    if _has(t, "open") and _after(t, "open"):
        return Reply(RUN, "", ["comms", "open", _after(t, "open")])
    if _has(t, "contacts", "address book"):
        return Reply(RUN, "", ["comms", "contacts"])
    if _has(t, "bookmarks", "sites"):
        return Reply(RUN, "", ["comms", "bookmarks"])
    if _has(t, "drafts"):
        return Reply(RUN, "", ["comms", "drafts"])
    return None


_KINDS = ("plaque", "box", "pot", "tag", "stand")


def _art_studio(t, ctx):
    if _has(t, "relief", "lithophane"):
        # A panel raised from a picture (nemo/relief.py; owner, 2026-11-18).
        litho = _has(t, "lithophane")
        pic = _after(t, "relief of", "relief from", "lithophane of", "lithophane from", "relief",
                     "lithophane")
        pic = re.split(r"\s+(?:\d+(?:\.\d+)?\s*(?:mm|cm)\b|at\s+\d|that is|which is)", pic, maxsplit=1)[0]
        pic = pic.strip(" .,'\"")
        if not pic:
            return Reply(SAY, "Which picture? Put it on the Storeroom's pictures shelf, then say "
                              "'a relief of <its name>' (or 'a lithophane of <its name>').")
        args = ["model", "relief", pic] + (["mode=lithophane"] if litho else [])
        m = re.search(r"(\d+(?:\.\d+)?)\s*(mm|cm)\s+(?:wide|across)", t, re.I)
        if m:
            args.append(f"width={float(m.group(1)) * (10 if m.group(2).lower() == 'cm' else 1):g}")
        return Reply(RUN, "The Designer raises it from the picture; the Editor checks it.", args)
    if _has(t, "render"):
        # Blender's picture of a model (nemo/blender.py; owner, 2026-12-15).
        name = _after(t, "render").strip(" .,'\"")
        name = re.sub(r"^(?:the|my)\s+|\s+in blender$", "", name, flags=re.I).strip()
        if not name:
            return Reply(SAY, "Which model? Say 'render <its name>' ('list' shows them).")
        return Reply(RUN, "The Renderer pictures it in Blender.", ["model", "render", name])
    kind = next((k for k in _KINDS if _has(t, k, k + "s")), "")
    if _has(t, "kinds", "what can you make"):
        return Reply(RUN, "", ["model", "kinds"])
    if _has(t, "list", "my models"):
        return Reply(RUN, "", ["model", "list"])
    if kind:
        said = re.search(r"(?:saying|reading|with the words?|that says)\s+[\"'“]?([^\"'”]+)",
                         t, re.I) or re.search(r"[\"“]([^\"”]+)[\"”]", t)
        letters = said.group(1).strip().upper() if said else ""
        name = f"{letters.title()} {kind.title()}" if letters else f"My {kind.title()}"
        args = ["model", "make", kind, name] + ([f"text={letters}"] if letters and kind in (
            "plaque", "tag") else [])
        for key, way in (("width", "wide|width"), ("height", "high|tall|height"),
                         ("depth", "deep|depth"), ("diameter", "across|diameter"),
                         ("thickness", "thick|thickness")):
            m = re.search(rf"(\d+(?:\.\d+)?)\s*mm\s+(?:{way})\b|\b(?:{way})\s*(?:of\s*)?"
                          rf"(\d+(?:\.\d+)?)", t, re.I)
            if m:
                args.append(f"{key}={m.group(1) or m.group(2)}")
        return Reply(RUN, "The Clerk sets it up; the Designer builds it; the Editor checks it.", args)
    if _has(t, "sculpture", "sculpt", "statue", "bust", "figurine", "figure", "3d model", "3d print",
            "model of", "carving"):
        # 2026-11-18, the owner asked for "a 3d sculpture of mona lisa": said plainly, not
        # "did not understand" (and never handed to the model, which cannot model a face).
        of = _after(t, "sculpture of", "statue of", "bust of", "figurine of", "figure of",
                    "model of", "carving of") or "<its name>"
        return Reply(SAY, "The Art Studio cannot sculpt a person, a face or a painting in the "
                          "round: a picture does not hold the far side or the depth. It can "
                          "make a relief, a panel raised from a picture like a carved plaque: "
                          "put the picture on the Storeroom's pictures shelf, then say "
                          f"'a relief of {of}'. Its Designer also builds simple shapes (" +
                          ", ".join(_KINDS) + "), and the Workshop's concepts know a few "
                          "objects by their parts (long guns, pistols, swords, lighthouses, "
                          "rockets, houses).")
    return None


def _printshop(t, ctx):
    if _has(t, "slice", "print"):
        name = _after(t, "slice", "print")
        if name:
            return Reply(RUN, "The Slicer slices it; Nemo never sends a print.", ["print", "slice", name])
    if _has(t, "list", "models", "what can"):
        return Reply(RUN, "", ["print", "list"])
    return None


def _anime(t):
    """The Anime Studio's words (2026-11-24; nemo/anime.py). None: not about anime."""
    if not _has(t, "anime"):
        return None
    if _has(t, "check"):
        return Reply(RUN, "The Anime Director checks the plan.",
                     ["anime", "check", _after(t, "anime", "check")])
    story = _after(t, "anime of", "anime from")
    if story:
        return Reply(RUN, "The Anime Director drafts a plan from it: read it, then check it.",
                     ["anime", "story", story])
    if _has(t, "new"):
        # The title as typed: "The Clockmaker" keeps its "The" (it is the plan's name).
        m = re.search(r"\bnew anime\s+(?:called\s+|named\s+)?(.+)$", t, re.I)
        title = m.group(1).strip(" .\"'“”") if m else _after(t, "anime", "new")
        return Reply(RUN, "The Anime Director writes a plan to change.", ["anime", "new", title])
    if _has(t, "make", "render") and _after(t, "anime"):
        return Reply(RUN, "The Anime Director makes it.", ["anime", "make", _after(t, "anime")])
    return Reply(RUN, "", ["anime", "list"])


def _film(t, ctx):
    said = _anime(t)
    if said is not None:
        return said
    if _has(t, "animate", "animation", "cartoon", "opentoonz", "render scene"):
        m = re.search(r"\b(?:render|scene)\s+(?:(?:the|my|scene)\s+)*(.+)$", t, re.I)
        scene = m.group(1).strip(" .\"'") if m else ""
        return Reply(RUN, "The Animator " + ("renders it." if scene else "opens OpenToonz."),
                     ["film", "animate", *([scene] if scene else [])])
    if _has(t, "edit", "cut", "trim", "filmcraft", "by hand"):
        # A film's own title may begin with "A" ("A Fox"): only "the"/"my" are dropped.
        m = re.search(r"\b(?:edit|cut|trim|open)\s+(?:(?:the|my)\s+)?(?:film\s+)?(.+)$", t, re.I)
        name = re.sub(r"\s+(?:by hand|in filmcraft)$", "", m.group(1).strip(" .\"'"),
                      flags=re.I) if m else ""
        if name:
            return Reply(RUN, "The Finishing Editor makes it a FilmCraft project.",
                         ["film", "edit", name])
    if _has(t, "list", "films"):
        return Reply(RUN, "", ["film", "list"])
    if _has(t, "plan"):
        return Reply(RUN, "The Director plans it.", ["film", "plan", _after(t, "plan", "film of")])
    name = _after(t, "film of", "film from", "make", "film")
    if name:
        return Reply(RUN, "The Director, Artist and Editor make it.", ["film", "make", name])
    return None


def _audio(t, ctx):
    if _has(t, "list", "listening shelf"):
        return Reply(RUN, "", ["audio", "list"])
    name = _after(t, "narrate", "read aloud", "audiobook of", "audiobook")
    if name:
        return Reply(RUN, "The Narrator reads it.", ["audio", "narrate", name])
    if _has(t, "record"):
        return Reply(WINDOW, "The Recorder is ready: press Record.", button="Record")
    if _has(t, "sound effect", "effects"):
        from . import soundfx
        named = next((n for n in soundfx.EFFECTS if _has(t, n)), None)
        if named:
            return Reply(RUN, "The Sound Engineer makes it.", ["audio", "effect", named])
        return Reply(RUN, "", ["audio", "effects"])
    return None


def _cast(t):
    return _has(t, "cast", "chromecast", "tv", "television")


def _theatre(t, ctx):
    if _cast(t):
        return Reply(WINDOW, "Choose what to cast and to which device, then press Cast: Nemo "
                             "never casts unasked.", button="Cast")
    if _has(t, "check"):
        return Reply(RUN, "", ["theatre", "check", _after(t, "check")])
    if _has(t, "play", "show", "watch"):
        return Reply(RUN, "The Projectionist plays it here.", ["theatre", "play",
                                                              _after(t, "play", "show", "watch")])
    if _has(t, "list", "videos", "pictures", "photos"):
        return Reply(RUN, "", ["theatre", "list"])
    return None


_SONG_ASK = re.compile(
    r"^\s*(?:please\s+)?(?:can you\s+|could you\s+)?(?:compose|write|make|create)\b\s*"
    r"(?:me\s+|us\s+)?(?:a\s+|an\s+|some\s+)?(?:new\s+)?(?:instrumental\s+)?"
    r"(?:(?:song|tune|piece|track)(?:\s+of\s+music)?|music)?\s*"
    r"(?:about|of|like|that is|which is|:)?\s*", re.I)
_SONG_WANTED = re.compile(r"\b(?:write|make|create)\b.*\b(?:song|tune|music|piece|track)\b", re.I)
_NO_WORDS = re.compile(r",?\s*\b(?:with\s+)?(?:no words|no singing|without words|"
                       r"without singing)\b", re.I)


def _song_brief(t: str) -> str:
    """What the song is to be like: the ask with its 'compose a song about' taken off."""
    rest = _SONG_ASK.sub("", t, count=1)
    rest = _NO_WORDS.sub("", rest)
    return rest.strip(" .?!\"'“”")


def _music(t, ctx):
    if _has(t, "master", "mastering", "mastered"):
        m = re.search(r"\bmaster(?:ing|ed)?\s+(?:(?:the|my)\s+)?(.+?)\s+(?:to sound like|like|"
                      r"against|with the reference|with)\s+(?:(?:the|my)\s+)?(.+)$", t, re.I)
        if m:
            return Reply(RUN, "The Mastering Engineer makes it sound like your reference.",
                         ["music", "master", m.group(1).strip(" .\"'"),
                          m.group(2).strip(" .\"'")])
        return Reply(SAY, "Say 'master <track> like <reference>': the reference is a finished "
                          "song whose sound you want; Nemo never fetches one.")
    if _has(t, "mix", "mixdown"):
        what = _after(t, "mixdown", "mix")
        if what:
            return Reply(RUN, "The Mix Engineer mixes the stems with SoundCraft.",
                         ["music", "mix", what, what])
    if _has(t, "compose", "composer") or (_SONG_WANTED.search(t) and not _has(t, "playlist")):
        what = _song_brief(t)
        if not what:
            return Reply(SAY, "Say what the song is like, e.g. its style, instruments and mood; "
                              "add 'instrumental' for no singing.")
        argv = ["music", "compose", what]
        if _has(t, "instrumental", "no words", "no singing", "without words"):
            argv.append("--instrumental")
        return Reply(RUN, "The Composer makes it here; minutes, not seconds.", argv)
    if _cast(t):
        return Reply(WINDOW, "Choose the tracks and a device, then press Cast: Nemo never "
                             "casts unasked.", button="Cast")
    if _has(t, "play"):
        return Reply(RUN, "The Player plays it.", ["music", "play", _after(t, "play")])
    if _has(t, "list", "tracks", "albums", "what music"):
        return Reply(RUN, "", ["music", "list"])
    return None


def _gaming(t, ctx):
    if _has(t, "play"):
        return Reply(RUN, "The Attendant starts it.", ["games", "play", _after(t, "play")])
    if _has(t, "emulators", "consoles"):
        return Reply(RUN, "", ["games", "emulators"])
    if _has(t, "list", "games", "what games"):
        return Reply(RUN, "", ["games", "list"])
    return None


def _home(t, ctx):
    if _has(t, "look around", "survey", "scan", "find devices", "what is on"):
        return Reply(RUN, "The Surveyor listens to the network; it contacts nothing.",
                     ["home", "survey"])
    if _has(t, "list", "devices"):
        return Reply(RUN, "", ["home", "list"])
    return None


def _bench(t, ctx):
    if _has(t, "ports", "plugged", "boards"):
        return Reply(RUN, "", ["bench", "ports"])
    if not (ctx or {}).get("project"):
        return Reply(SAY, "Open a project first: the Test Bench flashes and listens to the open "
                          "project's board.")
    if _has(t, "flash", "upload", "program it"):
        return Reply(RUN, "The Flasher puts the firmware on the board.",
                     [*_project(ctx), "bench", "flash"])
    if _has(t, "listen", "monitor", "serial"):
        return Reply(RUN, "The Serial Monitor listens for 10 s.", [*_project(ctx), "bench", "listen"])
    return None


def _storeroom(t, ctx):
    m = re.match(r"\s*(add|take|remove|use|used)\s+(?:(\d+)\s+)?(.+?)(?:\s+(?:in|on|from|at)\s+(.+))?$",
                 t, re.I)
    if m:
        verb = {"use": "take", "used": "take"}.get(m.group(1).lower(), m.group(1).lower())
        args = ["store", verb, m.group(3).strip()]
        if m.group(2) and verb != "remove":
            args += ["--qty", m.group(2)]
        if m.group(4) and verb == "add":
            args += ["--where", m.group(4).strip()]
        return Reply(RUN, "", args)
    if _has(t, "space", "room left", "how full"):
        return Reply(RUN, "", ["store", "space"])
    if _has(t, "drives", "usb"):
        return Reply(RUN, "", ["store", "drives"])
    if _has(t, "list", "what do i have", "stock", "parts"):
        return Reply(RUN, "", ["store", "list"])
    return None


def _doctors(t, ctx):
    if _has(t, "notes", "case notes"):
        return Reply(RUN, "", ["clinic", "notes"])
    if _has(t, "report"):
        return Reply(RUN, "", ["clinic", "report"])
    return Reply(RUN, "The Doctors look; nothing is changed.", ["clinic"])


def _studio(t, ctx):
    if _has(t, "kinds", "what kinds", "what can you make"):
        return Reply(RUN, "", ["studio", "kinds"])
    if re.match(r"\s*(?:list|my games|which games|what games)\b", t, re.I):
        return Reply(RUN, "", ["studio", "list"])
    if re.match(r"\s*(?:play|open)\s+\S", t, re.I):
        return Reply(RUN, "The game opens in its own window.", ["studio", "play", _after(t, "play", "open")])
    if re.match(r"\s*(?:check|test)\s+\S", t, re.I):
        return Reply(RUN, "The Tester runs it with no window.", ["studio", "check", _after(t, "check", "test")])
    return Reply(RUN, "Your idea: the Designer reads it, the Level Designer and Programmer build "
                      "it, the Tester runs it.", ["studio", "new", t])


HANDLERS = {"workshop": _workshop, "computer_lab": _computer_lab, "library": _library,
            "science": _science, "comms": _comms, "art_studio": _art_studio,
            "printshop": _printshop, "film": _film, "audio": _audio, "theatre": _theatre,
            "music": _music, "gaming": _gaming, "home": _home, "bench": _bench,
            "storeroom": _storeroom, "doctors": _doctors, "studio": _studio}

# What each department says it can do, when it does not understand (examples are
# the shape of a request, not answers: docs/design-rules.md 4b does not apply, no model reads them).
CAN_DO = {
    "workshop": "describe a thing to build; 'flooring 4.2 x 3.6 m'; 'run'; 'second opinion'",
    "computer_lab": "'build the firmware'; 'write the guide'; 'craft anything'",
    "library": "describe a story; 'look up <words>'; 'list'",
    "science": "'100 F to C'; 'solve x**2 = 9'; 'R=? V=5 V I=20 mA'; 'mean of 3 5 7'",
    "comms": "'letter to <name>: <words>'; 'email <name>: <words>'; 'open <site>'; 'contacts'",
    "art_studio": "'a tag saying SHED'; 'a box 80 mm wide'; 'a relief of <picture>'; 'kinds'; 'list'",
    "printshop": "'slice <model>'; 'list'",
    "film": "'make a film of <story>'; 'plan <story>'; 'edit <film> by hand'; 'animate'; "
            "'render scene <scene>'; 'make an anime of <story>'; 'new anime <title>'; "
            "'check anime <title>'; 'make the anime <title>'; 'list'",
    "audio": "'narrate <story>'; 'record'; 'list'",
    "theatre": "'play <video>'; 'check <video>'; 'cast'; 'list'",
    "music": "'compose a song about <what>'; 'play <track>'; 'mix <stems folder>'; "
             "'master <track> like <reference>'; "
             "'cast'; 'list'",
    "gaming": "'play <game>'; 'list'; 'emulators'",
    "home": "'look around'; 'list'",
    "bench": "'flash it'; 'listen'; 'ports'",
    "storeroom": "'add 10 resistors in drawer 2'; 'take 2 resistors'; 'list'; 'space'",
    "doctors": "'see me'; 'notes'; 'report'",
    "studio": "your game idea ('a platformer where you play a fox who collects berries'); "
              "'play <game>'; 'check <game>'; 'list'",
}


# D291 (2026-11-22, a self-hosted video call and multi-streaming app proposal, Nemo first): no
# department builds software of that kind. Home sent it to the Theatre ("video"), the Theatre
# did not understand it, the Film Studio and Communications sent it back to the Theatre, and
# the Game Studio would have tried to build it as a game. Said once, plainly, wherever asked.
_SOFTWARE = re.compile(r"\b(?:self[- ]hosted|multi-?stream\w*|webinar|video[- ]call\w*|"
                       r"video[- ]conferenc\w*|streamyard|web[- ]?app|website|saas|mobile app|"
                       r"desktop app|phone app|software|apps?|application)\b", re.I)
_SOFTWARE_SURE = re.compile(r"\b(?:apps?|application|software|self[- ]hosted|proposal|platform)\b",
                            re.I)
_HARDWARE = re.compile(r"\b(?:esp32|arduino|pico|board|sensor|sensors|battery|led|leds|motor|"
                       r"servo|speaker|relay|rfid|enclosure|3d print\w*|solder\w*|circuit)\b", re.I)
SOFTWARE_SAY = ("That asks for a software app, and no department here builds one: Nemo makes "
                "hardware projects and their firmware, games in Godot, and films, music, books "
                "and pictures from your own files, and it will not guess at an app. What can "
                "help: the Film Studio's Finishing Editor and the Music Room's Mix Engineer edit "
                "what such an app records; the Computer Lab's Rebuilder (Craft Anything) can "
                "study an existing app you may examine and have your own coding agent build your "
                "version.")


def software_app(t: str) -> bool:
    """Does `t` ask for a software app to be built (not a hardware project with an app beside
    it, and not a short command such as "play the webinar recording")?"""
    if not _SOFTWARE.search(t) or _HARDWARE.search(t):
        return False
    return len(t.split()) >= 12 or bool(_SOFTWARE_SURE.search(t))


def answer(key: str, text: str, ctx: dict | None = None) -> Reply:
    """What the department `key` does with the owner's `text`."""
    t = _words(text)
    if not t:
        return Reply(SAY, "Type what you would like done here: " + CAN_DO.get(key, "") + ".")
    if software_app(t):
        return Reply(SAY, SOFTWARE_SAY)
    handler = HANDLERS.get(key)
    got = handler(t, ctx) if handler else None
    if got is not None:
        return got
    from .gui import prompt_logic as L
    elsewhere, matched = L.department_for(t)
    hint = ""
    # Only when words matched: with none, department_for falls back to the Workshop.
    if matched and elsewhere != key:
        hint = f" That sounds like work for {called(elsewhere)}."
    here = called(key)
    return Reply(SAY, f"{here[0].upper() + here[1:]} did not understand that.{hint} Here you "
                      f"can say: {CAN_DO.get(key, 'what you would like')}.")


PLACES = ("library", "art_studio", "workshop", "computer_lab", "storeroom", "theatre", "music",
          "bench", "printshop", "film", "studio")


def called(key: str) -> str:
    """A department as a sentence names it: 'the Print Shop', 'Science'."""
    from .staff import DEPARTMENTS
    name = DEPARTMENTS[key].name if key in DEPARTMENTS else key
    return f"the {name}" if key in PLACES else name
