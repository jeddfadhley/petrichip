#!/bin/bash
# Three library corners with each set of extracted wires. Needs corners.sh first.
. "$(dirname "$0")/lib.sh"
for w in min typ max; do for c in slow typ fast; do sta $c /b/$w.spef $w -e PATHS=1 -e SDF=/b/$w.$c.sdf; done; done
for w in min typ max; do for c in slow typ fast; do
  echo "== latches, $w wires, $c"; python3 "$TREE/ci/latch_timing.py" "$B/$w.$c.sdf" --latches 5264; done; done
