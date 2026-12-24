"""Times both sides of the same change on one machine.  python3 bench.py OUT_DIR [RUNS]

FPGA: a clean build, then B = 434 -> 217 in top.v and `make` again, for each part, with and without CRC.
PetriChip: the same change in nets/four.pn, then assemble and pncheck. Writes OUT_DIR/results.json, table.txt and logs.
"""
import json, os, re, shutil, statistics, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "../..")
OUT = os.path.abspath(sys.argv[1]); RUNS = int(sys.argv[2]) if len(sys.argv) > 2 else 5
os.makedirs(OUT, exist_ok=True); SW = os.path.join(ROOT, "sw"); T = []


def timed(cmd, cwd, ok=(0,)):
    t = time.perf_counter(); p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True); t = time.perf_counter() - t
    if p.returncode not in ok: print("exit", p.returncode, " ".join(cmd), p.stdout[-600:], p.stderr[-600:], flush=True)
    return t, p


def change(path, old, new):
    s = open(path).read(); assert s.count(old) == 1, path
    open(path, "w").write(s.replace(old, new))


def say(line):
    print(line, flush=True); T.append(line); open(f"{OUT}/table.txt", "w").write("\n".join(T) + "\n")


def spread(v): return f"{statistics.median(v):6.2f} s ({min(v):.2f} to {max(v):.2f})"


def build(work, part, crc, seed, tag):
    steps, good = dict(synth=0, pnr=0, all=0), True
    for s in ("synth", "pnr", "all"):
        steps[s], p = timed(["make", s, f"PART={part}", f"CRC={crc}", f"SEED={seed}"], work)
        if p.returncode: good = False; break       # nextpnr refuses a build that misses 50 MHz
        if s != "all" and "up to date" in p.stdout + p.stderr: print("nothing to do?", tag, s)
    log = open(f"{work}/build/nextpnr.log").read()
    for f in ("nextpnr.log", "yosys.log"): shutil.copy(f"{work}/build/{f}", f"{OUT}/{tag}.{f}")
    use = {k: (int(a), int(b)) for k, a, b in re.findall(r"(\w+):\s+(\d+)/\s*(\d+)\s+\d+%", log)}
    fmax = float(re.findall(r"Max frequency for clock[^:]*:\s+([\d.]+) MHz", log)[-1])
    size = os.path.getsize(f"{work}/build/top.bin") if good else 0
    return dict(steps, total=sum(steps.values()), good=good, use=use, fmax=fmax, bitstream=size, seed=seed)


res = {"fpga": {}, "petri": {}}
say(f"{RUNS} runs each; median (lowest to highest)")
for crc in (0, 1):
    for part in ("hx1k", "up5k", "ecp5"):
        r = {"clean": [], "change": []}
        for seed in range(1, RUNS + 1):
            work = f"{OUT}/work"; shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
            for f in ("top.v", "fixed.v", "Makefile"): shutil.copy(f"{HERE}/{f}", work)
            r["clean"].append(build(work, part, crc, seed, f"{part}-crc{crc}-seed{seed}-clean"))
            time.sleep(1.1)       # make compares file times
            change(f"{work}/top.v", "parameter B = 434,", "parameter B = 217,")
            r["change"].append(build(work, part, crc, seed, f"{part}-crc{crc}-seed{seed}-change"))
        res["fpga"][f"{part} CRC={crc}"] = r; json.dump(res, open(f"{OUT}/results.json", "w"), indent=1)
        a, b = r["clean"], r["change"]; f = [x["fmax"] for x in a]
        parts = lambda v: "yosys %.2f, nextpnr %.2f, pack %.2f" % tuple(statistics.median(x[s] for x in v) for s in ("synth", "pnr", "all"))
        use = ", ".join(f"{k} {n}/{m} {100 * n / m:.1f}%" for k, (n, m) in a[0]["use"].items() if n and k in ("ICESTORM_LC", "TRELLIS_COMB", "TRELLIS_FF"))
        say(f"{part} CRC={crc}: clean {spread([x['total'] for x in a])} [{parts(a)}] | after change {spread([x['total'] for x in b])} [{parts(b)}]"
            f" | {use} | top clock {statistics.median(f):.1f} MHz ({min(f):.1f} to {max(f):.1f})"
            f" | bitstream {a[0]['bitstream']} bytes | builds that met 50 MHz: {sum(x['good'] for x in a + b)}/{2 * RUNS}")

sim = lambda: timed(["sh", "-c", f"iverilog -g2012 -o {OUT}/t.vvp tb.v top.v fixed.v && vvp {OUT}/t.vvp"], HERE)
a = [sim() for _ in range(RUNS)]; res["simulation"] = [t for t, _ in a]
say(f"simulation of top.v, all four at once: {spread(res['simulation'])}, {'PASS' if all('PASS' in p.stdout.split() for _, p in a) else 'FAIL'}")

ASM = "import sys; from petri import asm; a = asm.assemble(open(sys.argv[1]).read()); print(len(a), sum(len(w) for _, w in asm.image_writes(a)))"
for net in ("four", "uart_tx"):
    for step in ("before", "change"):
        path = f"{OUT}/{net}-{step}.pn"; shutil.copy(f"{ROOT}/nets/{net}.pn", path)
        if step == "change": change(path, "const B = 434", "const B = 217")
        elif net == "uart_tx": continue
        a = [timed([sys.executable, "-c", ASM, path], SW) for _ in range(RUNS)]
        c = [timed([sys.executable, "-m", "petri.pncheck", path], SW, (0, 1)) for _ in range(RUNS)]
        open(f"{OUT}/{net}-{step}.pncheck.log", "w").write(c[0][1].stdout)
        res["petri"][f"{net} {step}"] = {"assemble": [t for t, _ in a], "pncheck": [t for t, _ in c]}
        verdict = re.findall(r"^(PASS|FAIL|INCOMPLETE)\s+(\S+)", c[0][1].stdout, re.M)
        say(f"{net}.pn {step}: assemble {spread([t for t, _ in a])} | pncheck {spread([t for t, _ in c])} | image, words: {a[0][1].stdout.split()}"
            f" | {' '.join(f'{b}:{v}' for v, b in verdict)}")
json.dump(res, open(f"{OUT}/results.json", "w"), indent=1); shutil.rmtree(f"{OUT}/work", ignore_errors=True)
