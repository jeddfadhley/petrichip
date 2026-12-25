"""Reviewer's helpers. Reads the sealed folders, writes nothing there.
Code under test (controls.py, sigrok.py, hidden.py, the sigrok decoders) is the
byte-identical copy in ./code (hashes checked in the shell)."""
import gzip, json, os, sys, random, importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(HERE, "code")
P1 = "/work/repo/blind"
P2 = "/work/repo/blind/invented"
sys.dont_write_bytecode = True
sys.path[:0] = [os.path.join(CODE, "vendor")]
from pemu import sigrok, sigrok_cli          # noqa: E402
import controls                               # noqa: E402
DECODERS = os.path.join(CODE, "libsigrokdecode", "decoders")
sigrok.decoders_dir = lambda: DECODERS        # no git call, scratch copy of the decoders


def load_runs(path):
    """[(value, count)] of the run-length trace file."""
    out = []
    with gzip.open(path, "rt") as f:
        for ln in f:
            v, n = ln.split()
            out.append((int(v, 16), int(n)))
    return out


def expand(runs):
    same, s = {}, []
    for v, n in runs:
        s.extend([same.setdefault(v, v)] * n)
    return s


def edges_of(runs, bit):
    """[(clock, new level)] of trace bit `bit`, from the runs."""
    out, t, prev = [], 0, None
    for v, n in runs:
        b = (v >> bit) & 1
        if prev is not None and b != prev:
            out.append((t, b))
        prev = b
        t += n
    return out


def edges_s(s, bit, lo=0, hi=None):
    hi = len(s) if hi is None else hi
    out = []
    prev = (s[lo] >> bit) & 1
    for i in range(lo + 1, hi):
        b = (s[i] >> bit) & 1
        if b != prev:
            out.append((i, b))
            prev = b
    return out


def load_mod(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hidden(proto):
    return load_mod(os.path.join(CODE, "r5", proto, "hidden.py"), "hidden_" + proto.replace("-", "_"))


def result(proto, judge="judge1", core="fast", base=P1):
    return json.load(open(os.path.join(base, "results", judge, f"{proto}.{core}.json")))


def trace_path(proto, judge="judge1", core="fast", base=P1):
    return os.path.join(base, "results", judge, f"{proto}.{core}.trace.gz")


def decode(H, samples):
    return sigrok.decode(H.DECODER, samples, H.CHANNELS, H.SAMPLERATE, getattr(H, "OPTIONS", {}),
                         tuple(getattr(H, "STACK", ())))


def verdict(H, samples, msgs):
    """judge.py's verdict(), copied line for line."""
    res = decode(H, samples)
    got, want = sigrok.texts(res, H.ANNOTATION), list(H.expected(msgs))
    bad = [(ss, d[0], d[1][0]) for ss, es, name, kind, d in res
           if kind == "ann" and ("warn" in d[0].lower() or "error" in d[0].lower())]
    lim = list(H.limits(samples, msgs))
    return got == want and not bad and not lim, {
        "texts_right": sum(g == w for g, w in zip(got, want)), "texts_expected": len(want),
        "texts_decoded": len(got), "warnings": bad[:10], "limits": lim[:10],
        "want": want, "got": got, "_res": res}


def msgs_of(H, r):
    return H.messages(random.Random(r["seed"]))


def name(bit):
    return sigrok_cli.CHANNELS[bit] if bit < 24 else str(bit)


def show_edges(runs_or_s, bits, lo, hi, label=""):
    """Print every edge of the given bits in [lo, hi]."""
    rows = []
    for b in bits:
        ed = edges_of(runs_or_s, b) if isinstance(runs_or_s[0], tuple) else edges_s(runs_or_s, b, max(lo - 1, 0), hi + 1)
        rows += [(t, name(b), lv) for t, lv in ed if lo <= t <= hi]
    rows.sort()
    print(f"  edges {label} in [{lo}, {hi}]:")
    prev = None
    for t, n, lv in rows:
        print(f"    clock {t:>9}  {n:5} -> {lv}" + ("" if prev is None else f"   (+{t - prev})"))
        prev = t
