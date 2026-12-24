#!/bin/sh
# Compares pn2 with the tools of one commit: library nets, 8,000 random texts, edge nets, planted faults.
#   sh checker2/rerun.sh COMMIT [SEED]      one to five minutes, two processes at most
# Stops with an error if a checker crashes or leaves a net out. Whether the answers agree is for gate.py to say.
# ONE_SIDED=FILE keeps the random texts that only one of the two accepts.
set -e
cd "$(dirname "$0")/.."
D=$(mktemp -d); trap 'rm -rf "$D"' EXIT; trap 'exit 1' HUP INT TERM
git archive "$1" sw | tar x -C "$D"
c++ -O2 -std=c++17 -o checker2/pn2 checker2/pn2.cpp
python3 checker2/test_pn2.py
ls nets/*.pn nets/demos/*.pn > "$D/list"
code=0; checker2/pn2 --batch --levels < "$D/list" > "$D/two" || code=$?      # 1: some net fails or is refused
[ $code -le 1 ] || { echo "pn2 stopped on the library nets, exit code $code"; exit 1; }
python3 checker2/first.py "$D/sw" 10000000 < "$D/list" > "$D/one"
for f in two one; do awk -F'\t' '$2 == "REJECT" {print $1, $2; next} {print}' "$D/$f" > "$D/$f.s"; done
# compared: nets of the list that both answered with ACCEPT or REJECT
asked=$(awk 'END {print NR}' "$D/list")
compared=$(awk -F'\t' 'FILENAME == ARGV[1] {want[$1]; next} !($1 in want) || $2 !~ /^(ACCEPT|REJECT)$/ {next}
  FILENAME == ARGV[2] {two[$1]; next} $1 in two {both[$1]} END {n = 0; for (k in both) n++; print n}' "$D/list" "$D/two" "$D/one")
echo "library nets: $asked asked, $compared compared, of which refused by pn2: $(grep -c REJECT "$D/two.s" || true), lines that differ: $(diff "$D/two.s" "$D/one.s" | grep -c '^[<>]' || true)"
[ "$compared" -eq "$asked" ] || { echo "not every library net was compared"; exit 1; }
python3 checker2/compare.py "$D/sw" -n 8000 --seed "${2:-0}" --no-repeats --forms --one-sided "${ONE_SIDED:-$D/one_sided.txt}"
python3 checker2/edges.py "$D/sw"
python3 checker2/plant.py "$D/sw" -n 1500
