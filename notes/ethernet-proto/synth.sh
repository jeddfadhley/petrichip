#!/bin/bash
# Same flow as notes/ideas-proto/synth.sh (yosys, IHP SG13CMOS5L typical
# Liberty, flop-based, cell area before placement). Writes results.txt.
# LIB defaults to the PDK copy ciel keeps (the revision of notes/AREA.md).
set -euo pipefail
cd "$(dirname "$0")"
LIB=${LIB:-$HOME/.volare/ciel/ihp-sg13/versions/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
run() { # name top [chparam...]
  local name=$1 top=$2; shift 2
  local cp=""; [ $# -gt 0 ] && cp="chparam $* $top"
  yosys -q -p "read_verilog -sv crc32_proto.v; $cp; synth -top $top -flatten; dfflibmap -liberty $LIB; abc -liberty $LIB; opt_clean -purge; tee -o $TMP/$name.stat stat -liberty $LIB" >/dev/null 2>$TMP/$name.err || { cat $TMP/$name.err; exit 1; }
  local area cells
  area=$(grep "Chip area" $TMP/$name.stat | awk '{print $NF}')
  cells=$(grep -E "^ +[0-9]+ .* cells$|Number of cells" $TMP/$name.stat | head -1 | grep -oE "[0-9]+" | head -1)
  printf "%-22s %8s cells %10.0f um2\n" "$name" "$cells" "$area"
}
{
run crc32_dibit p_crc32_dibit
run crc32_bit p_crc32_bit
run framebuf_64 p_framebuf
run framebuf_16 p_framebuf -set N 16 -set A 4
} | tee results.txt
