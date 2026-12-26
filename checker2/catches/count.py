#!/usr/bin/env python3
"""Count the pncheck verdicts printed in the 78 transcripts of the blind round.

    python3 checker2/catches/count.py       # the counts, and each FAIL
    python3 checker2/catches/count.py -v    # with the wording of each FAIL

A verdict counts only if a shell command that the agent ran printed it, in the
report's own layout ("FAIL       1-safety ..."). The words in the manual, in
pncheck.py and in the agents' texts do not. "dead marking {}" is left out: it is the
report on an empty file, which the sandbox made when it refused a here-document.
"""
import collections
import glob
import gzip
import json
import os
import re
import sys

BLIND = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "blind")
LINE = re.compile(r"^\W*(PASS|FAIL|INCOMPLETE)\s+(1-safety|pin-driver|counter-action|channel-action|"
                  r"mutex|deadlock|home-state)\b(.*)$")


def verdicts(path):
    """(verdict, property, rest) of every report line printed by a shell command."""
    shell, out = set(), []
    with gzip.open(path, "rt") as f:
        for line in f:
            content = (json.loads(line).get("message") or {}).get("content")
            for x in content if isinstance(content, list) else []:
                if x.get("type") == "tool_use" and x["name"] == "Bash":
                    shell.add(x["id"])
                elif x.get("type") == "tool_result" and x["tool_use_id"] in shell:
                    c = x.get("content") or ""
                    text = c if isinstance(c, str) else "\n".join(y.get("text", "") for y in c)
                    out += [m.groups() for m in map(LINE.match, text.split("\n")) if m]
    return out


def main():
    files = sorted(f for sub in ("transcripts", "invented/transcripts")
                   for f in glob.glob(os.path.join(BLIND, sub, "*.jsonl.gz")) if "reviewer" not in f)
    by, ran, empty, unproved = collections.defaultdict(set), 0, set(), set()
    for f in files:
        name = os.path.basename(f).split(".")[0]
        vs = verdicts(f)
        ran += bool(vs)
        for v, prop, rest in vs:
            if v == "INCOMPLETE":
                unproved.add(name)
            elif v == "FAIL" and "dead marking {}" in rest:
                empty.add(name)
            elif v == "FAIL":
                by[prop].add(name)
                if "-v" in sys.argv:
                    print(f"  {name}: {prop}{rest[:150]}")
    fail = set().union(*by.values())
    print(f"{len(files)} sessions, {ran} with a printed pncheck verdict")
    for p in ("1-safety", "pin-driver", "counter-action", "channel-action", "mutex", "deadlock", "home-state"):
        print(f"FAIL {p}: {len(by[p])} {' '.join(sorted(by[p]))}")
    print(f"any FAIL on a net of its own: {len(fail)}")
    print(f"only PASS: {ran - len(fail | unproved)} (of which {len(empty - fail)} also ran it on an empty file: "
          f"{' '.join(sorted(empty - fail))})")
    print(f"INCOMPLETE printed: {' '.join(sorted(unproved))}")


if __name__ == "__main__":
    main()
