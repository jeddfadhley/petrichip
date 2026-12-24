"""pncheck on rmii_tx.pn with GO marked at reset (the host injects it on the chip)."""
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))
from petri.config import FEAT_SAFE          # noqa: E402
from petri.pncheck import check_text        # noqa: E402

text = open(os.path.join(HERE, "rmii_tx.pn")).read().replace("place GO ", "place GO* ")
t = time.time()
rep = check_text(text, FEAT_SAFE, name="rmii_tx", max_states=int(sys.argv[1]) if len(sys.argv) > 1 else 3_000_000)
for r in rep.results:
    print(f"{r.prop}: {r.verdict}  {r.detail[:160]}")
print({k: v for k, v in rep.info.items() if k != "wait_example"}, f"{time.time() - t:.0f} s")
