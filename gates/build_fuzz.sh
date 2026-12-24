#!/bin/sh
# build_fuzz.sh OUT [NETLIST]: compile the layout's netlist (or a faulty copy) with the fuzz program
cd "$(dirname "$0")" || exit 1; ROOT=$(cd .. && pwd); . ./env.sh; mkdir -p build
[ -f build/cells.v ] || python3 cells.py "$PDK_CELLS/sg13cmos5l_stdcell.v" "$NL" build/cells.v || exit 1
verilator --cc --exe --build -j ${J:-4} -O3 --x-assign unique --x-initial unique -Wno-fatal -Wno-lint -Wno-style \
  -CFLAGS "-O2 -std=c++17 -I$PWD" --top-module tt_um_petrichip --Mdir "build/$1" \
  "${2:-$NL}" build/cells.v fuzz.cpp -o fuzz >"build/$1.log" 2>&1 || { tail -30 "build/$1.log"; exit 1; }
