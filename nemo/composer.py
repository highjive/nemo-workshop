"""The Music Room's Composer (owner 2026-12-06: "look into music generation", then "build
the composer and test on laptop"). Describe a song, give its words or leave them to it
(or ask for none), and it is made here, on this computer: nothing leaves the machine.

The engine is acestep.cpp (ServeurpersoCom, MIT), ACE-Step 1.5 (ACE Studio and StepFun,
MIT) in GGML C++, built by Nemo from a pinned commit with one patch (install/acestep:
build-ace.cmd on Windows, install/linux/build-ace.sh on NemoIso): threads.patch lets Nemo
set the thread count (ACE_THREADS); the engine's own choice is half the logical CPUs, ONE
thread on the AH531's two-core Pentium. Every CPU generation's ggml-cpu library is built
and the engine picks the best when it runs (sse42 on a CPU without AVX).

Two programs, run one after the other in a work folder:
  ace-lm     the 1.7B planner: from the description it writes a fuller one, the tempo,
             key and metre, words where it was asked to, and the song's audio codes
  ace-synth  the turbo DiT (8 steps) and the VAE: the codes into 48 kHz stereo sound
Measured on the desktop's CPU (i5-12400F, 6 threads, 2026-12-06): a 30 s song in 91 s
(planner 24 s, sound 67 s); Whisper heard a sung verse back word for word but one.

The song goes to <music shelf>/composed/<name>.wav with <name>.json (what was asked, what
the planner chose, both seeds, the times, the engine's commit): with the same seeds it can
be made again. Nothing is ever overwritten. No model writes this module's files: code
writes the request, runs the two programs and checks the sound (its length, not silent)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path

ENGINE_REPO = "https://github.com/ServeurpersoCom/acestep.cpp"
ENGINE_COMMIT = "973517be024ff8b6bbd50e0adc9e308ab2ed71b3"      # 2026-11-17
GGML_COMMIT = "ef4555b7aede4467a5de803b103615e0a5f30dd8"        # its ggml submodule then

# The four model files, from Serveurperso/ACE-Step-1.5-GGUF (MIT): name -> (url, sha256,
# bytes); the hashes are Hugging Face's own (its LFS oids), and the files fetched on
# 2026-12-06 matched them. The 1.7B planner, not the 4B: half the reading on the laptop.
_HF = "https://huggingface.co/Serveurperso/ACE-Step-1.5-GGUF/resolve/main/"
SOURCES = {
    "Qwen3-Embedding-0.6B-Q8_0.gguf": (
        _HF + "Qwen3-Embedding-0.6B-Q8_0.gguf",
        "972f23255e46adfe744a0eb9a0039f3c63988f65753b0968d776e8b27168c321", 784144960),
    "acestep-5Hz-lm-1.7B-Q8_0.gguf": (
        _HF + "acestep-5Hz-lm-1.7B-Q8_0.gguf",
        "726f99a82f050b32ebc5c5e36acaa9d7acd06bfe5e579a62b00e0d0d6d0b7ec6", 1975837568),
    "acestep-v15-turbo-Q8_0.gguf": (
        _HF + "acestep-v15-turbo-Q8_0.gguf",
        "288f708a61cfc241013a98a62f98ba331f83fe34d0d3559acdd9b0f6a2f7cd6b", 2549528000),
    "vae-BF16.gguf": (
        _HF + "vae-BF16.gguf",
        "0599862ac5d15cd308e1d2e368373aea6c02e25ebd1737ad4a4562a0901b0ef8", 337420928),
}
# Who made what (credits.py lists them).
CREDITS = (
    ("acestep.cpp", "the Composer's engine", "ServeurpersoCom and the project's contributors",
     "MIT", ENGINE_REPO),
    ("ACE-Step 1.5", "the Composer's music model", "ACE Studio and StepFun; the GGUF files by "
     "Serveurperso", "MIT", "https://huggingface.co/ACE-Step/Ace-Step1.5"),
    ("Qwen3-Embedding-0.6B", "reads the Composer's description", "the Qwen team (Alibaba Cloud)",
     "Apache-2.0", "https://huggingface.co/Qwen/Qwen3-Embedding-0.6B"),
)

SECONDS = (10, 240)        # the engine takes 10-600; 240 is a choice: minutes on the laptop
DEFAULT_SECONDS = 30
STEPS = 8                  # the turbo model's own number of steps
INSTRUMENTAL = "[Instrumental]"
LENGTH_SLACK = 1.5         # seconds the sound may differ from what was asked (29.6 for 30)
SILENT_DB = -50.0          # quieter than this all through = no song
RAM_MB = 2400              # one model at a time: the planner is the largest, 1.9 GB on disk
FOLDER = "composed"


class ComposerError(RuntimeError):
    """For the owner: why no song was made, and what to do."""


@dataclass
class Song:
    path: Path
    about: dict


def _exe(name: str) -> str:
    return name + (".exe" if sys.platform.startswith("win") else "")


def engine_homes(cfg=None) -> list[Path]:
    """Where the engine may be: paths.composer, else beside NemoDoc's prefix (Windows) or
    in the image (NemoIso)."""
    out = []
    configured = cfg.get("paths.composer") if cfg is not None else None
    if configured:
        out.append(Path(str(configured)).expanduser())
    if sys.platform.startswith("win"):
        out.append(Path("C:/Nemo/tools/acestep/bin"))
    else:
        out.append(Path("/opt/nemo/acestep/bin"))
    return out


def model_homes(cfg=None) -> list[Path]:
    """Where the four model files may be. On NemoIso the boot stick is read in place (5.6
    GB would not fit in RAM beside a model), and so is the copy nemodoc links from a
    Windows disk."""
    out = []
    configured = cfg.get("paths.music_models") if cfg is not None else None
    if configured:
        out.append(Path(str(configured)).expanduser())
    if sys.platform.startswith("win"):
        out.append(Path("C:/Nemo/models/music"))
    else:
        out += [Path("/opt/nemo/acestep/models"), Path("/run/live/medium/Nemo/models/music")]
    return out


def engine(cfg=None) -> Path | None:
    """The folder holding ace-lm and ace-synth, or None."""
    return next((d for d in engine_homes(cfg)
                 if (d / _exe("ace-lm")).is_file() and (d / _exe("ace-synth")).is_file()), None)


def models(cfg=None) -> Path | None:
    """The first folder holding all four model files at their right sizes, or None. The
    size is checked here (cheap); the hashes when they are fetched."""
    for d in model_homes(cfg):
        try:
            if all((d / n).is_file() and (d / n).stat().st_size == size
                   for n, (_u, _h, size) in SOURCES.items()):
                return d
        except OSError:
            continue
    return None


def missing(cfg=None) -> str:
    """What is not installed, said for the owner; '' when all is."""
    said = []
    if engine(cfg) is None:
        said.append("its engine (acestep.cpp: ace-lm and ace-synth) is not in "
                    + " or ".join(str(d) for d in engine_homes(cfg))
                    + (": install\\acestep\\build-ace.cmd builds it" if sys.platform.startswith("win")
                       else ": this image was built without it (build-ace.sh)"))
    if models(cfg) is None:
        said.append("its four model files (5.6 GB) are not in "
                    + " or ".join(str(d) for d in model_homes(cfg))
                    + ("" if sys.platform.startswith("win") else
                       " (nemodoc links them from C:\\Nemo\\models\\music on a Windows disk)"))
    return "; ".join(said)


def threads() -> int:
    """All of a small CPU (the B960 has two cores and no SMT: the engine alone would take
    one); half of a larger one, where the second half is hyperthreads sharing the same
    units, as the engine's authors found. A choice; ACE_THREADS set by hand wins."""
    if os.environ.get("ACE_THREADS", "").isdigit() and int(os.environ["ACE_THREADS"]) > 0:
        return int(os.environ["ACE_THREADS"])
    n = os.cpu_count() or 1
    return n if n <= 4 else n // 2


def _safe(name: str) -> str:
    return re.sub(r"[^\w\- ]+", "", name).strip()[:60].strip()


def name_for(caption: str) -> str:
    """A file name from the description's first words."""
    words = re.findall(r"[A-Za-z0-9']+", caption)[:5]
    return _safe(" ".join(words).replace("'", "")) or "song"


def _free(folder: Path, stem: str) -> str:
    n, out = 1, stem
    while (folder / f"{out}.wav").exists() or (folder / f"{out}.json").exists():
        n += 1
        out = f"{stem} ({n})"
    return out


def request(caption: str, lyrics: str | None, seconds: int, seed: int = -1,
            lm_seed: int = -1, instrumental: bool = False) -> dict:
    """The engine's request (its AceRequest JSON). Words: given -> sung; instrumental ->
    none; neither -> the planner writes them. Model names are left empty: with one file
    of each kind the engine takes it (a name without .gguf, as its docs say, was refused)."""
    caption = (caption or "").strip()
    if not caption:
        raise ComposerError("say what the song is like: its style, instruments, voice, mood")
    lo, hi = SECONDS
    if not lo <= int(seconds) <= hi:
        raise ComposerError(f"a song is {lo} to {hi} seconds long here, not {seconds}")
    if instrumental and (lyrics or "").strip():
        raise ComposerError("words were given for a song asked to have none")
    words = INSTRUMENTAL if instrumental else (lyrics or "").strip()
    out = {"caption": caption, "lyrics": words, "duration": int(seconds),
           "inference_steps": STEPS, "seed": int(seed), "output_format": "wav16",
           "lm_model": "", "synth_model": ""}
    if int(lm_seed) >= 0:
        out["lm_seed"] = int(lm_seed)
    if words != INSTRUMENTAL:
        out["vocal_language"] = "en"
    return out


def measure(path: Path) -> tuple[float, float]:
    """(seconds, loudness in dBFS RMS) of a 16-bit WAV, by the standard library."""
    import array
    import math
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ComposerError(f"{path.name} is not 16-bit sound")
        frames = w.getnframes()
        seconds = frames / float(w.getframerate())
        data = array.array("h", w.readframes(frames))
    if sys.byteorder != "little":
        data.byteswap()
    if not data:
        return seconds, -120.0
    step = max(1, len(data) // 400000)           # a sample of it is enough to judge
    picked = data[::step]
    rms = math.sqrt(sum(x * x for x in picked) / len(picked)) / 32768.0
    return seconds, (20 * math.log10(rms) if rms > 0 else -120.0)


def cut_long(path: Path, seconds: float, fade_s: float = 1.5) -> None:
    """D323: a song planned longer than asked ends where it was asked to, fading out."""
    import array
    with wave.open(str(path), "rb") as w:
        rate, wide, keep = w.getframerate(), w.getnchannels(), int(seconds * w.getframerate())
        if w.getsampwidth() != 2 or w.getnframes() <= keep + LENGTH_SLACK * rate:
            return
        shape, data = w.getparams(), array.array("h", w.readframes(keep))
    fade = min(len(data), int(fade_s * rate) * wide)
    if sys.byteorder != "little":
        data.byteswap()
    for i in range(fade):
        data[-1 - i] = int(data[-1 - i] * i / fade)
    if sys.byteorder != "little":
        data.byteswap()
    with wave.open(str(path), "wb") as w:
        w.setparams(shape)
        w.writeframes(data.tobytes())


def check(path: Path, seconds: int) -> list[str]:
    """What is wrong with a made song ([] = nothing)."""
    try:
        got, db = measure(path)
    except (OSError, EOFError, wave.Error, ComposerError) as exc:
        return [f"the sound file could not be read ({exc})"]
    faults = []
    if abs(got - seconds) > LENGTH_SLACK:
        faults.append(f"it is {got:.1f} s long, not {seconds} s")
    if db < SILENT_DB:
        faults.append(f"it is silent ({db:.0f} dBFS)")
    return faults


def _run(argv: list[str], cwd: Path, log: Path, timeout: float) -> int:
    env = dict(os.environ, ACE_THREADS=str(threads()))
    with log.open("w", encoding="utf-8", errors="replace") as f:
        try:
            return subprocess.run(argv, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=env,
                                  timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            f.write(f"\nNemo: stopped after {timeout:.0f} s\n")
            return -1


def _tail(log: Path, n: int = 4) -> str:
    try:
        lines = [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines() if l]
    except OSError:
        return ""
    return " | ".join(lines[-n:])


def timeout_for(seconds: int) -> float:
    """Generous: the laptop has not been measured (a 30 s song took 91 s on the desktop's
    CPU). Two hours, and a minute more for every second of song."""
    return 7200.0 + 60.0 * seconds


def compose(cfg, caption: str, lyrics: str | None = None, seconds: int = DEFAULT_SECONDS,
            name: str = "", seed: int = -1, lm_seed: int = -1, instrumental: bool = False,
            say=print) -> Song:
    """Make one song on the music shelf; its path and what it is."""
    from . import music, timekeeper
    req = request(caption, lyrics, seconds, seed, lm_seed, instrumental)
    gone = missing(cfg)
    if gone:
        raise ComposerError(f"the Composer cannot work yet: {gone}")
    bin_dir, model_dir = engine(cfg), models(cfg)
    out = music.shelf(cfg) / FOLDER
    out.mkdir(parents=True, exist_ok=True)
    stem = _free(out, _safe(name) or name_for(caption))
    work = out / f".work-{stem}"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    (work / "request.json").write_text(json.dumps(req, indent=2), encoding="utf-8")
    times = {}
    with timekeeper.Timer("music", "compose a song") as t:
        try:
            say(f"Composer: planning the song ({threads()} threads)...")
            began = time.time()
            rc = _run([str(bin_dir / _exe("ace-lm")), "--models", str(model_dir),
                       "--request", "request.json", "--device", "CPU"],
                      work, work / "plan.log", timeout_for(seconds))
            times["plan_s"] = round(time.time() - began, 1)
            planned = work / "request0.json"
            if rc != 0 or not planned.is_file():
                raise ComposerError(f"the planner stopped (code {rc}): {_tail(work / 'plan.log')}")
            plan = json.loads(planned.read_text(encoding="utf-8"))
            say(f"Composer: planned in {times['plan_s']:.0f} s "
                f"({plan.get('bpm', '?')} bpm, {plan.get('keyscale', '?')}); making the sound...")
            began = time.time()
            rc = _run([str(bin_dir / _exe("ace-synth")), "--models", str(model_dir),
                       "--request", "request0.json", "--device", "CPU"],
                      work, work / "sound.log", timeout_for(seconds))
            times["sound_s"] = round(time.time() - began, 1)
            made = work / "request00.wav"
            if rc != 0 or not made.is_file():
                raise ComposerError(f"the sound stage stopped (code {rc}): "
                                    f"{_tail(work / 'sound.log')}")
            try:
                cut_long(made, seconds)
            except (OSError, EOFError, wave.Error):
                pass                                    # check() says what is wrong with it
            faults = check(made, int(seconds))
            if faults:
                raise ComposerError("the song came out wrong: " + "; ".join(faults)
                                    + f" (kept for a look in {work})")
        except BaseException:
            t.ok = False
            raise
    length, db = measure(made)
    about = {
        "asked": {k: req[k] for k in ("caption", "lyrics", "duration")},
        "planned": {k: plan.get(k) for k in ("caption", "lyrics", "bpm", "keyscale",
                                              "timesignature", "vocal_language")},
        "seed": plan.get("seed"), "lm_seed": plan.get("lm_seed"),
        "seconds": round(length, 2), "loudness_dbfs": round(db, 1),
        "threads": threads(), **times,
        "engine": ENGINE_COMMIT, "models": sorted(SOURCES),
        "made": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    wav = out / f"{stem}.wav"
    shutil.move(str(made), str(wav))
    (out / f"{stem}.json").write_text(json.dumps(about, indent=2, ensure_ascii=False),
                                      encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    return Song(wav, about)


def again(cfg, about_file: Path, say=print) -> Song:
    """Make a kept song again from its .json: the same words, seeds and length. Not
    promised to be the same to the sample: the CPU's own arithmetic may differ."""
    a = json.loads(Path(about_file).read_text(encoding="utf-8"))
    asked = a["asked"]
    instrumental = asked.get("lyrics") == INSTRUMENTAL
    return compose(cfg, asked["caption"], None if instrumental else asked.get("lyrics") or None,
                   int(asked["duration"]), name=Path(about_file).stem + " again",
                   seed=int(a.get("seed", -1)), lm_seed=int(a.get("lm_seed", -1)),
                   instrumental=instrumental, say=say)


def songs(cfg) -> list[Path]:
    from . import music
    d = music.shelf(cfg) / FOLDER
    return sorted(d.glob("*.wav")) if d.is_dir() else []
