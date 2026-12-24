#!/bin/bash
# Slow corner, max wires: the clock period at which setup passes. Pad delays stay at 4 ns.
. "$(dirname "$0")/lib.sh"
for t in 20.04 20.05 20.10; do sta slow /b/max.spef max-T$t -e PERIOD=$t; done
echo "# floor of the solved C factor for Metal2 to Metal4 (field.py), 20 ns"
"$HERE/scale.sh" slow 1 1.0213
echo "# scaled: R at 125 C and max C, at the period its own slack asks for"
s=$(grep -h ^RESULT "$B/scaled-R1.343-C1.0244.slow.log" | awk '{print $4}')
"$HERE/scale.sh" slow 1.343 1.0244 "$(python3 -c "import math;print(math.ceil((20-($s))*100)/100)")"
