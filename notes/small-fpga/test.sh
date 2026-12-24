#!/bin/bash
# Simulation, then two controls that must fail, then the same bench on the iCE40 and ECP5 netlists.
#   test.sh WORK_DIR [netlist]        needs iverilog, and yosys for the netlists
cd "$(dirname "$0")"; W=$1; mkdir -p "$W"; bad=0
sim() { local want=$1 name=$2 r ok; shift 2
  : > "$W/t.log"; iverilog -g2012 -o "$W/t.vvp" "$@" 2> "$W/t.err" && vvp "$W/t.vvp" > "$W/t.log"
  grep -q '^PASS$' "$W/t.log" && r=PASS || r=FAIL
  [ -s "$W/t.log" ] || { r="NO RESULT"; head -3 "$W/t.err"; }
  [ "$r" = $want ] && ok=ok || { ok=UNEXPECTED; bad=1; }
  echo "$ok  $name: $r (wanted $want)  $(grep 'UART out\|timeout' "$W/t.log")"; }
for c in 0 1; do for b in 434 217; do sim PASS "RTL CRC=$c B=$b" -DCRC=$c -DB=$b tb.v top.v fixed.v; done; done
sim PASS "RTL CRC=1, constants for a 25 MHz clock, 120 bytes" -DCRC=1 -DN=120 -DB=217 -DH=4 -DQ=62 tb.v top.v fixed.v
sim FAIL "control: bit time 1/16 too long" -DCRC=1 -DB=461 -DPB=434 tb.v top.v fixed.v
sed "s/16'hA001/16'h8408/" top.v > "$W/poly.v"; cmp -s top.v "$W/poly.v" && { echo "control did not change top.v"; bad=1; }
sim FAIL "control: CRC with another polynomial" -DCRC=1 tb.v "$W/poly.v" fixed.v
if [ "$2" = netlist ]; then
  D=$(yosys-config --datdir)
  # Yosys leaves the open-drain pads as $_TBUF_ ; nextpnr makes them pad cells
  echo 'module \$_TBUF_ (input A, E, output Y); assign Y = E ? A : 1'"'"'bz; endmodule' > "$W/tbuf.v"
  for c in 0 1; do
    yosys -q -p "read_verilog top.v fixed.v; chparam -set CRC $c top; synth_ice40 -device u -top top; write_verilog -noattr $W/ice$c.v" || bad=1
    sim PASS "iCE40 netlist CRC=$c" -DNETLIST -DCRC=$c -DNO_ICE40_DEFAULT_ASSIGNMENTS tb.v "$W/ice$c.v" "$W/tbuf.v" "$D/ice40/cells_sim.v"
    yosys -q -p "read_verilog top.v fixed.v; chparam -set CRC $c top; synth_ecp5 -top top; write_verilog -noattr $W/ecp$c.v" || bad=1
    sim PASS "ECP5 netlist CRC=$c" -DNETLIST -DCRC=$c -DNO_INCLUDES -I"$D/ecp5" tb.v "$W/ecp$c.v" "$W/tbuf.v" "$D/ecp5/cells_sim.v"
  done
fi
[ $bad = 0 ] && echo "ALL AS EXPECTED" || echo "NOT AS EXPECTED"; exit $bad
