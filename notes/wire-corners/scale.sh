#!/bin/bash
# SENSITIVITY STUDY, not a signoff corner: the shipped SPEF with every wire R and C
# multiplied by a stated factor (through the unit lines of the SPEF header).
#   scale.sh corner Rfactor Cfactor [PERIOD]      PATHS=1 also prints the worst paths into build/
. "$(dirname "$0")/lib.sh"
c=$1 r=$2 k=$3; f=$B/scaled.$c.spef
sed -e "1,20s/^\*C_UNIT 1 PF/*C_UNIT $k PF/" -e "1,20s/^\*R_UNIT 1 OHM/*R_UNIT $r OHM/" "$RUN/final/spef/nom/tt_um_petrichip.nom.spef" > "$f"
[ "$(head -20 "$f" | grep -cE "^\*(C_UNIT $k PF|R_UNIT $r OHM)$")" = 2 ] || { echo "header not changed"; exit 1; }
if [ -n "$4" ]; then sta $c /b/scaled.$c.spef "scaled-R$r-C$k-T$4" -e PERIOD=$4; else sta $c /b/scaled.$c.spef "scaled-R$r-C$k" ${PATHS:+-e PATHS=1}; fi
rm -f "$f"
