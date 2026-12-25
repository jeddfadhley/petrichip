#!/usr/bin/env python3
"""All pool protocols, LANES (default 8) sessions at a time, in pool.txt's order.

    PRESET=feat-safe python3 blind/run_all.py <run-dir> <model>

Each session goes through run_round.sh. A protocol that already has a log
folder is never started again. After a session without a normal end (API error,
usage limit, crash) <run-dir>-logs/STOP names it and no new session starts; the
running ones finish. Then: continue_round.sh for that protocol, remove STOP,
run this again.
"""
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))


def ended_normally(path):
    res = None
    if os.path.exists(path):
        for line in open(path, errors="replace"):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "result":
                res = e
    return res is not None and not res.get("is_error") and res.get("subtype") == "success"


def main(run, model):
    run = os.path.abspath(run)
    logs, stop = run + "-logs", os.path.join(run + "-logs", "STOP")
    os.makedirs(logs, exist_ok=True)
    if os.path.exists(stop):
        sys.exit("stopped: " + open(stop).read().strip())
    pool = [ln.split()[0] for ln in open(os.path.join(HERE, "pool.txt")) if ln.strip() and ln[0] != "#"]
    env = dict(os.environ, NOLOG="1", BATCH="1")
    env.setdefault("PRESET", "feat-safe")

    def one(p):
        if os.path.exists(stop) or os.path.exists(os.path.join(logs, p)):
            return
        with open(os.path.join(logs, "driver.log"), "a") as out:
            subprocess.run([os.path.join(HERE, "run_round.sh"), run, model, p], env=env, stdout=out, stderr=out)
        ok = ended_normally(os.path.join(logs, p, "transcript.jsonl"))
        if not ok:
            with open(stop, "a") as f:
                f.write(p + "\n")
        print(f"{p}: {'ended normally' if ok else 'INFRASTRUCTURE ERROR'}", flush=True)

    denials = open(os.path.join(logs, "sandbox-denials.ndjson"), "a")
    log = subprocess.Popen(["/usr/bin/log", "stream", "--style", "ndjson", "--predicate",
                            'sender == "Sandbox" AND eventMessage CONTAINS " deny"'],
                           stdout=denials, stderr=subprocess.DEVNULL)
    try:
        with ThreadPoolExecutor(int(os.environ.get("LANES", "8"))) as ex:
            list(ex.map(one, pool))
    finally:
        log.terminate()
    if os.path.exists(stop):
        sys.exit("stopped: " + " ".join(open(stop).read().split()))
    print("all sessions done")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
