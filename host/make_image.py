"""PC only: check a .pn net and turn it into an image for petrichip.py.

    python3 host/make_image.py my.pn my.img            assemble, check, write
    python3 host/make_image.py my.pn my.img --allow-stop rx.FRAME_ERR
                                                       the net stops there until the host clears it
    python3 host/make_image.py my.pn my.img --force    write an UNCHECKED image without a PASS
    python3 host/make_image.py my.pn my.bin --raw      plain image: no result, no self-test
    python3 host/make_image.py                         remake host/images/*.bin

pncheck runs every time, and so does the second checker (checker2/pn2, or
--second PATH) if it is built. Unless every line is a PASS nothing is written.
--allow-stop accepts one thing only: that the net stops in the named places
(stops.py has the rule). --force accepts anything, and load() then wants to be
told so. The image holds the result, the SHA-256 of the net's text, the version of the
tools and a self-test of the loaded rows (selftest.py).

Prints the place, channel and counter numbers the library calls use. Exit
code 0: written. 1: not written: no PASS. 2: not written, no net to load."""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SW = os.path.join(HERE, "..", "sw")
sys.path.insert(0, SW)
from petri import asm                                 # noqa: E402
from petri.config import DEFAULT                      # noqa: E402
from petri.pncheck import NetError                    # noqa: E402
from stops import DEAD, HOME, allow, search, stopping_places   # noqa: E402

MAGIC = b"PNI1"
PN2 = os.path.join(HERE, "..", "checker2", "pn2")
TOOLS = ["asm.py", "config.py", "model.py", "pncheck.py"]


def net(name):
    with open(os.path.join(HERE, "..", "nets", name + ".pn")) as f:
        return f.read()


def uart_pair():
    """uart_tx on channel 0 and uart_rx moved to channel 1 and counter 1."""
    rx = net("uart_rx").replace("D0", "D1").replace("chan D1 = 0", "chan D1 = 1")
    return [net("uart_tx"), rx.replace("counter n = 0", "counter n = 1")]


def to_bytes(words):
    return b"".join(bytes([w >> 8, w & 0xFF]) for w in words)


def show(a):
    print("  places  ", ", ".join("%d %s" % (i, p) for i, p in enumerate(a.places) if p))
    print("  channels", a.channels, " counters", a.counters)


def make(texts, path):
    """A plain image: words only."""
    a = asm.assemble_full(texts, DEFAULT)
    with open(path, "wb") as f:
        f.write(to_bytes(a.words))
    print("%s: %d bytes" % (path, 2 * len(a.words)))
    show(a)
    return a


# ---------------------------------------------------------------- checked images
def tools_version():
    """A hash of the tools' own source: it changes when any of them does."""
    h = hashlib.sha256()
    for path in [os.path.join(SW, "petri", f) for f in TOOLS] + [
            os.path.join(HERE, f) for f in ("make_image.py", "selftest.py", "stops.py")]:
        with open(path, "rb") as f:
            h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()[:12]


def first_check(text, max_states, stops=()):
    """(result, sentence, positions, full report, lines that FAIL) from pncheck."""
    try:
        found = search(text, max_states=max_states)
    except NetError as e:
        return "REFUSED", "pncheck refused the net: %s." % e, None, "", []
    rep = found[2]
    n = rep.info["states"]
    if rep.ok:
        return "PASS", "pncheck searched all %d positions and every line is a PASS." % n, n, rep.text(), []
    bad = [r.prop for r in rep.results if r.verdict == "FAIL"]
    said = "pncheck found: FAIL %s." % ", FAIL ".join(bad)
    if not bad:
        return "INCOMPLETE", "pncheck stopped after %d positions, so nothing is proved." % n, n, rep.text(), []
    if stops:                                           # what else fails is named, and refuses the net
        ok, why = allow(text, stops, found, max_states)
        if ok:
            return "STOPS", "pncheck searched all %d positions. %s" % (n, why), n, rep.text(), bad
        said += " " + why
    elif not set(bad) - {HOME, DEAD}:
        names = stopping_places(text, found, max_states)
        if names:
            said += (" If this net stops on purpose, and the host clears what stops it, name the places: "
                     "--allow-stop %s." % ",".join(names))
    return "FAIL", said, n, rep.text(), bad


def second_check(text, path, max_states, positions, stops=()):
    """(result, sentence) from checker2/pn2, which reads the text by itself.
    stops: the lines that pncheck FAILs and that are allowed. This checker must
    then find exactly those."""
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "net.pn")
        with open(f, "w", encoding="utf-8", newline="") as out:
            out.write(text)
        r = subprocess.run([path, "--batch", "--max-states", str(max_states)], input=f + "\n",
                           capture_output=True, text=True)
    got = r.stdout.strip("\n").split("\t")
    if got[1:2] == ["REJECT"]:
        return "REFUSED", "The second checker refused the net: line %s, %s." % (got[2], got[3])
    if got[1:2] != ["ACCEPT"] or len(got) < 6 or len(got[5]) != 6 or set("".join(got[5:7])) - set("PFI"):
        return "REFUSED", "The second checker did not answer: %s" % (r.stdout + r.stderr).strip()[:200]
    marks = "".join(got[5:7])
    want = "PPPP" + "".join("F" if p in stops else "P" for p in (DEAD, HOME)) + "P" * (len(marks) - 6)
    if "F" in marks and marks != want:
        return "FAIL", "The second checker found a FAIL."
    if "I" in marks:
        return "INCOMPLETE", "The second checker stopped after %s positions." % got[2]
    if positions is not None and int(got[2]) != positions:
        return "REFUSED", "The second checker searched %s positions, not %d: the two disagree." % (got[2], positions)
    if marks != want:
        return "REFUSED", "The second checker does not find the stop: the two disagree."
    return "PASS", "The second checker, separate code, %s." % ("finds the same" if stops else "agrees")


def seal(result, text, words, tests):
    """The file: magic, result, 4 lengths, 4 parts, SHA-256 of it all."""
    parts = [text.encode(), to_bytes(words), tests.get("quiet", b""), tests.get("pins", b"")]
    if max(map(len, parts)) > 0xFFFF:
        raise ValueError("a part of the image is over 64 KB")
    body = MAGIC + bytes([result]) + to_bytes(map(len, parts)) + b"".join(parts)
    return body + hashlib.sha256(body).digest()


RESULTS = ["PASS", "FAIL", "INCOMPLETE", "REFUSED", "STOPS"]       # load() takes 0 and 4 without a word


def build(text, name="net", force=False, second=PN2, max_states=10**7, selftest=True, stops=()):
    """(image bytes or None, Assembly, what the image says, pncheck's report).
    Raises AsmError if there is no net to load."""
    a = asm.assemble_full(text, DEFAULT)
    result, said, positions, report, bad = first_check(text, max_states, stops)
    if second and os.path.exists(second):
        r2, said2 = second_check(text, second, max_states, positions, bad if result == "STOPS" else ())
        said += " " + said2
        result = max(result, r2, key=["PASS", "STOPS", "INCOMPLETE", "REFUSED", "FAIL"].index)
    else:
        said += " THE SECOND CHECKER WAS NOT USED: it is not built."
    good = result in ("PASS", "STOPS")
    head = {"PASS": "PASS", "STOPS": "PASS, BUT IT STOPS UNTIL THE HOST CLEARS " + ", ".join(stops)}.get(
        result, "%s (%s)" % ("UNCHECKED, WRITTEN BY FORCE" if force else "NO PASS", result))
    said = "%s: %s. %s No checker looked at timing, or at what other devices do." % (name, head, said)
    if not good and not force:
        return None, a, said, report
    tests = {}
    if selftest:
        import selftest as st
        tests, hidden = st.make(a.words, DEFAULT)
        total = sum(r is not None for _, _, r in st.flips(a.words, DEFAULT))
        said += ("\nSelf-test: of the %d single wrong row bits that can change a row, quiet shows %d and pins %d"
                 " on the model, with inputs at rest." % (total, *(total - len(hidden[k]) for k in ("quiet", "pins"))))
    said += "\nnet sha256 %s\ntools %s" % (hashlib.sha256(text.encode()).hexdigest(), tools_version())
    return seal(RESULTS.index(result), said, a.words, tests), a, said, report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("net")
    ap.add_argument("image")
    ap.add_argument("--allow-stop", default="", metavar="PLACE,PLACE",
                    help="places where the net stops on purpose until the host clears them")
    ap.add_argument("--force", action="store_true", help="write an UNCHECKED image without a PASS. It says so")
    ap.add_argument("--raw", action="store_true", help="write a plain image, with no result in it")
    ap.add_argument("--second", default=PN2, metavar="PATH", help="the second checker's program")
    ap.add_argument("--max-states", type=int, default=10**7)
    o = ap.parse_args(argv)
    if o.second != PN2 and not os.path.exists(o.second):
        ap.error("no second checker at " + o.second)
    if o.allow_stop and (o.force or o.raw):
        ap.error("--allow-stop goes with neither --force nor --raw")
    try:
        with open(o.net, encoding="utf-8", newline="") as f:    # line ends as they are, like pncheck
            text = f.read()
        if o.raw:
            print("PLAIN IMAGE: nothing in it says whether the net was checked")
            make(text, o.image)
            return 0
        image, a, said, report = build(text, os.path.basename(o.net), o.force, o.second, o.max_states,
                                       stops=[n for n in o.allow_stop.split(",") if n])
    except (asm.AsmError, OSError, UnicodeDecodeError) as e:
        print("%s: not written: %s" % (o.image, e), file=sys.stderr)
        return 2
    if image is None or image[4]:
        print(report)
    print(said)
    if image is None:
        print("%s: NOT WRITTEN.%s" % (
            o.image, " The file there is an older one." if os.path.exists(o.image) else ""), file=sys.stderr)
        return 1
    with open(o.image, "wb") as f:
        f.write(image)
    print("%s: %d bytes%s" % (o.image, len(image), "" if image[4] in (0, 4) else ", UNCHECKED: load() refuses it "
                              "without unchecked=%r" % os.path.basename(o.net)))
    show(a)
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 1:
        make(uart_pair(), os.path.join(HERE, "images", "uart.bin"))
        make([net("four")], os.path.join(HERE, "images", "four.bin"))
    else:
        sys.exit(main())
