"""Part numbers as they are said, written as the library writes them.

A recogniser hears "ESP thirty two C three", "a two thousand MR battery" and
"BME two hundred and eighty"; the parts library writes ESP32-C3, 2000 mAh and
BME280. Code puts them back, and only to names Nemo already knows: the codes in
the library's part names and refs, the bus names, and the printer's own name.
Nothing is guessed: a run of words that does not join into a known code is left
as it was heard.

Numbers are turned to figures only where they belong to a code or a unit ("2000
mAh", "BME280"), or are 100 or more: "a story about two brothers" keeps its words.

Trial 2026-12-07 (owner: "do both 1 and 2", OpenWhisper's idea): Parakeet TDT 110M
heard part numbers right but as words; this is what makes them usable.
"""
from __future__ import annotations

import re

ONES = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
        "six": 6, "seven": 7, "eight": 8, "nine": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
         "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000}
NUMBER_WORDS = set(ONES) | set(TEENS) | set(TENS) | set(SCALES)

# Units as recognisers hear them, after a number (measured: Parakeet "MR", "M AR",
# "MAR"; Whisper "mR"; Vosk "m r"). Keys are squashed (lower case, letters only).
UNITS = {"mah": "mAh", "mr": "mAh", "mar": "mAh", "milliamphours": "mAh", "milliamphour": "mAh",
         "ma": "mA", "milliamps": "mA", "milliamp": "mA"}
# Names said as words that are written as one code (not from the library).
BUSES = ("I2C", "I2S", "SPI", "UART", "USB-C")

WINDOW = 7            # the most words one code is said in ("D S one eight B two zero")


def squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _codes_in(name: str) -> list[str]:
    """Codes in a part's name: letters and figures together (ESP32-C3, DS18B20,
    SG90), each hyphen prefix of a longer one too (ESP32, ESP32-S3)."""
    out = []
    for c in re.findall(r"[A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]", name):
        if re.fullmatch(r"[A-Z]{2,}[a-z]+[A-Za-z]*", c):
            out.append(c)            # a product name said as two words: DFPlayer ("DF player")
            continue
        if re.search(r"\d", c) and re.search(r"[A-Za-z]", c) and not re.fullmatch(r"\d+x\d+", c):
            bits = c.split("-")
            out += ["-".join(bits[:n]) for n in range(1, len(bits) + 1)
                    if re.search(r"[A-Za-z]", "-".join(bits[:n])) and re.search(r"\d", "-".join(bits[:n]))]
    return out


def known_codes(library=None, printer: str = "") -> dict[str, str]:
    """squashed -> as written, from the parts library and the buses."""
    known = {squash(b): b for b in BUSES}
    if library is not None:
        for p in library:
            for c in _codes_in(p.name or ""):
                known.setdefault(squash(c), c)
            ref = (p.ref or "").split("_")[0]
            if re.search(r"\d", ref) and re.search(r"[a-z]", ref):
                known.setdefault(squash(ref), ref.upper())
    for c in _codes_in(printer):
        known.setdefault(squash(c), c)
    return known


def sounds_alike(printer: str) -> dict[str, str]:
    """A printer's name heard with C for K or K for C (Kobra -> 'Cobra')."""
    out = {}
    for w in re.findall(r"[A-Za-z]{4,}", printer):
        if w[0] in "Kk":
            out["c" + w[1:].lower()] = w
        elif w[0] in "Cc":
            out["k" + w[1:].lower()] = w
    return out


def listen_for(library=None, printer: str = "") -> list[str]:
    """Words for the recogniser to listen for (sherpa-onnx hotwords), by code from
    what Nemo knows: the letters that start each library code (ESP, BME, DS, RC,
    SG: the figures after them are said as words, and spoken.tidy joins them),
    capitalised words in part names (OLED, RFID), product names said as two words
    (DF player), the printer's name, and the shape families' words (flintlock).
    Never a figure: a hotword in figures was not heard in the trial."""
    words = set()
    names = [p.name or "" for p in library] if library is not None else []
    for name in names:
        for c in _codes_in(name):
            m = re.match(r"[A-Za-z]{2,}", c)
            if m and re.search(r"\d", c):
                words.add(m.group(0).upper())
            elif len(c) >= 5 and re.fullmatch(r"[A-Z]{2,}[a-z]+[A-Za-z]*", c):   # not MHz
                lead = re.match(r"[A-Z]+(?=[A-Z][a-z])", c)
                words.add(f"{lead.group(0)} {c[lead.end():].lower()}" if lead else c)
        words.update(w for w in re.findall(r"\b[A-Z]{3,}\b", name))
    for p in (library if library is not None else []):
        m = re.match(r"([a-z]{2,})\d", (p.ref or "").split("_")[0])
        if m:
            words.add(m.group(1).upper())          # rc522 -> RC (the name says MFRC522)
    words.update(w for w in re.findall(r"[A-Za-z]{4,}", printer) if w[0].isupper())
    try:
        from .anatomy import FAMILIES
        words.update(w for f in FAMILIES.values() for w in f.words if " " not in w and len(w) > 3)
    except ImportError:
        pass
    return sorted(w for w in words if not re.search(r"\d", w))


def _number(words: list[str], i: int) -> tuple[str, int] | None:
    """The number said from words[i]: (its figures, the index after it), or None."""
    w = [x.lower() for x in words]
    if i >= len(w) or w[i] not in NUMBER_WORDS or w[i] in SCALES:
        return None
    # Said digit by digit ("one eight", "two zero"): two or more single digits, no scale after.
    j = i
    while j < len(w) and w[j] in ONES:
        j += 1
    if j - i >= 2 and not (j < len(w) and w[j] in SCALES):
        return "".join(str(ONES[x]) for x in w[i:j]), j
    total = current = 0
    last = None
    j = i
    while j < len(w):
        x = w[j]
        if x in ONES and last in (None, "tens", "scale", "and") and not (last == "tens" and current % 10):
            current += ONES[x]; last = "ones"
        elif x in TEENS and last in (None, "scale", "and") and current % 100 == 0:
            current += TEENS[x]; last = "teens"
        elif x in TENS and last in (None, "scale", "and") and current % 100 == 0:
            current += TENS[x]; last = "tens"
        elif x == "hundred" and last in ("ones",) and current < 10:
            current *= 100; last = "scale"
        elif x == "thousand" and last in ("ones", "teens", "tens", "scale") and current:
            total += current * 1000; current = 0; last = "scale"
        elif x == "and" and last == "scale" and j + 1 < len(w) and w[j + 1] in NUMBER_WORDS:
            last = "and"
        else:
            break
        j += 1
    if last == "and":
        j -= 1
    return str(total + current), j


def tidy(text: str, known: dict[str, str] | None = None, printer: str = "") -> str:
    """The heard text with codes, units and the printer's name written properly."""
    known = known if known is not None else known_codes(printer=printer)
    alike = sounds_alike(printer)
    # Words and what follows each (punctuation kept where it was).
    parts = re.findall(r"([A-Za-z0-9][A-Za-z0-9'.-]*[A-Za-z0-9]|[A-Za-z0-9])([^A-Za-z0-9]*)", text)
    words = [p[0] for p in parts]
    gaps = [p[1] for p in parts]
    out: list[tuple[str, str]] = []           # (word, what follows it)
    i = 0
    while i < len(words):
        # A code said in pieces: the longest run (figures from number words) that joins to one.
        best = None
        for n in range(min(WINDOW, len(words) - i), 0, -1):
            pieces, k = [], i
            while k < i + n:
                num = _number(words, k)
                if num and num[1] <= i + n:
                    pieces.append(num[0]); k = num[1]
                else:
                    pieces.append(words[k]); k += 1
            if k != i + n or any(re.search(r"[.,;:!?]", g) for g in gaps[i:i + n - 1]):
                continue
            key = squash("".join(pieces))
            if key in known and (n > 1 or words[i] != known[key]) and (re.search(r"\d", key) or n > 1):
                best = (known[key], i + n)
                break
        if best:
            out.append((best[0], gaps[best[1] - 1])); i = best[1]
            continue
        num = _number(words, i) or ((words[i], i + 1) if words[i].isdigit() else None)
        if num:
            figures, j = num
            unit = None
            for m in (3, 2, 1):
                if j + m <= len(words) and squash("".join(words[j:j + m])) in UNITS:
                    unit = (UNITS[squash("".join(words[j:j + m]))], j + m)
                    break
            if unit:
                out.append((figures, " ")); out.append((unit[0], gaps[unit[1] - 1])); i = unit[1]
                continue
            if int(figures) >= 100 and figures[0] != "0":
                out.append((figures, gaps[j - 1])); i = j
                continue
        w = words[i]
        if w.lower() in alike and i + 1 < len(words) and (_number(words, i + 1) or words[i + 1].isdigit()):
            w = alike[w.lower()]
        out.append((w, gaps[i])); i += 1
    lead = re.match(r"[^A-Za-z0-9]*", text).group(0)
    return (lead + "".join(w + g for w, g in out)).strip()
