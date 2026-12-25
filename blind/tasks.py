"""Turn the sealed Round 5 task sheets into PetriChip's, by fixed replacements.

    python3 blind/tasks.py            # writes blind/tasks/<proto>.md and CHANGES.txt
    python3 blind/tasks.py --check    # fails if they are not what this script writes

The source sheets (blind/r5/<proto>/TASK.md) and hidden tests must match
blind/r5/SHA256SUMS. The rules below are the only changes. CHANGES.txt lists
every changed line, before and after.
"""
import hashlib
import os
import re
import sys

BLIND = os.path.dirname(os.path.abspath(__file__))
R5 = os.path.join(BLIND, "r5")
OUT = os.path.join(BLIND, "tasks")

# (why, pattern, replacement), applied in this order to every sheet. A \s
# in a pattern keeps the line break it matched.
RULES = [
    ("the chip's name", r"\bChronium\b", "PetriChip"),
    # Chronium's reset strap is PetriChip's start-high option. These four sheets
    # speak of the level pins 8-14 have after reset: low by default, high after
    # reset(start_high=True)
    ("start level (pjdl)", r"may(\s)start HIGH after reset \(reset strap\): setup\(\) must bring it low",
     r"starts\1LOW after reset, or HIGH after reset(start_high=True) (manual section 5.3): "
     "setup() must have it low"),
    ("start level (signature)", r"\(mind the reset strap in the ISA manual\)",
     "(they start low, or high after reset(start_high=True): manual, section 5.3)"),
    ("start level (graycode)", r"\(they(\s+)start low after reset\)",
     r"(they\1start low after reset, unless setup() calls reset(start_high=True): manual section 5.3)"),
    ("start level (ir_irmp)", r"If pin 8 starts low after reset, set it high in setup\(\);",
     "Pin 8 starts low after reset, or high after reset(start_high=True) (manual section 5.3). "
     "If it starts low, set it high in setup();"),
    ("manual section (spi)", r"\bisa\.md(\s)section 1\b", r"manual.md\1section 5.3"),
    # Chronium's program is firmware; PetriChip's is a net
    ("firmware", r"\b(the|your|The|Your)(\s)firmware\b", r"\1\2net"),
    ("firmware", r"\bFirmware timing\b", "Net timing"),
    ("firmware", r"\bfirmware timing\b", "net timing"),
    ("firmware", r"\bfirmware\b", "your net"),
]
# After the rules none of these may be left in a sheet.
LEFT = re.compile(r"chronium|firmware|\bstrap\b|isa\.md|programming\.md|\bISA\b|pemu|\.pasm|\bDMA\b", re.I)


def names():
    return [ln.split()[0] for ln in open(os.path.join(BLIND, "pool.txt"))
            if ln.strip() and not ln.startswith("#")] + ["r5pwb"]


def convert(text):
    for _, pat, rep in RULES:
        text = re.sub(pat, rep, text)
    return text


def main(check):
    seal = {p: h for h, p in (ln.split() for ln in open(os.path.join(R5, "SHA256SUMS")))}
    os.makedirs(OUT, exist_ok=True)
    log, changed, bad = [], 0, []
    want = {}
    for d in names():
        for f in ("hidden.py", "TASK.md"):
            h = hashlib.sha256(open(os.path.join(R5, d, f), "rb").read()).hexdigest()
            if seal.get(f"{d}/{f}") != h:
                bad.append(f"{d}/{f}: not the sealed file")
        old = open(os.path.join(R5, d, "TASK.md")).read()
        new = convert(old)
        a, b = old.split("\n"), new.split("\n")
        assert len(a) == len(b), d
        log.append(f"== {d}")
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                log += [f"  {i + 1} - {x}", f"  {i + 1} + {y}"]
                changed += 1
            if LEFT.search(y):
                bad.append(f"{d}/TASK.md line {i + 1}: still says {LEFT.search(y)[0]!r}")
        want[f"{d}.md"] = new
    want["CHANGES.txt"] = (f"{changed} changed lines in {len(names())} task sheets "
                           "(68 pool protocols and the practice one)\n" + "\n".join(log) + "\n")
    for name, text in want.items():
        path = os.path.join(OUT, name)
        if check:
            if not os.path.exists(path) or open(path).read() != text:
                bad.append(f"tasks/{name}: not what tasks.py writes")
        else:
            with open(path, "w") as f:
                f.write(text)
    print("\n".join(bad) if bad else
          f"{len(names())} sheets and hidden tests match the seal; {changed} lines changed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
