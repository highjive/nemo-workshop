"""Speaking to Nemo instead of typing (owner's redesign, 2026-10-17).

Offline. Whisper on the desktop's GPU; elsewhere Parakeet TDT 110M through
sherpa-onnx (2026-12-07, below), listening for the parts library's words; Vosk
(vosk-model-small-en-us-0.15) where Parakeet is not installed. Every engine's
words then go through spoken.tidy: "ESP thirty two C three" -> ESP32-C3.
Vosk measured on the AH531, no AVX, under Windows with a synthetic voice:
model loaded in 1 s, 4.7 s of speech recognised in 2.4 s. A real voice through
the laptop's own microphone has not been measured with any of them.

Nothing is sent anywhere, and nothing is acted on: the words go into the
prompt box for the owner to read and Send.

Recording: `arecord` (alsa-utils) on Linux; on Windows the MCI wave device
through winmm, which needs no extra package.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

MODEL_NAME = "vosk-model-small-en-us-0.15"
RATE = 16000


def model_dirs() -> list[Path]:
    """Where the speech model may be, in order."""
    home = Path(os.environ.get("NEMO_HOME", Path.home() / ".nemo"))
    out = [home / "models" / "speech" / MODEL_NAME,
           Path("/opt/nemo/speech") / MODEL_NAME,
           Path(r"C:\Nemo\models\speech") / MODEL_NAME]
    # The Windows disk NemoIso reads models from (nemodoc, read-only).
    out += sorted(Path("/mnt/nemo-windows").glob(f"*/Nemo/models/speech/{MODEL_NAME}"))
    # NemoDoc's own (<prefix>\models\speech; the venv is <prefix>\venv).
    out.append(Path(sys.executable).resolve().parent.parent.parent / "models" / "speech" / MODEL_NAME)
    return out


def find_model() -> Path | None:
    for d in model_dirs():
        if (d / "am").is_dir() or (d / "conf").is_dir():
            return d
    return None


# The desktop hears with whisper.cpp on its GPU (owner, 2026-11-04). Measured
# there on six spoken requests in Nemo's own voice: Vosk heard "e s p thirty
# two", "right me a story" and "two thousand million power battery"; Whisper
# heard "ESP32", "Write me a story" and "2000 mAh battery"; both missed
# "Kobra". 0.9 s a request each. The laptop keeps Vosk: no GPU, and Whisper's
# small model would cost it far more than Vosk's.
# whisper.cpp b5454 (cuda-12.4.0 x64) and ggml-small.en.bin: sha256 in
# WHISPER_SOURCES; NemoDoc fetches them on an NVIDIA machine.
WHISPER_MODEL = "ggml-small.en.bin"
WHISPER_TAG = "b5454"          # the release WHISPER_SOURCES come from (NemoDoc's url)
WHISPER_SOURCES = (
    ("whisper-bin-win-cuda-12.4.0-x64.zip", 684913404,
     "afef0b881c500958921c3f5523b50e59ee2ec9b6f5cbd25b324c51ed308a957a"),
    ("ggml-small.en.bin", 487614201,
     "c6138d6d58ecc8322097e0f987c32f1be8bb0a18532a3f88f734d1bbf9c41e5d"),
)


def whisper() -> tuple[Path, Path] | None:
    """(whisper-cli, its model) where both are here AND this is the desktop
    (nemo/machine.py); None otherwise, and Vosk hears."""
    from .machine import is_desktop
    if not is_desktop():
        return None
    home = Path(os.environ.get("NEMO_HOME", Path.home() / ".nemo"))
    exes = [Path(r"C:\Nemo\tools\whisper\Release\whisper-cli.exe"),
            Path(r"C:\Nemo\tools\whisper\whisper-cli.exe")]
    models = [home / "models" / "speech" / WHISPER_MODEL, Path(r"C:\Nemo\models\speech") / WHISPER_MODEL]
    exe = next((p for p in exes if p.is_file()), None)
    model = next((p for p in models if p.is_file()), None)
    return (exe, model) if exe and model else None


# Parakeet (owner 2026-12-07: "do both", from OpenWhisper, which ships it): NVIDIA's
# Parakeet TDT 110M (CC-BY-4.0) as sherpa-onnx's int8 transducer, run by the
# sherpa-onnx Nemo's voice already pins. Trial on the desktop, 2 threads, 40 requests
# in four synthetic voices (Kokoro George, Kitten, Hazel, Zira), 92 terms Nemo acts on:
#   Vosk 42/92 (55 % of words wrong), 0.19 s a second of speech
#   Parakeet 53/92 as heard, 87/92 with spoken.tidy, 90/92 with the library's words
#   listened for (hotwords, score 1.5; at 3.0 it fell to 82), 0.025 s a second
#   Whisper (GPU) 74/92 as heard, 90/92 with spoken.tidy, 0.22 s a second
# Under QEMU as a Sandy Bridge without AVX it heard the same words. ITS SPEED ON THE
# AH531 IS NOT MEASURED, nor a real voice through a real microphone.
PARAKEET = "sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8"
PARAKEET_SOURCE = (PARAKEET + ".tar.bz2", 108035095,
                   "f628312e9fdf8686374cb01a69425c41732529d540860311f16f37cbc32cfe9b")
PARAKEET_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{file}"
HOTWORD_SCORE = 1.5
THREADS = 2              # the AH531 has two; a recording is seconds long


def parakeet() -> Path | None:
    """The unpacked Parakeet model, where NemoDoc / build-iso put it, or None.
    Off with NEMO_PARAKEET=off (the test sandbox) or without sherpa-onnx."""
    if os.environ.get("NEMO_PARAKEET", "").lower() == "off":
        return None
    import importlib.util
    if importlib.util.find_spec("sherpa_onnx") is None:
        return None
    for base in model_dirs():
        d = base.parent / PARAKEET
        if all((d / f).is_file() for f in ("encoder.int8.onnx", "decoder.int8.onnx",
                                            "joiner.int8.onnx", "tokens.txt")):
            return d
    return None


def available() -> tuple[bool, str]:
    """(True, '') when the Speak button can work, else why not."""
    if whisper() is not None or parakeet() is not None:
        return True, ""
    try:
        import vosk  # noqa: F401
    except ImportError:
        return False, "the speech recogniser (vosk) is not installed"
    if find_model() is None:
        return False, f"the speech model ({MODEL_NAME}) is not on this machine"
    if sys.platform != "win32" and not shutil.which("arecord"):
        return False, "there is no recorder (arecord, from alsa-utils)"
    return True, ""


# ------------------------------------------------------------- recording
class Recorder:
    """Start, then stop: a 16 kHz mono WAV of what was said."""

    def __init__(self):
        # D274: the handle mkstemp opens was never closed, and nothing deleted a
        # recording that failed to start or was cut off by closing the window:
        # 178 empty nemo-speech-*.wav in this desktop's Temp (2026-11-11).
        fd, name = tempfile.mkstemp(prefix="nemo-speech-", suffix=".wav")
        os.close(fd)
        self.path = Path(name)
        self.proc = None

    def discard(self) -> None:
        """Delete the recording's file (one not kept or moved elsewhere)."""
        try:
            self.path.unlink()
        except OSError:
            pass

    def start(self) -> list[str]:
        """Start recording. Returns the mixer controls switched on first
        (Linux), so the window can say so. One that cannot start deletes its file."""
        try:
            return self._start()
        except BaseException:
            self.discard()
            raise

    def _start(self) -> list[str]:
        if sys.platform == "win32":
            _mci("open new type waveaudio alias nemo_rec")
            _mci(f"set nemo_rec bitspersample 16 samplespersec {RATE} channels 1")
            _mci("record nemo_rec")
            return []
        switched = capture_on()
        self.proc = subprocess.Popen(
            ["arecord", "-q", "-f", "S16_LE", "-r", str(RATE), "-c", "1", "-t", "wav",
             str(self.path)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        # A recorder that cannot open the microphone stops at once, and its
        # reason was thrown away: say it.
        try:
            self.proc.wait(timeout=0.4)
        except subprocess.TimeoutExpired:
            return switched
        err = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip()
        raise OSError("the microphone could not be used: " + (err or "the recorder stopped"))

    def level(self) -> float | None:
        """How loud the last fifth of a second was, 0 to 1, while
        recording; None where it cannot be read (Windows records to memory)."""
        if sys.platform == "win32":
            return None
        try:
            size = self.path.stat().st_size
            if size <= 44:
                return 0.0
            with self.path.open("rb") as f:
                f.seek(max(44, size - 6400))
                return loudness(f.read())[1]
        except OSError:
            return None

    def stop(self) -> Path:
        if sys.platform == "win32":
            _mci("stop nemo_rec")
            _mci(f'save nemo_rec "{self.path}"')
            _mci("close nemo_rec")
        elif self.proc:
            # D187: SIGINT, not SIGTERM. On the AH531 a recording stopped
            # with SIGTERM kept the placeholder length arecord writes first
            # (1073741824 frames, 18 hours for 9 seconds); arecord writes the
            # real length when interrupted.
            import signal
            try:
                self.proc.send_signal(signal.SIGINT)
            except (OSError, ValueError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        return self.path


# Mixer controls that hold a microphone's capture, on the HD audio chips of
# laptops of the AH531's age. Speech on the AH531 (2026-10-18) recorded but
# heard nothing: a fresh Linux often starts with capture muted or at zero,
# and the image has no sound server to turn it on. Absent controls are
# skipped.
CAPTURE_CONTROLS = ("Capture", "Mic", "Internal Mic", "Mic Boost", "Internal Mic Boost")


def capture_on() -> list[str]:
    """Switch the microphone's capture on and up. Returns what it changed."""
    if not shutil.which("amixer"):
        return []
    done = []
    for ctl in CAPTURE_CONTROLS:
        level = "33%" if "Boost" in ctl else "80%"
        try:
            r = subprocess.run(["amixer", "-q", "sset", ctl, level, "cap"],
                               capture_output=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            done.append(ctl)
    return done


def loudness(frames: bytes) -> tuple[float, float]:
    """(peak, rms) of 16-bit little-endian samples, each 0 to 1."""
    import array
    a = array.array("h")
    a.frombytes(frames[: len(frames) // 2 * 2])
    if sys.byteorder != "little":
        a.byteswap()
    if not a:
        return 0.0, 0.0
    peak = max(abs(x) for x in a) / 32768
    rms = (sum(x * x for x in a) / len(a)) ** 0.5 / 32768
    return peak, rms


def measure(wav_path: Path) -> tuple[float, float, float]:
    """(seconds, peak, rms) of a recording."""
    with wave.open(str(wav_path), "rb") as w:
        frames = w.readframes(w.getnframes())
        rate = float(w.getframerate() or RATE)
    # From the sound itself, not the header's count, which a recorder that
    # was stopped hard leaves at its placeholder (D187).
    secs = len(frames) / 2 / rate
    peak, rms = loudness(frames)
    return secs, peak, rms


SILENT = 0.01        # a peak under 1 % of full scale: the microphone heard nothing


def keep_last(wav_path: Path, heard: str, stats: tuple[float, float, float]) -> Path | None:
    """The last recording and what was made of it, in the projects folder,
    which goes to the stick (NemoData): so what the microphone really heard
    can be listened to afterwards. Only the latest is kept."""
    try:
        from .config import Config
        d = Config.load().path("paths.projects") / ".speech"
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wav_path, d / "last.wav")
        secs, peak, rms = stats
        (d / "last.txt").write_text(
            f"seconds {secs:.1f}, peak {peak:.1%}, rms {rms:.2%}\nheard: {heard!r}\n",
            encoding="utf-8")
        return d / "last.wav"
    except OSError:
        return None


def _mci(command: str) -> None:
    import ctypes
    err = ctypes.windll.winmm.mciSendStringW(command, None, 0, None)
    if err:
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.winmm.mciGetErrorStringW(err, buf, 256)
        raise OSError(f"the microphone could not be used: {buf.value}")


# ------------------------------------------------------------ recognising
_MODEL = None
_PARAKEET = None          # (model folder, word list, recogniser)


def _knowledge() -> tuple[object, str]:
    """(the parts library, the printer's name) for the word list and tidy();
    (None, '') where they cannot be read: then only the buses are known."""
    try:
        from .config import Config
        from .parts import PartsLibrary
        cfg = Config.load()
        extra = cfg.get("paths.parts")         # as cli._library reads it
        try:
            lib = PartsLibrary.load(*([Path(extra).expanduser()] if extra else []))
        except Exception:  # noqa: BLE001 - the owner's own parts unreadable: the bundled ones
            lib = PartsLibrary.load()
        return lib, str(cfg.get("hardware.printer", "") or "")
    except Exception:  # noqa: BLE001 - hearing must not fail for want of the library
        return None, ""


def bpe_vocab(model: Path, into: Path) -> Path:
    """The BPE vocabulary sherpa-onnx needs to read hotwords, from the model's own
    tokens.txt (pieces in merge order: an earlier piece scores higher). The model
    folder may be read-only (NemoIso), so it is written into `into`."""
    out = into / f"{model.name}.bpe.vocab"
    lines = []
    for line in (model / "tokens.txt").read_text(encoding="utf-8").splitlines():
        piece, _, n = line.rpartition(" ")
        if piece and not piece.startswith("<"):
            lines.append(f"{piece}\t{-int(n)}\n")
    text = "".join(lines)
    if not out.is_file() or out.read_text(encoding="utf-8") != text:
        out.write_text(text, encoding="utf-8")
    return out


def _parakeet_recogniser(model: Path, words: list[str]):
    import sherpa_onnx as so
    kw = dict(encoder=str(model / "encoder.int8.onnx"), decoder=str(model / "decoder.int8.onnx"),
              joiner=str(model / "joiner.int8.onnx"), tokens=str(model / "tokens.txt"),
              num_threads=THREADS, model_type="nemo_transducer")
    if words:
        home = Path(os.environ.get("NEMO_HOME", Path.home() / ".nemo")) / "speech"
        home.mkdir(parents=True, exist_ok=True)
        hot = home / "listen-for.txt"
        hot.write_text("\n".join(words) + "\n", encoding="utf-8")
        kw.update(decoding_method="modified_beam_search", hotwords_file=str(hot),
                  hotwords_score=HOTWORD_SCORE, modeling_unit="bpe",
                  bpe_vocab=str(bpe_vocab(model, home)))
    return so.OfflineRecognizer.from_transducer(**kw)


def _hear_parakeet(model: Path, wav_path: Path, words: list[str]) -> str:
    global _PARAKEET
    if _PARAKEET is None or _PARAKEET[:2] != (model, words):
        _PARAKEET = (model, words, _parakeet_recogniser(model, words))
    with wave.open(str(wav_path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("the recording is not 16-bit mono")
        rate = w.getframerate()
        import array
        a = array.array("h", w.readframes(w.getnframes()))
    if sys.byteorder != "little":
        a.byteswap()
    rec = _PARAKEET[2]
    s = rec.create_stream()
    s.accept_waveform(rate, [x / 32768 for x in a])
    rec.decode_stream(s)
    return " ".join(s.result.text.split())


def transcribe(wav_path: Path) -> str:
    """The words in a 16 kHz mono WAV, or '' if none were heard: Whisper on the
    desktop where it is installed, else Parakeet, else Vosk; then part numbers
    and units written as the library writes them (spoken.tidy)."""
    from . import spoken
    lib, printer = _knowledge()
    heard = _transcribe(wav_path, lib, printer)
    return spoken.tidy(heard, spoken.known_codes(lib, printer), printer) if heard else heard


def _transcribe(wav_path: Path, lib, printer: str) -> str:
    global _MODEL
    w = whisper()
    if w is not None:
        exe, model = w
        p = subprocess.run([str(exe), "-m", str(model), "-f", str(wav_path), "-nt", "-np", "-l", "en"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=120)
        heard = " ".join((p.stdout or "").split())
        # Whisper writes "[BLANK_AUDIO]" (or similar) for silence: that is nothing heard.
        return "" if re.fullmatch(r"\[[A-Z_ ]+\]|\([^)]*\)", heard) else heard
    model = parakeet()
    if model is not None:
        from .spoken import listen_for
        return _hear_parakeet(model, wav_path, listen_for(lib, printer))
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    if _MODEL is None:
        where = find_model()
        if where is None:
            raise FileNotFoundError(f"no speech model ({MODEL_NAME})")
        _MODEL = Model(str(where))
    with wave.open(str(wav_path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise ValueError("the recording is not 16-bit mono")
        rec = KaldiRecognizer(_MODEL, w.getframerate())
        while True:
            data = w.readframes(4000)
            if not data:
                break
            rec.AcceptWaveform(data)
    return json.loads(rec.FinalResult()).get("text", "").strip()
