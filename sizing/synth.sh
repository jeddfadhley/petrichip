#!/bin/bash
# Synthesise sizing/proto.v with the IHP SG13CMOS5L typical Liberty.
# Usage: sizing/synth.sh P R T C K [D] [LATCH]  -> sizing/runs/<tag>.{log,json}
set -euo pipefail
cd "$(dirname "$0")"
P=$1 R=$2 T=$3 C=$4 K=$5 D=${6:-8} L=${7:-0} A=${8:-0}
REV=e73adb4045731ddec21634146d536380057f6a26   # IHP-Open-PDK rev of the owner's sign-off run
LIB=pdk/sg13cmos5l_stdcell_typ_1p20V_25C.lib
if [ ! -s $LIB ]; then
  mkdir -p pdk
  curl -fLsS --retry 3 "https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/$REV/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_typ_1p20V_25C.lib" -o $LIB
fi
tag=p${P}_r${R}_t${T}_c${C}_k${K}_d${D}_l${L}_a${A}
mkdir -p runs
yosys -q -l runs/$tag.log -p "
read_verilog -sv proto.v ../src/tt_um_petrichip.v
chparam -set P $P -set R $R -set T $T -set C $C -set K $K -set D $D -set LATCH $L -set PA_OR $A petrichip_core
synth -top tt_um_petrichip -flatten
dfflibmap -liberty $LIB
abc -liberty $LIB
opt_clean -purge
tee -o runs/$tag.stat stat -liberty $LIB
write_verilog -noattr runs/$tag.nl.v
" >/dev/null
area=$(grep -i "Chip area" runs/$tag.stat | awk '{print $NF}')
ff=$(grep -E "sg13cmos5l_(dfrbp|dfrbpq|sdf)" runs/$tag.stat | awk '{s+=$1} END{print s+0}')
lat=$(grep -E "sg13cmos5l_dl" runs/$tag.stat | grep -v dlygate | awk '{s+=$1} END{print s+0}')
cells=$(grep -E "^\s+[0-9]+ +cells" runs/$tag.stat | head -1 | awk '{print $1}')
echo "$tag cells=$cells area_um2=$area flops=$ff latches=$lat"
