#!/bin/bash
# Extract the shipped layout with the shipped rules (control) and with the min, typ and max decks.
. "$(dirname "$0")/lib.sh"
python3 "$HERE/decks.py" "$PDK" "$B/decks" || exit 1
extract control /pdk/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_tech.lef /pdk/libs.tech/librelane/IHP_rcx_patterns.rules || exit 1
echo "control: lines that differ from the shipped SPEF (date line aside): $(diff <(grep -v '^\*DATE' "$RUN/final/spef/nom/tt_um_petrichip.nom.spef") <(grep -v '^\*DATE' "$B/control.spef") | grep -c '^[<>]')"
for w in min typ max; do extract $w /b/decks/$w.lef /b/decks/$w.rules || exit 1; done
python3 "$HERE/totals.py" "$B/control.spef" "$B/min.spef" "$B/typ.spef" "$B/max.spef"
