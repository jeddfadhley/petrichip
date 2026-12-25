"""Task sheets and prompt for the invented protocols, by fixed replacements.

    python3 blind/invented/tasks.py            # writes tasks/<id>.md, prompt-programmer.txt, CHANGES.txt
    python3 blind/invented/tasks.py --check    # fails if they are not what this script writes

The base sheet is the earlier round's own SEND sheet: its public template
filled with the protocol's SPEC.md, by the same steps. That round gave some
protocols to receivers, so not every base sheet was published. Where one was,
the base must equal it byte for byte. The rules below are the only changes.
None may touch the spec: the sheet's last part must equal SPEC.md.
"""
import hashlib
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("inv_hidden", os.path.join(HERE, "hidden.py"))
HID = importlib.util.module_from_spec(_s)
_s.loader.exec_module(HID)

# (why, pattern, replacement). A \s keeps the line break it matched.
RULES = [
    ("origin: the protocol is older than PetriChip, and is public",
     r"This protocol was invented for this test after the chip was frozen\. Its\n"
     r"spec \(\"The protocol\", below\) is the whole truth about it: nothing else\n"
     r"about it exists anywhere\.",
     "This protocol was invented for a test like this one. It is not a published\n"
     "standard. Its spec (\"The protocol\", below) is the whole truth about it:\n"
     "the judge uses nothing else."),
    ("the chip's name", r"\bChronium\b", "PetriChip"),
    ("firmware", r"protocol: firmware that puts", "protocol: a net that puts"),
    ("firmware", r"\b(your|the)(\s)firmware\b", r"\1\2net"),
    ("the host rule, as in the first part",
     r"No writes to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR,\n  PIN_LATE or an engine's PINMAP or PINCFG in "
     r"`send\(\)` or `finish\(\)`\.",
     "In `send()` and `finish()` the host may write\n  only the TX FIFOs and the counter reload registers "
     "(COUNTER)."),
    ("where the bench is", r"The bench API is in `sw/pemu/bench\.py` and `sw/pemu/hostapi\.py`\.",
     "The bench API is in `kit/petribench.py`."),
    ("clocks per access", r"about 220(\s)clocks each", r"about 200\1clocks each"),
]
PROMPT_RULES = [
    ("there is no public spec", r"It names the protocol \(\{proto\}\), its\npublic spec and everything the judge "
     r"will check\. You have no network: what\nTASK\.md does not say about the protocol, you must know or "
     r"decide yourself\.",
     "It holds the whole spec of the\nprotocol ({proto}) and everything the judge will check. You have no "
     "network.\nThe protocol was invented for a test: what TASK.md does not say, decide yourself."),
    ("the judge's tail and limit", r"write every pin change to a file:\n(\s+python3 kit/run_handin\.py \{proto\} "
     r"MSGS\.json --preset \{preset\}) --trace \.tmp/t\.txt\n\(see its docstring for MSGS\.json\)\.",
     r"write every pin change to a file:" "\n" r"\1 --tail 100000 --max 16000000 --trace .tmp/t.txt" "\n"
     "(see its docstring for MSGS.json). It records from clock 0; the judged capture\n"
     "starts at bench.cycles as it is when setup() returns."),
    ("the spec is on the sheet", r"written from TASK\.md and the spec as you\nknow it\)", "written from\nTASK.md)"),
]
LEFT = re.compile(r"chronium|firmware|\bstrap\b|\bISA\b|pemu|\.pasm|\bDMA\b|PINMAP|PINCFG|after the chip was frozen", re.I)


def ids():
    return [HID.PRACTICE] + [p for p in HID.candidates() if os.path.isdir(HID.folder(p))]


def spec_of(pid):
    return re.sub(r"^# ", "### ", open(os.path.join(HID.folder(pid), "SPEC.md")).read().strip(), count=1, flags=re.M)


def base(pid):
    """stranger/invented.py make_tasks(), for the send direction."""
    ref = HID.load(os.path.join(HID.folder(pid), "ref.py"), f"names_{pid}")
    pins = ", ".join(f"wire {k} ({w}) on pin {k} (uio[{k}])" for k, w in enumerate(ref.WIRES))
    t = open(os.path.join(HID.PUB, "invented", "task_template_tx.md")).read()
    t = t.replace("{pid}", pid).replace("{name}", ref.NAME).replace("{pins}", pins)
    return t.replace("{{", "{").replace("}}", "}").replace("{spec}", spec_of(pid))


def apply(rules, text):
    for why, pat, rep in rules:
        text, n = re.subn(pat, rep, text)
        if not n:
            raise SystemExit(f"rule matched nothing: {why}")
    return text


def diff(old, new, log):
    import difflib
    a, b, n = old.split("\n"), new.split("\n"), 0
    for op, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            log += [f"  {x + 1} - {a[x]}" for x in range(i, j)] + [f"  {x + 1} + {b[x]}" for x in range(k, m)]
            n += max(j - i, m - k)
    return n


def main(check):
    sums = {p: h for h, p in (ln.split() for ln in open(os.path.join(HERE, "pub", "SHA256SUMS")))}
    bad = [f"pub/{p}: not the copied file" for p, h in sums.items()
           if hashlib.sha256(open(os.path.join(HERE, "pub", p), "rb").read()).hexdigest() != h]
    want, log, changed, same = {}, [], 0, 0
    for pid in ids():
        if pid != HID.PRACTICE:
            bad += [f"{x}: not the file sealed on 15 Dec 2026" for x in HID.unsealed(pid)]
        old, spec = base(pid), spec_of(pid)
        public = os.path.join(HID.folder(pid), "TASK.md")
        is_send = os.path.isfile(public) and open(public).readline().startswith(f"# Task {pid}: SEND")
        if is_send:
            same += 1
            if open(public).read() != old:
                bad.append(f"{pid}: the base sheet is not the published one")
        head, mark, tail = old.partition("\n## The protocol\n")
        new = apply(RULES, head) + mark + tail
        if not new.rstrip("\n").endswith(spec):
            bad.append(f"{pid}: the spec changed")
        log.append(f"== {pid}{'' if is_send else '   (its published sheet is not a send sheet)'}")
        changed += diff(old, new, log)
        bad += [f"{pid} line {i}: still says {LEFT.search(ln)[0]!r}"
                for i, ln in enumerate(new.split("\n"), 1) if LEFT.search(ln)]
        want[f"tasks/{pid}.md"] = new
    old = open(os.path.join(os.path.dirname(HERE), "prompt-programmer.txt")).read()
    want["prompt-programmer.txt"] = apply(PROMPT_RULES, old)
    log.append("== prompt-programmer.txt, against the first part's")
    changed += diff(old, want["prompt-programmer.txt"], log)
    want["tasks/CHANGES.txt"] = f"{changed} changed lines in {len(ids())} sheets and the prompt\n" + "\n".join(log) + "\n"
    os.makedirs(os.path.join(HERE, "tasks"), exist_ok=True)
    for name, text in want.items():
        path = os.path.join(HERE, name)
        if not check:
            with open(path, "w") as f:
                f.write(text)
        elif not os.path.exists(path) or open(path).read() != text:
            bad.append(f"{name}: not what tasks.py writes")
    print("\n".join(bad) if bad else f"{len(ids())} sheets, {same} bases equal to the published send sheet; "
          f"{changed} lines changed; every spec unchanged")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main("--check" in sys.argv[1:]))
