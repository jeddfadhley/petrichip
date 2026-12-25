#!/bin/bash
# Slow corner, max wires: the shortest clock period at which setup passes. Pad delays stay at 4 ns.
. "$(dirname "$0")/lib.sh"
for t in 19.56 19.57 19.58; do sta slow /b/max.spef max-T$t -e PERIOD=$t; done
echo "# floor of the solved C factor for Metal2 to Metal4 (field.py), 20 ns"
"$HERE/scale.sh" slow 1 1.0213
echo "# scaled: at the period its own slack asks for. R at 125 C with max C, then R and C +10%"
for rc in "1.343 1.0244" "1.1 1.1"; do set -- $rc
  s=$(grep -h ^RESULT "$B/scaled-R$1-C$2.slow.log" | awk '{print $4}')
  "$HERE/scale.sh" slow $1 $2 "$(python3 -c "import math;print(math.ceil((20-($s))*100)/100)")"; done
