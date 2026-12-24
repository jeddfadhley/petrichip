#!/bin/sh
# Part 4: every flop's and latch's input logic, RTL against the layout's netlist (Yosys, then ABC's cec).
#   run_equiv.sh            the shipped netlist
#   run_equiv.sh FAULTY.v   the same with a faulty copy (faults.py equiv)
cd "$(dirname "$0")" || exit 1; ROOT=$(cd .. && pwd); . ./env.sh; E=build/equiv; mkdir -p $E
[ -f build/cells.v ] || python3 cells.py "$PDK_CELLS/sg13cmos5l_stdcell.v" "$NL" build/cells.v || exit 1
# proc, flatten: plain gates. dfflegalize: one kind of flop. opt_merge: the RTL's duplicate flops (same data, clock, reset) become one.
[ -n "$1" ] && [ -f $E/r.json ] || yosys -q -p "read_verilog -sv ../src/petrichip_core.v ../src/tt_um_petrichip.v; hierarchy -top tt_um_petrichip; proc; flatten; simplemap; techmap; dfflegalize -cell \$_DFF_PP0_ x -cell \$_DLATCH_P_ x; opt_merge; opt_merge; opt_merge; opt_clean; delete t:\$scopeinfo; check; write_json $E/r.json" 2>/dev/null || exit 1
yosys -q -p "read_verilog -sv ${1:-$NL} build/cells.v; hierarchy -top tt_um_petrichip; proc; flatten; simplemap; delete t:\$scopeinfo t:sg13cmos5l_*; check; write_json $E/g.json" 2>/dev/null || exit 1
python3 equiv_split.py $E/r.json $E/g.json $E || exit 1
for x in rtl gates; do yosys -q -p "read_json $E/$x.json; opt_clean; aigmap; opt_clean; write_aiger -symbols -no-startoffset $E/$x.aig" || exit 1; done
yosys-abc -c "&r $E/rtl.aig; &ps; &r $E/gates.aig; &ps; cec -T 1500 $E/rtl.aig $E/gates.aig" | sed 's/.\[[0-9;]*m//g' | tail -n +2 | cut -c1-160 | head -12
