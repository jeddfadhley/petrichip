"""A second judge: the real sigrok-cli, on the same traces as sigrok.py.

sigrok.py runs sigrok's decoders through our own stand-in for
libsigrokdecode (sigrok-cli would not build on our Mac). A sceptic can
fairly ask whether the stand-in is faithful. This module takes the stand-in
out of the question: it writes every trace the stand-in decodes as a sigrok
session file (.sr, sigrok's own format: a zip with the raw samples, the
sample rate and the channel names), together with the exact decoder setup
and the stand-in's annotations, and later runs the real, unmodified
sigrok-cli + libsigrokdecode (C) on the same file and compares.

    cd sw
    python3 -m pemu.sigrok_cli export-independent OUT   # the 28 checks of pemu.independent
    python3 -m pemu.sigrok_cli export-independent --timing all OUT
                                    # + the 6 real-speed variants (minutes; parallel)
    python3 -m pemu.sigrok_cli export-independent --timing stacked OUT
                                    # the 12 stacked device decoders (pemu.stacked)
    python3 -m pemu.sigrok_cli compare OUT/manifest.json # needs sigrok-cli on PATH

stranger/judge.py --export OUT does the same for the stranger test.
.github/workflows/sigrok.yaml runs it all on Linux (see docs there).

What is compared, per decoder run: every annotation of every decoder in
the stack, as (start sample, end sample, decoder, annotation class, text),
where text is the first (longest) text, the one sigrok-cli prints first.
The stand-in passes only if the two lists are identical. That is stricter
than the checks themselves, which read only some classes; the classes each
check reads are listed too ("used").

Channel names in the .sr file: uio0-uio7 (trace bits 0-7), uo0-uo7 (bits
8-15), ui0-ui7 (bits 16-23, ui_in as the devices drive it).
"""

import argparse
import array
import contextlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile

from . import sigrok

CHANNELS = [f"uio{k}" for k in range(8)] + [f"uo{k}" for k in range(8)] + \
           [f"ui{k}" for k in range(8)]
UNITSIZE = 3


# ----- writing sigrok session files -----

def write_sr(path, samples, samplerate, names=CHANNELS):
    """Write a trace (ints, bit k = names[k]; 24 channels) as a sigrok
    session file (srzip version 2, as written by libsigrok's output/srzip.c)."""
    assert len(names) == len(CHANNELS)
    meta = ["[global]", "sigrok version=0.5.2", "", "[device 1]",
            "capturefile=logic-1", f"total probes={len(names)}",
            f"samplerate={int(samplerate)}", "total analog=0"]
    meta += [f"probe{k + 1}={name}" for k, name in enumerate(names)]
    meta += [f"unitsize={UNITSIZE}", ""]
    words = array.array("I", samples)            # 32-bit, then keep the low 3 bytes
    if sys.byteorder == "big":
        words.byteswap()
    wide = words.tobytes()
    raw = bytearray(len(samples) * UNITSIZE)
    for k in range(UNITSIZE):
        raw[k::UNITSIZE] = wide[k::4]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("version", "2")
        z.writestr("metadata", "\n".join(meta))
        z.writestr("logic-1-1", bytes(raw))


def read_sr(path):
    """Read back a file written by write_sr: (samples, samplerate)."""
    with zipfile.ZipFile(path) as z:
        meta = z.read("metadata").decode()
        raw = z.read("logic-1-1")
    rate = int(re.search(r"^samplerate=(\d+)$", meta, re.M).group(1))
    us = int(re.search(r"^unitsize=(\d+)$", meta, re.M).group(1))
    return [int.from_bytes(raw[i:i + us], "little") for i in range(0, len(raw), us)], rate


# ----- describing a decoder run for sigrok-cli -----

def _opt_text(pd_id, key, value):
    """An option value as sigrok-cli must be given it. sigrok-cli parses it
    by the type of the option's default (int, float or string), so a
    float given for an int option must be integral."""
    default = next(o["default"] for o in sigrok._load(pd_id).options if o["id"] == key)
    if isinstance(default, int) and not isinstance(default, bool):
        if float(value) != int(value):
            raise ValueError(f"{pd_id} option {key}={value!r} is not an integer: "
                             "libsigrokdecode would get a different value")
        return str(int(value))
    if isinstance(default, float):
        return repr(float(value))
    return str(value)


def describe(pd_id, channels, samplerate, options, stack):
    """The decoder stack as JSON-able data, plus sigrok-cli's -P/-A args."""
    layers = [{"id": pd_id, "channels": {k: CHANNELS[v] for k, v in channels.items()},
               "options": dict(options or {})}]
    layers += [{"id": u, "channels": {}, "options": dict(o or {})} for u, o in stack]
    parts = []
    for layer in layers:
        kv = [f"{k}={v}" for k, v in layer["channels"].items()]
        kv += [f"{k}={_opt_text(layer['id'], k, v)}" for k, v in layer["options"].items()]
        parts.append(":".join([layer["id"]] + kv))
    return {"samplerate": int(samplerate), "stack": layers,
            "P": ",".join(parts), "A": ",".join(layer["id"] for layer in layers)}


def ann_rows(results):
    """The stand-in's annotations as [ss, es, decoder, class, text]."""
    return [[ss, es, name, d[0], d[1][0]] for ss, es, name, kind, d in results if kind == "ann"]


@contextlib.contextmanager
def recording(module=None):
    """Record every sigrok.decode() call (and the annotation classes read
    from its results through sigrok.texts / module.anns) while inside."""
    calls = []
    real_decode, real_texts = sigrok.decode, sigrok.texts
    real_anns = getattr(module, "anns", None) if module else None

    def find(results):
        for c in calls:
            if c["_results"] is results:
                return c
        return None

    def use(results, what):
        c = find(results)
        if c is not None and what not in c["used"]:
            c["used"].append(what)

    def decode(pd_id, trace, channels, samplerate, options=None, stack=()):
        res = real_decode(pd_id, trace, channels, samplerate, options, stack)
        calls.append({"pd": pd_id, "trace": trace if isinstance(trace, list) else list(trace),
                      "channels": dict(channels),
                      "samplerate": samplerate, "options": dict(options or {}),
                      "stack": [(u, dict(o or {})) for u, o in stack],
                      "_results": res, "used": []})
        return res

    def texts(results, ann=None, decoder=None):
        use(results, f"{decoder or '*'}={ann or '*'}")
        return real_texts(results, ann, decoder)

    def anns(results, names, decoder=None):
        for n in sorted({names} if isinstance(names, str) else names):
            use(results, f"{decoder or '*'}={n}")
        return real_anns(results, names, decoder)

    sigrok.decode, sigrok.texts = decode, texts
    if real_anns:
        module.anns = anns
    try:
        yield calls
    finally:
        sigrok.decode, sigrok.texts = real_decode, real_texts
        if real_anns:
            module.anns = real_anns


def save_call(outdir, name, call, extra=None):
    """Write one recorded decode call: <name>.sr plus a manifest entry."""
    path = os.path.join(outdir, name + ".sr")
    write_sr(path, call["trace"], call["samplerate"])
    entry = {"name": name, "file": name + ".sr", "samples": len(call["trace"]),
             "samplerate_given": call["samplerate"]}
    entry.update(describe(call["pd"], call["channels"], call["samplerate"],
                          call["options"], call["stack"]))
    entry["used"] = call["used"]
    entry["standin"] = ann_rows(call["_results"])
    entry.update(extra or {})
    return entry


def standin_version():
    d = os.path.dirname(sigrok.decoders_dir())
    return {"stand_in": "sw/pemu/sigrok.py", "decoders_commit": sigrok.COMMIT,
            "decoders_dir": d}


# ----- export: the 27 independent checks (and their real-speed variants) -----

def _export_one(outdir, timing, index):
    """Run check `index` of independent.checks(timing) with recording on and
    write its decoder runs. Returns (manifest entries, status line)."""
    from . import independent
    proto, scen, pd, fn = independent.checks(timing)[index]
    slug = re.sub(r"[^a-z0-9]+", "_", proto.lower()).strip("_")
    t0 = time.time()
    with recording(independent) as calls:
        try:
            fn()
            status = "PASS"
        except Exception as exc:          # noqa: BLE001 - recorded, reported
            status = f"FAIL {type(exc).__name__}: {exc}"
    entries = []
    for k, call in enumerate(calls):
        name = slug if len(calls) == 1 else f"{slug}_{k + 1}"
        entries.append(save_call(outdir, name, call, {
            "check": proto, "scenario": scen, "decoders": pd, "check_status": status}))
    rates = sorted({c["samplerate"] for c in calls})
    line = f"{status[:4]}  {proto:18} {len(calls)} decoder run(s), " \
           f"{max((len(c['trace']) for c in calls), default=0):>10} samples at " \
           f"{', '.join('%g Hz' % r for r in rates)} ({time.time() - t0:.0f} s)"
    return entries, line


def export_independent(outdir, timing="fast", jobs=None):
    """Write the traces of independent.checks(timing). Checks run in `jobs`
    processes (default: one per CPU): the real-speed ones take minutes."""
    from . import independent
    os.makedirs(outdir, exist_ok=True)
    n = len(independent.checks(timing))
    jobs = jobs or os.cpu_count() or 1
    sigrok.decoders_dir()   # fetch the decoders once, before the workers start
    if jobs > 1 and n > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(jobs) as pool:
            # longest first (the real-speed variants are at the end)
            futs = {i: pool.submit(_export_one, outdir, timing, i) for i in reversed(range(n))}
            results = [futs[i].result() for i in range(n)]
    else:
        results = [_export_one(outdir, timing, i) for i in range(n)]
    entries = []
    for e, line in results:
        entries += e
        print(line)
    manifest = {"kind": "independent", "timing": timing, **standin_version(), "entries": entries}
    with open(os.path.join(outdir, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    return manifest


# ----- compare: run the real sigrok-cli -----

LINE = re.compile(r'^(\d+)-(\d+) ([^:]+): ([^:]+): "(.*?)"(?: ".*")?$')
LINE_START = re.compile(r'^(\d+)-(\d+) ([^:]+): ([^:]+): "')
LINE_MULTI = re.compile(r'^(\d+)-(\d+) ([^:]+): ([^:]+): "(.*?)"(?: ".*")?$', re.S)


def sigrok_cli_cmd(entry, path, cli="sigrok-cli"):
    return [cli, "-i", path, "-P", entry["P"], "-A", entry["A"],
            "--protocol-decoder-samplenum", "-l", "4"]


def run_cli(entry, path, cli="sigrok-cli"):
    """Run sigrok-cli; return its annotations as [ss, es, decoder, class, text].
    At log level 4 sigrok-cli 0.7.2 prints `ss-es decoder: class: "text" ...`
    (the class name and every text, the first one the longest)."""
    cmd = sigrok_cli_cmd(entry, path, cli)
    p = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    rows, junk = [], []
    pending = None
    for line in p.stdout.splitlines():
        # A text with newlines in it (spiflash's status register decode)
        # comes out over several lines: join them until the quotes close.
        if pending is not None:
            pending += "\n" + line
            m = LINE_MULTI.match(pending)
            if not m:
                continue
            pending = None
        else:
            m = LINE.match(line)
            if not m and LINE_START.match(line):
                pending = line
                continue
        if m:
            # sigrok-cli names the decoder instance ("uart-1"); the stand-in the decoder
            rows.append([int(m.group(1)), int(m.group(2)), re.sub(r"-\d+$", "", m.group(3)),
                         m.group(4), m.group(5)])
        elif line.strip():
            junk.append(line)
    if pending is not None:
        junk.append(pending)
    crit = [ln for ln in p.stderr.splitlines() if "critical" in ln.lower() or "error" in ln.lower()]
    return rows, {"cmd": cmd, "rc": p.returncode, "unparsed": junk[:10], "stderr": crit[:10]}


def _ordered(rows, ids):
    """Per decoder (stack order), stably sorted by (ss, es) - the order the
    stand-in reports, without depending on how threads interleave output."""
    out = []
    for d in ids:
        out += sorted([r for r in rows if r[2] == d], key=lambda r: (r[0], r[1]))
    out += sorted([r for r in rows if r[2] not in ids], key=lambda r: (r[0], r[1]))
    return [list(r) for r in out]


def _class_ok(rows_a, rows_b, used):
    """Are the annotations of the classes the check reads identical?"""
    def pick(rows):
        keep = []
        for r in rows:
            for u in used:
                dec, cls = u.split("=", 1)
                if dec in ("*", r[2]) and cls in ("*", r[3]):
                    keep.append(r)
                    break
        return keep
    return pick(rows_a) == pick(rows_b)


def stranger_verdict(rows, want, ann):
    got = [r[4] for r in rows if r[3] == ann]
    bad = [r for r in rows if "warn" in r[3].lower() or "error" in r[3].lower()]
    return got == list(want) and not bad, got, bad


def stacked_line(entries, same_by_name):
    """The separate count of the stacked device decoders: a check passes
    when its assertions held on the stand-in and sigrok-cli gave identical
    annotations for every decoder run of it."""
    checks = {}
    for e in entries:
        ok = e["check_status"] == "PASS" and same_by_name.get(e["name"], False)
        checks[e["check"]] = checks.get(e["check"], True) and ok
    good = [c for c, ok in checks.items() if ok]
    bad = [c for c, ok in checks.items() if not ok]
    return (f"\n**stacked decoders: {len(good)}/{len(checks)}** (device decoders stacked on "
            f"the bus decoders; a separate count, not protocols)" +
            (f"; failing: {', '.join(bad)}" if bad else ""))


def read_expected_fail(path):
    """Names of stranger hand-ins whose published verdict is FAIL, one per
    line (first word; '#' starts a comment). compare() then requires FAIL
    from both judges for each of them, and PASS for every other one."""
    names = set()
    if path:
        with open(path) as f:
            for line in f:
                w = line.split("#", 1)[0].split()
                if w:
                    names.add(w[0])
    return names


def compare(manifest_path, cli="sigrok-cli", strict=True, summary=None, expected_fail=()):
    expected_fail = set(expected_fail)
    with open(manifest_path) as f:
        man = json.load(f)
    base = os.path.dirname(os.path.abspath(manifest_path))
    ver = subprocess.run([cli, "--version"], capture_output=True, text=True).stdout
    print(ver)
    rows_out, failures, stranger, same_by_name = [], 0, [], {}
    for e in man["entries"]:
        ids = [layer["id"] for layer in e["stack"]]
        real, info = run_cli(e, os.path.join(base, e["file"]), cli)
        a, b = _ordered(e["standin"], ids), _ordered(real, ids)
        same = a == b and info["rc"] == 0
        if not e.get("used"):          # the check reads Python output (I2S), not annotations
            used_ok = None
        else:
            used_ok = _class_ok(a, b, e["used"]) and info["rc"] == 0
        diff = ""
        if not same:
            failures += 1
            for k in range(max(len(a), len(b))):
                x = a[k] if k < len(a) else None
                y = b[k] if k < len(b) else None
                if x != y:
                    diff = f"first difference at #{k}: stand-in {x} / sigrok-cli {y}"
                    break
            if info["rc"]:
                diff = f"sigrok-cli exit {info['rc']}: {info['stderr'] or info['unparsed']}"
        verdict = ""
        if "want" in e:
            ok_real, got, bad = stranger_verdict(b, e["want"], e["annotation"])
            ok_std, _, _ = stranger_verdict(a, e["want"], e["annotation"])
            verdict = f"stand-in {'PASS' if ok_std else 'FAIL'}, sigrok-cli {'PASS' if ok_real else 'FAIL'}"
            stranger.append((e["name"], ok_std and ok_real))
        same_by_name[e["name"]] = same
        rows_out.append((e.get("check", e["name"]), e["name"], e["P"], e["samples"],
                         len(a), len(b), {True: "yes", False: "NO", None: "n/a"}[used_ok],
                         "yes" if same else "NO", verdict, diff, " ".join(info["cmd"])))
    head = "| check | file | sigrok-cli -P | samples | stand-in anns | sigrok-cli anns | " \
           "classes read: same | all anns: same |"
    lines = [f"sigrok-cli: `{ver.strip().splitlines()[0] if ver.strip() else '?'}`", "",
             "```", ver.strip(), "```", "", head, "|" + "---|" * 8]
    for r in rows_out:
        lines.append("| " + " | ".join([r[0], f"`{r[1]}.sr`", f"`{r[2]}`", str(r[3]), str(r[4]),
                                         str(r[5]), r[6], r[7]]) + " |")
    for r in rows_out:
        if r[8]:
            lines.append(f"\n**{r[1]}** (stranger verdict): {r[8]}")
        if r[9]:
            lines.append(f"\n**{r[1]}** differs: {r[9]}\n\n`{r[10]}`")
    n = len(rows_out)
    lines.append(f"\n{n - failures}/{n} decoder runs identical between the stand-in and sigrok-cli.")
    if man.get("timing") == "stacked":
        lines.append(stacked_line(man["entries"], same_by_name))
    if stranger:
        lines.append("Stranger verdicts (PASS needs both judges): " +
                     ", ".join(f"{s}: {'PASS' if ok else 'FAIL'}" +
                               (" (published FAIL)" if s in expected_fail else "")
                               for s, ok in stranger))
    # a published FAIL must stay FAIL with both judges; every other hand-in must PASS
    wrong = [s for s, ok in stranger if ok == (s in expected_fail)]
    if wrong:
        lines.append("Stranger verdicts not as published: " + ", ".join(
            f"{s} ({'PASS, published FAIL' if s in expected_fail else 'FAIL'})" for s in wrong))
    text = "\n".join(lines)
    print(text)
    if summary:
        with open(summary, "a") as f:
            f.write(text + "\n")
    bad = failures or wrong
    return 1 if (bad and strict) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export-independent", help="write the 28 checks' traces + manifest")
    e.add_argument("outdir")
    e.add_argument("--timing", choices=["fast", "real", "all", "stacked"], default="fast",
                   help="fast: the 28 checks; real: the 6 real-speed variants; all: both; "
                        "stacked: the 12 stacked device decoders")
    e.add_argument("--jobs", type=int, default=None, help="processes (default: CPUs)")
    c = sub.add_parser("compare", help="run sigrok-cli on a manifest and compare")
    c.add_argument("manifest")
    c.add_argument("--cli", default="sigrok-cli")
    c.add_argument("--no-fail", action="store_true", help="report only; exit 0")
    c.add_argument("--expected-fail", default=None,
                   help="file of stranger hand-ins whose published verdict is FAIL "
                        "(e.g. stranger/sigrok-expected-fail.txt): each must FAIL, not PASS")
    c.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY"))
    a = ap.parse_args(argv)
    if a.cmd == "export-independent":
        m = export_independent(a.outdir, a.timing, a.jobs)
        bad = [x["check"] for x in m["entries"] if x["check_status"] != "PASS"]
        print(f"{len(m['entries'])} decoder runs written to {a.outdir}")
        return 1 if bad else 0
    return compare(a.manifest, a.cli, not a.no_fail, a.summary, read_expected_fail(a.expected_fail))


if __name__ == "__main__":
    sys.exit(main())
