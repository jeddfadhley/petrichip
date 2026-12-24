#!/bin/bash
# Synthesise each prototype in proto.v alone against the IHP SG13CMOS5L
# typical Liberty that sizing/synth.sh fetches into sizing/pdk. Writes results.txt.
# Usage: notes/ideas-proto/synth.sh
set -euo pipefail
cd "$(dirname "$0")"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
LIB=../../sizing/pdk/sg13cmos5l_stdcell_typ_1p20V_25C.lib
run() { # name top [chparam...]
  local name=$1 top=$2; shift 2
  local cp=""; [ $# -gt 0 ] && cp="chparam $* $top"
  yosys -q -p "read_verilog -sv proto.v; $cp; synth -top $top -flatten; dfflibmap -liberty $LIB; abc -liberty $LIB; opt_clean -purge; tee -o $TMP/$name.stat stat -liberty $LIB" >/dev/null 2>$TMP/$name.err || { cat $TMP/$name.err; exit 1; }
  local area cells ffs
  area=$(grep "Chip area" $TMP/$name.stat | awk '{print $NF}')
  cells=$(grep -E "^ +[0-9]+ .* cells$|Number of cells" $TMP/$name.stat | head -1 | grep -oE "[0-9]+" | head -1)
  printf "%-22s %8s cells %10.0f um2\n" "$name" "$cells" "$area"
}
{
run chan_d8 p_chan
run chan_d4 p_chan -set D 4 -set A 2
run counter p_counter
run counter_inc p_counter -set INC 1
run crc16 p_crc
run recorder_32 p_recorder
run recorder_64 p_recorder -set N 64 -set A 6
run break p_break
run referee_4 p_referee
run referee_2 p_referee -set M 2
run faultcap p_faultcap
run conflict_lowest p_conflict
run conflict_rr p_conflict -set RR 1
run rowen p_rowen
run bridge p_bridge
} | tee results.txt
