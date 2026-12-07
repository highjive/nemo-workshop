"""Nemo's own voice (owner, 2026-12-05: "find a better voice that runs in nemo
alone", then "continue with best recommendations" after a trial).

Two neural voices that ship with Nemo and sound the same on Windows and
NemoIso, run by sherpa-onnx (k2-fsa, Apache-2.0) on the CPU, offline:

  live      Kitten nano v0.8 (int8, 31 MB, Apache-2.0), a woman's voice: what
            Nemo says as it works. Measured on the desktop with two threads:
            0.26 s to make a second of speech, 214-231 MB.
  narrator  Kokoro v1.0 (int8, 132 MB, Apache-2.0), George, a British man: the
            Narrator, the Film and Anime Studios, written to WAV files, where
            time matters less. 0.95 s for a second of speech there.

Both said "ESP32", "240 milliamps" and "3.3 volt" as Nemo's own Whisper heard
them, word for word, as did the system voices; and both ran, and said the same,
under QEMU as a Sandy Bridge without AVX (the AH531's B960). Their speed on the
AH531 itself is not measured: several times slower than above is expected,
which is why Kokoro narrates (to a file) and Kitten speaks live.

sherpa-onnx is pinned at 1.13.8 (data/voice-requirements.txt, by hash): 2.0
removed espeak-ng, and then a voice says only the words in its dictionary.
Each model folder carries its own espeak-ng-data (GPL-3).

Where either is missing (not installed, NEMO_NEURAL_VOICE=off, the test
sandbox), nemo/voice.py speaks with the system's voice as before: Hazel on
Windows, espeak-ng on NemoIso. The narrator falls back to the live voice.

Run as `python -m nemo.neural_voice <role> <speed step>` with the words on
standard input (never the command line), it speaks them, or with NEMO_WAV set
writes them to that file. nemo/voice.py starts it so, one at a time. With
NEMO_SPEAKER set (a Kokoro speaker's name, CAST_VOICES), the narrator speaks in
that voice: an anime's characters each have one (2026-12-07). Where Kokoro is
missing that is refused (5), never said in another voice.
"""
from __future__ import annotations

import array
import importlib.util
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

VERSION = "1.13.8"
REQUIREMENTS = Path(__file__).parent / "data" / "voice-requirements.txt"
# PyPI's own sha256 for each wheel Nemo allows (2026-12-05): Windows (Nemo's venv,
# Python 3.14) and NemoIso (Debian 13, Python 3.13), and the shared core.
WHEELS = {
    "sherpa_onnx-1.13.8-cp314-cp314-win_amd64.whl":
        (2353481, "1ced230bdd02f4d50106ce5c41e5f9142b45248e67ca532c84439d0475932bb8"),
    "sherpa_onnx-1.13.8-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
        (4403669, "97309e4b5d9850490085da61e35b0fca002a39ec9da93cd9e21d2d0dcc1cc62a"),
    "sherpa_onnx-1.13.8-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
        (4401242, "0e5d870fb0648befb94e260c11de4cf4b293b2a90a63e3a6a2869be698927bc4"),
    "sherpa_onnx-1.13.8-cp313-cp313-win_amd64.whl":
        (2288187, "195455d8d6cc49f616e9d459b7d08f10a32daf2ddcbe90d4d479a8ba9aab28bf"),
    "sherpa_onnx_core-1.13.8-py3-none-win_amd64.whl":
        (16903581, "5579e80196d516e6dae23c8f629292ce3142ab8869925d32b94612fd86f93733"),
    "sherpa_onnx_core-1.13.8-py3-none-manylinux2014_x86_64.whl":
        (10642497, "4da90acf435373d7b2ba9cc0be806e7e274d28f63f5780880b5dea6721626e36"),
}
# The two voices: (archive, bytes, GitHub's sha256, the folder it unpacks to).
MODELS = {
    "kitten": ("kitten-nano-en-v0_8-int8.tar.bz2", 31220690,
               "6fa5be852612ce761094ba74ee6123b4fc4acfefa79bf64dc63acae4a83af2fd",
               "kitten-nano-en-v0_8-int8"),
    "kokoro": ("kokoro-int8-multi-lang-v1_0.tar.bz2", 132353410,
               "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653",
               "kokoro-int8-multi-lang-v1_0"),
}
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{file}"
# role: (model, speaker id, what it is). Kitten's 1 is "expr-voice-2-f", Kokoro's
# 26 "bm_george" (the names are in each model's own metadata).
ROLES = {"live": ("kitten", 1, "Kitten, a woman's voice"),
         "narrator": ("kokoro", 26, "Kokoro's George, a British man")}
# Where NemoDoc puts them (<prefix>\models\voice; the venv is <prefix>\venv), C:\Nemo's
# own, NemoIso's (/opt/nemo/voice), or the user's.
_PREFIX = Path(sys.executable).resolve().parent.parent.parent
HOMES = (_PREFIX / "models" / "voice", Path(r"C:\Nemo\models\voice"), Path("/opt/nemo/voice"),
         Path.home() / ".nemo" / "models" / "voice")
# Kokoro v1.0's English speakers: name -> id, from the model's own metadata
# (speaker2id in model.int8.onnx, read 2026-12-07; a test reads it again where the
# model is). bm_george (26) is the narrator.
KOKORO_SPEAKERS = {
    "af_alloy": 0, "af_aoede": 1, "af_bella": 2, "af_heart": 3, "af_jessica": 4, "af_kore": 5,
    "af_nicole": 6, "af_nova": 7, "af_river": 8, "af_sarah": 9, "af_sky": 10,
    "am_adam": 11, "am_echo": 12, "am_eric": 13, "am_fenrir": 14, "am_liam": 15, "am_michael": 16,
    "am_onyx": 17, "am_puck": 18, "am_santa": 19,
    "bf_alice": 20, "bf_emma": 21, "bf_isabella": 22, "bf_lily": 23,
    "bm_daniel": 24, "bm_fable": 25, "bm_george": 26, "bm_lewis": 27,
}
# A character's voice (owner 2026-12-07, "do both": a voice each, not Nemo's pitched).
# The narrator's accent first (British), then by the makers' own "Overall Grade"
# (hexgrad/Kokoro-82M VOICES.md, read 2026-12-07: bf_emma B-, bf_isabella C, af_bella A-,
# af_nicole B-, af_sarah/af_kore/af_aoede C+; bm_fable C, bm_lewis D+, bm_daniel D,
# am_michael/am_fenrir/am_puck C+). Grades D- to F+ (am_adam, am_santa) are left out.
CAST_VOICES = {
    "she": ("bf_emma", "bf_isabella", "af_bella", "af_nicole", "af_sarah", "af_kore", "af_aoede",
            "bf_alice", "bf_lily"),
    "he": ("bm_fable", "bm_lewis", "am_michael", "am_fenrir", "am_puck", "bm_daniel", "am_eric",
           "am_liam", "am_echo"),
}
THREADS = max(1, min(4, os.cpu_count() or 2))
SPEED_STEP = 0.1          # voice.py's rate steps -3..3 are speeds 0.7..1.3


def speed(step) -> float:
    try:
        return round(1.0 + SPEED_STEP * int(step), 2)
    except (TypeError, ValueError):
        return 1.0


def engine_ready() -> bool:
    """sherpa-onnx importable here, and not turned off (NEMO_NEURAL_VOICE=off)."""
    if os.environ.get("NEMO_NEURAL_VOICE", "").lower() == "off":
        return False
    return importlib.util.find_spec("sherpa_onnx") is not None


def folder(model: str) -> Path | None:
    """The unpacked model, where NemoDoc (Windows) or build-iso (NemoIso) puts it."""
    name = MODELS[model][3]
    for home in HOMES:
        d = home / name
        if (d / "model.int8.onnx").is_file() and (d / "tokens.txt").is_file():
            return d
    return None


def choose(role: str) -> tuple[str, int, Path] | None:
    """(model, speaker, folder) for a role, or None: the system voice speaks.
    The narrator falls back to the live voice, never the other way round
    (Kokoro is too slow on the AH531 to speak live)."""
    if not engine_ready():
        return None
    for r in ([role, "live"] if role == "narrator" else [role]):
        model, sid, _ = ROLES[r]
        d = folder(model)
        if d is not None:
            return model, sid, d
    return None


def can_cast() -> bool:
    """Kokoro is here, so a character can have a voice of its own."""
    return engine_ready() and folder("kokoro") is not None


def speaker_id(name: str) -> int | None:
    return KOKORO_SPEAKERS.get((name or "").strip().lower())


def describe() -> str:
    """For the toolkit and the window: which voices Nemo has."""
    if not engine_ready():
        return "not installed (sherpa-onnx)"
    have = [f"{r}: {ROLES[r][2]}" for r in ROLES if folder(ROLES[r][0])]
    return "; ".join(have) if have else "sherpa-onnx is here, but no voice model is"


# ------------------------------------------------------------------ the worker
def _tts(model: str, d: Path):
    import sherpa_onnx as so
    common = {"model": str(d / "model.int8.onnx"), "voices": str(d / "voices.bin"),
              "tokens": str(d / "tokens.txt"), "data_dir": str(d / "espeak-ng-data")}
    if model == "kokoro":
        # espeak-ng's "en" is British English; "en-gb" is not a voice name there.
        cfg = so.OfflineTtsModelConfig(kokoro=so.OfflineTtsKokoroModelConfig(**common, lang="en"),
                                       num_threads=THREADS, provider="cpu")
    else:
        cfg = so.OfflineTtsModelConfig(kitten=so.OfflineTtsKittenModelConfig(**common),
                                       num_threads=THREADS, provider="cpu")
    return so.OfflineTts(so.OfflineTtsConfig(model=cfg, max_num_sentences=1))


def _write(path: Path, samples, rate: int) -> None:
    pcm = array.array("h", (max(-32768, min(32767, int(s * 32767))) for s in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(pcm.tobytes())


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;:])\s+", text.strip()) if s]


def _play(path: Path) -> None:
    if sys.platform.startswith("win"):
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME)
        return
    from .cues import player
    cmd = player()
    if cmd is None:
        raise RuntimeError("nothing here plays a WAV (paplay or aplay)")
    subprocess.run(cmd + [str(path)], check=False, timeout=600)


def run(role: str, step: str, text: str, wav: str = "", speaker: str = "") -> int:
    pick = choose(role)
    if pick is None:
        return 3
    model, sid, d = pick
    if speaker:
        # A character's own voice: Kokoro's, or nothing (never the narrator's
        # fallback, Kitten, passed off as that character).
        if model != "kokoro" or speaker_id(speaker) is None:
            return 5
        sid = speaker_id(speaker)
    tts = _tts(model, d)
    pace = speed(step)
    if wav:
        audio = tts.generate(text, sid=sid, speed=pace)
        if not audio.samples:
            return 4
        _write(Path(wav), audio.samples, audio.sample_rate)
        return 0
    # Spoken: each sentence plays as soon as it is made, while the next is made.
    made: queue.Queue = queue.Queue(maxsize=2)
    work = Path(tempfile.mkdtemp(prefix="nemo-voice-"))

    def make():
        for n, s in enumerate(sentences(text)):
            a = tts.generate(s, sid=sid, speed=pace)
            if a.samples:
                p = work / f"{n:03d}.wav"
                _write(p, a.samples, a.sample_rate)
                made.put(p)
        made.put(None)

    threading.Thread(target=make, daemon=True).start()
    try:
        while (p := made.get()) is not None:
            _play(p)
            p.unlink(missing_ok=True)
    finally:
        for p in work.glob("*.wav"):
            p.unlink(missing_ok=True)
        work.rmdir()
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ROLES:
        print("usage: python -m nemo.neural_voice live|narrator <speed step>  (words on stdin)",
              file=sys.stderr)
        return 2
    text = sys.stdin.buffer.read().decode("utf-8", errors="replace").strip()
    if not text:
        return 0
    return run(argv[0], argv[1], text, os.environ.get("NEMO_WAV", ""),
               os.environ.get("NEMO_SPEAKER", ""))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
