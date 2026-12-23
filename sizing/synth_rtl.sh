#!/bin/bash
# Synthesise a generated core (ci/configs/<name>/petrichip_core.v) with the same
# yosys + IHP cmos5l typ flow as synth.sh, for comparison with the prototype.
# Like LibreLane: latches through the PDK latch_map (dlhq), then hilomap (one
# tie cell per constant pin, so the tiehi count shows flops with no reset net).
set -euo pipefail
cd "$(dirname "$0")"
n=$1; LIB=pdk/sg13cmos5l_stdcell_typ_1p20V_25C.lib
LMAP=$HOME/.volare/ciel/ihp-sg13/versions/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.tech/librelane/sg13cmos5l_stdcell/latch_map.v
mkdir -p runs
yosys -q -l runs/rtl_$n.log -p "
read_verilog -sv ../ci/configs/$n/petrichip_core.v ../src/tt_um_petrichip.v
synth -top tt_um_petrichip -flatten
techmap -map $LMAP
dfflibmap -liberty $LIB
abc -liberty $LIB
hilomap -hicell sg13cmos5l_tiehi L_HI -locell sg13cmos5l_tielo L_LO
opt_clean -purge
tee -o runs/rtl_$n.stat stat -liberty $LIB
" >/dev/null
grep -i "Chip area" runs/rtl_$n.stat | sed "s/^/rtl $n /"
grep -E "dfrbpq|dlhq|tiehi|tielo|buf_" runs/rtl_$n.stat | sed "s/^/rtl $n /"
