"""Round 5 hidden test for morse (International Morse code, keyed on one line).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: Recommendation ITU-R M.1677-1 (10/2009), International Morse code,
Part I: section 1.1 (signals for letters, figures, punctuation), section 2
(spacing and length of the signals). Speed: 20 words per minute by the
standard word "PARIS" (50 units per word), so one unit (one dot) = 60 ms.

Clock: SAMPLERATE = 10 kHz (see NOTES.md): one unit = 600 clocks.

Trace bit 8 = uo_out[0] = the keying line, high = key down (tone on),
low = key up. The line idles low.
"""

DECODER = "morse"
CHANNELS = {"data": 8}
UNIT_S = 0.060                 # 20 WPM PARIS: 1.2 s / 20
OPTIONS = {"timeunit": UNIT_S}  # the decoder's starting guess = the fixed speed
STACK = ()
ANNOTATION = "word"
SAMPLERATE = 10e3
U = int(round(UNIT_S * SAMPLERATE))   # 600 clocks per unit
TOL = 0.05                     # each element/space within +-5 % of nominal (NOTES.md)
MAX_CLOCKS = 6_000_000         # longest message set: 2636 units = 1.58M clocks (3000-seed sweep), ~3.8x
TAIL_CLOCKS = 10_000           # 16.7 units: decoder closes a word after 5 units of silence

N_MESSAGES = 12
BIT = 1 << CHANNELS["data"]

# ITU-R M.1677-1, Part I, 1.1.1 letters, 1.1.2 figures, 1.1.3 punctuation.
CODE = {
    "a": ".-", "b": "-...", "c": "-.-.", "d": "-..", "e": ".", "é": "..-..",
    "f": "..-.", "g": "--.", "h": "....", "i": "..", "j": ".---", "k": "-.-",
    "l": ".-..", "m": "--", "n": "-.", "o": "---", "p": ".--.", "q": "--.-",
    "r": ".-.", "s": "...", "t": "-", "u": "..-", "v": "...-", "w": ".--",
    "x": "-..-", "y": "-.--", "z": "--..",
    "1": ".----", "2": "..---", "3": "...--", "4": "....-", "5": ".....",
    "6": "-....", "7": "--...", "8": "---..", "9": "----.", "0": "-----",
    ".": ".-.-.-", ",": "--..--", ":": "---...", "?": "..--..", "'": ".----.",
    "-": "-....-", "/": "-..-.", "(": "-.--.", ")": "-.--.-", '"': ".-..-.",
    "=": "-...-", "+": ".-.-.", "@": ".--.-.",
}
LETTERS = "abcdefghijklmnopqrstuvwxyzé"
FIGURES = "0123456789"
PUNCT = ".,:?'-/()\"=+@"
ALL = LETTERS + FIGURES + PUNCT
# How the decoder writes two of the signs (its text, not the spec's)
SHOWN = {"'": "’", '"': "“ ”"}


def _units(c):
    """Duration of one character's signal, in units (2.1, 2.2)."""
    s = CODE[c]
    return sum(3 if e == "-" else 1 for e in s) + len(s) - 1


def _split(rng, chars, nwords):
    """Split a list of chars into nwords non-empty words."""
    nwords = max(1, min(nwords, len(chars)))
    cuts = sorted(rng.sample(range(1, len(chars)), nwords - 1)) if nwords > 1 else []
    words, prev = [], 0
    for c in cuts + [len(chars)]:
        words.append("".join(chars[prev:c]))
        prev = c
    return " ".join(words)


def messages(rng):
    """12 texts. Each has at least 5 characters (spaces not counted)."""
    msgs = []
    # shortest signals, many one-letter words: word spaces dominate
    msgs.append(" ".join(rng.choice("eitanm") for _ in range(rng.randint(5, 7))))
    # 5-character code groups of letters and figures (traffic style)
    msgs.append(" ".join("".join(rng.choice(LETTERS[:26] + FIGURES) for _ in range(5))
                         for _ in range(rng.randint(1, 3))))
    # one long word of the longest signals (17-19 units each)
    heavy = [c for c in ALL if _units(c) >= 15]
    msgs.append("".join(rng.choice(heavy) for _ in range(rng.randint(8, 12))))
    # figures only
    msgs.append(" ".join("".join(rng.choice(FIGURES) for _ in range(rng.randint(1, 5)))
                         for _ in range(rng.randint(2, 3))))
    # the longest message: 4-5 words, 24-30 characters from everything
    chars = [rng.choice(ALL) for _ in range(rng.randint(24, 30))]
    msgs.append(_split(rng, chars, rng.randint(4, 5)))
    # seven mixed messages that together contain every character
    cover = list(ALL)
    rng.shuffle(cover)
    for i in range(7):
        chars = cover[i::7] + [rng.choice(ALL) for _ in range(rng.randint(0, 8))]
        rng.shuffle(chars)
        msgs.append(_split(rng, chars, rng.randint(1, 4)))
    rng.shuffle(msgs)
    return msgs


def payload_bits(msg):
    """8 bits per character, spaces included (one byte of text each)."""
    return 8 * len(msg)


def expected(msgs):
    out = []
    for m in msgs:
        for w in m.split(" "):
            out.append("".join(SHOWN.get(c, c) for c in w))
    return out


def _elements(msg):
    """(mark units, space units after it or None at the end) for one message."""
    out = []
    words = msg.split(" ")
    for wi, w in enumerate(words):
        for ci, c in enumerate(w):
            sig = CODE[c]
            for ei, e in enumerate(sig):
                if ei < len(sig) - 1:
                    gap = 1                      # 2.2
                elif ci < len(w) - 1:
                    gap = 3                      # 2.3
                elif wi < len(words) - 1:
                    gap = 7                      # 2.4
                else:
                    gap = None
                out.append((3 if e == "-" else 1, gap))   # 2.1
    return out


def _runs(samples):
    """High runs of the keying line: list of (start, end)."""
    marks, start, prev = [], None, 0
    for i, s in enumerate(samples):
        v = (s >> 8) & 1
        if v != prev:
            if v:
                start = i
            else:
                marks.append((start, i))
            prev = v
    if prev:
        marks.append((start, None))
    return marks


def limits(samples, msgs):
    """ITU-R M.1677-1 section 2 lengths at the fixed speed (1 unit = 600
    clocks), each element and space within +-5 % of its nominal length."""
    probs = []
    if not samples:
        return ["empty trace"]
    if (samples[0] >> 8) & 1:
        probs.append("line does not idle low (key up) at the start")
    marks = _runs(samples)
    want = []
    for k, m in enumerate(msgs):
        els = _elements(m)
        for j, (n, gap) in enumerate(els):
            if gap is None and k < len(msgs) - 1:
                gap = 7          # 2.4: the messages are one transmission, a word space apart
            want.append((k, n, gap))
    if len(marks) != len(want):
        probs.append(f"{len(marks)} marks on the line, the messages need {len(want)}")
        return probs

    def off(length, n):
        return abs(length - n * U) > TOL * n * U

    for i, ((k, n, gap), (s, e)) in enumerate(zip(want, marks)):
        if e is None:
            probs.append(f"message {k}: line still keyed at the end of the trace")
            break
        if off(e - s, n):     # 2.1: dot = 1 unit, dash = 3 units
            probs.append(f"message {k}: mark at clock {s} is {e - s} clocks, "
                         f"want {n * U} +-{TOL:.0%} (ITU-R M.1677-1 2.1)")
        if gap is None:
            continue
        space = marks[i + 1][0] - e
        if off(space, gap):   # 2.2 inside a letter, 2.3 between letters, 2.4 between words
            sec = {1: "2.2", 3: "2.3", 7: "2.4"}[gap]
            probs.append(f"message {k}: space at clock {e} is {space} clocks, "
                         f"want {gap * U} +-{TOL:.0%} (ITU-R M.1677-1 {sec})")
    return probs


def _wave(msgs, unit=U, word=7, between=7, lead=2, invert=False):
    out = []
    lo, hi = (BIT, 0) if invert else (0, BIT)
    out += [lo] * (lead * unit)
    for k, m in enumerate(msgs):
        for n, gap in _elements(m):
            out += [hi] * (n * unit)
            if gap is not None:
                out += [lo] * ((word if gap == 7 else gap) * unit)
        out += [lo] * ((between if k < len(msgs) - 1 else 7) * unit)
    out += [lo] * TAIL_CLOCKS
    return out


def synth(msgs):
    return _wave(msgs)


def _codex_speed(msgs):
    # 20 WPM by the "CODEX" word (60 units) instead of "PARIS": unit 50 ms
    return _wave(msgs, unit=int(0.050 * SAMPLERATE))


def _short_word_space(msgs):
    # word space of 5 units instead of 7 (between words and between messages)
    return _wave(msgs, word=5, between=5)


def _run_on_messages(msgs):
    # messages sent back to back with only a letter space between them
    return _wave(msgs, between=3)


def _inverted_keying(msgs):
    # active-low keying output: idles high, low while the key is down
    return _wave(msgs, invert=True)


BROKEN = {
    "codex_speed": _codex_speed,
    "short_word_space": _short_word_space,
    "run_on_messages": _run_on_messages,
    "inverted_keying": _inverted_keying,
}
