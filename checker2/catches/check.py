#!/usr/bin/env python3
"""Repeat every check behind notes/BLIND-CATCHES.md, one process at a time.

    python3 checker2/catches/check.py            # about 15 minutes
    python3 checker2/catches/check.py --quick    # without the two slow pncheck runs, about 5
    python3 checker2/catches/check.py --rtl      # also em4305 on the Verilog (needs Verilator)

1. rebuild  the drafts are what the transcripts say
2. pncheck  gives the FAIL that the session printed
3. play     runs each draft on the model with the round's judged messages
4. search   timed.py: is there a fault if undelayed rows fire at once?
5. follow   the search's step allows every clock of a model run

Each part has a time limit and a memory limit (LIMITS); a part that goes over
is stopped and counts as failed.
"""
import argparse
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw")]
import cases                                                   # noqa: E402

LIMITS = 1200, 6.0          # seconds, GB


def net(draft):
    return open(os.path.join(HERE, "drafts", draft + ".pn")).read()


def pncheck(draft):
    from petri import PRESETS
    from petri.pncheck import check_text
    kw = {"max_states": cases.MAX_STATES[draft]} if draft in cases.MAX_STATES else {}
    rep = check_text(net(draft), PRESETS["feat-safe"], **kw)
    got = [(r.prop, r.detail) for r in rep.results if r.verdict == "FAIL"]
    want = cases.PRINTED[draft]
    ok = len(got) == len(want) and all(p.startswith(wp) and wd in d for (p, d), (wp, wd) in zip(got, want))
    print(f"pncheck {draft}: {rep.info['states']} states; " + "; ".join(f"FAIL {p}: {d}" for p, d in got))
    return ok


def search(draft):
    from timed import Search
    kw, known = cases.SEARCH[draft]
    t0 = time.time()
    done, n, found = Search(net(draft), **kw).run()
    print(f"search {draft}: {'complete' if done else 'NOT COMPLETE'}, {n} states, {time.time() - t0:.0f} s, "
          + ("; ".join(f"{k} ({known.get(k, 'NOT EXPECTED')})" for k in found) or "no fault"))
    return done and set(found) == set(known)


def follow(draft, clocks=150_000):
    """Step the plain model under the bench and the search next to it."""
    import asyncio
    import random
    import shutil
    import play
    from timed import Search
    kw, _ = cases.SEARCH[draft]
    if "values" in kw:                      # any mode, any value: only the step is compared
        kw = dict(exact="all", free=["cn", "c0a", "c0b", "c1", "c2"])
    s = Search(net(draft), jump=False, **kw)
    folder = play.folder_for(draft, draft)
    H = play.hidden(draft)
    msgs = H.messages(random.Random(play.judged_seed(draft)))
    b = play.petribench.Bench("feat-safe", core="plain")
    m, st = b.core.m, {"s": s.s0, "n": 0, "bad": None, "clash": 0}
    step = m.step

    class Enough(Exception):
        pass

    def stepped(pins):
        was = m.run
        r = step(pins)
        if was and st["bad"] is None:
            acts = [m.rows[i].ca[0] for i in range(len(m.rows)) if r.fired >> i & 1 and m.rows[i].ca]
            st["clash"] += len(acts) != len(set(acts))
            t = s.follow(m, st["s"])
            if t is None:
                st["bad"] = st["n"]
                raise Enough
            st["s"], st["n"] = t, st["n"] + 1
            if st["n"] >= clocks:
                raise Enough
        return r
    m.step = stepped
    try:
        A = play.blindkit.load(os.path.join(folder, "handin.py"), "handin")
        asyncio.run(play.blindkit.run(b, H, A, msgs))
    except Enough:
        pass
    finally:
        shutil.rmtree(folder)
    print(f"follow {draft}: {st['n']} running clocks, "
          + ("every step allowed" if st["bad"] is None else f"step {st['bad']} NOT ALLOWED")
          + f", {st['clash']} counter clashes, faults {m.faults}")
    return st["bad"] is None and st["n"] > 1000


def limited(args):
    """Run this script on one part, alone, and stop it at a limit."""
    p = subprocess.Popen([sys.executable, *args])
    t0 = time.time()
    while p.poll() is None:
        time.sleep(0.5)
        rss = subprocess.run(["ps", "-o", "rss=", "-p", str(p.pid)], capture_output=True, text=True).stdout.strip()
        if time.time() - t0 > LIMITS[0] or int(rss or 0) > LIMITS[1] * 1e6:
            p.kill()
            p.wait()
            print("STOPPED at a limit:", *args[1:])
    return p.returncode == 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--rtl", action="store_true")
    ap.add_argument("--part", nargs=2, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.part:
        return 0 if {"pncheck": pncheck, "search": search, "follow": follow}[a.part[0]](a.part[1]) else 1
    me, play = os.path.abspath(__file__), os.path.join(HERE, "play.py")
    protos = [d for d in cases.SEARCH if d != "can_small"]
    jobs = [[os.path.join(HERE, "rebuild.py")]]
    jobs += [[me, "--part", "pncheck", d] for d in cases.PRINTED if not (a.quick and d in ("can_small", "f02a_no_crc"))]
    jobs += [[play, d, "--expect", str(int(d == "em4305"))] for d in protos]
    jobs += [[play, "em4305", "--final", "--expect", "0"]]
    jobs += [[play, "em4305", "--core", "rtl", "--expect", "1"]] if a.rtl else []
    jobs += [[me, "--part", "search", d] for d in cases.SEARCH]
    jobs += [[me, "--part", "follow", d] for d in protos]
    bad = []
    for j in jobs:
        sys.stdout.flush()
        if not limited(j):
            bad.append(" ".join(os.path.basename(x) for x in j))
    print("ALL AS THE NOTE SAYS" if not bad else "NOT AS THE NOTE SAYS: " + "; ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
