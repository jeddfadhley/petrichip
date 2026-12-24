#!/bin/sh
# Compares pn2 with the tools of one commit: library nets, 8,000 random texts, edge nets, planted faults.
#   sh checker2/rerun.sh COMMIT [SEED]      about five minutes, two processes at most
set -e
cd "$(dirname "$0")/.."
D=$(mktemp -d); git archive "$1" sw | tar x -C "$D"
c++ -O2 -std=c++17 -o checker2/pn2 checker2/pn2.cpp
python3 checker2/test_pn2.py
ls nets/*.pn nets/demos/*.pn > "$D/list"
checker2/pn2 --batch --levels < "$D/list" > "$D/two" || true
python3 checker2/first.py "$D/sw" 10000000 < "$D/list" > "$D/one"
for f in two one; do awk -F'\t' '$2 == "REJECT" {print $1, $2; next} {print}' "$D/$f" > "$D/$f.s"; done
echo "library nets: $(wc -l < "$D/list"), of which refused by pn2: $(grep -c REJECT "$D/two.s"), lines that differ: $(diff "$D/two.s" "$D/one.s" | grep -c '^<' || true)"
python3 checker2/compare.py "$D/sw" -n 8000 --seed "${2:-0}" --no-repeats --forms --one-sided "${ONE_SIDED:-$D/one_sided.txt}"
python3 checker2/edges.py "$D/sw"
python3 checker2/plant.py "$D/sw" -n 1500
