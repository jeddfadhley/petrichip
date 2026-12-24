"""Runs a copy of the first checker (sw/petri) over a list of files and prints lines in the form of `pn2 --batch`.
Kept in its own process, so pn2 and the generator never import it.
   python3 first.py SW_DIR MAX_STATES < list-of-files"""
import sys
sys.path.insert(0, sys.argv[1])
sys.dont_write_bytecode = True
from petri import PRESETS                      # noqa: E402
from petri.asm import AsmError                 # noqa: E402
from petri.pncheck import NetError, check_text  # noqa: E402
CFG = PRESETS["feat-safe"]

def one(f):
    try:
        r = check_text(open(f, newline="").read(), CFG, max_states=int(sys.argv[2]))
    except (AsmError, NetError) as e:
        return ["REJECT", "", str(e).replace("\n", " ")]
    except Exception as e:                      # a crash is neither accept nor reject
        return ["CRASH", type(e).__name__, str(e).replace("\n", " ")]
    v = [x.verdict[0] for x in r.results]       # four safety lines, mutexes, deadlock, home
    return ["ACCEPT", str(r.info["states"]), str(r.info["dead_markings"]), str(r.info["pin_waits"]), "".join(v[:4] + v[-2:]), "".join(v[4:-2])]

for f in sys.stdin.read().split("\n"):
    if f: print("\t".join([f] + one(f)), flush=True)
