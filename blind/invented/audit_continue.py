"""The audit of a continued session's second transcript.

    python3 blind/invented/audit_continue.py <name> <sandbox> <logdir>

blind/isolation.py reads transcript.jsonl only. A session that got its one
"Continue." has more tool calls in transcript-continue.jsonl. This runs the same
audit on that file, through a temporary folder in which it has the usual name.
"""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location("inv_round", os.path.join(HERE, "round.py"))
RR = importlib.util.module_from_spec(_s)
_s.loader.exec_module(RR)

if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    name, dest, logs = sys.argv[1:]
    more = os.path.join(os.path.abspath(logs), "transcript-continue.jsonl")
    if not os.path.exists(more):
        sys.exit(f"{name}: no transcript-continue.jsonl, so it was not continued")
    with tempfile.TemporaryDirectory() as d:
        os.symlink(more, os.path.join(d, "transcript.jsonl"))
        RR.R.check(name, dest, d)
