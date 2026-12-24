#!/bin/sh
# Part 1: fuzz the layout's netlist against ref.h, then the planted faults. About 90 minutes.
cd "$(dirname "$0")" || exit 1; ROOT=$(cd .. && pwd); . ./env.sh; mkdir -p build logs
{ sh build_fuzz.sh fuzz || exit 1
  echo "netlist $NL_SHA  $(basename "$NL")"; for f in fuzz.cpp ref.h cells.py udp_fast.v; do echo "$(sha $f)  $f"; done
  sed 's/module ihp_/module f_/' udp_fast.v > build/f.v
  iverilog -g2012 -o build/cu "$PDK_CELLS/sg13cmos5l_udp.v" build/f.v check_udp.v && echo "cell tables: $(vvp build/cu)"
  echo "random nets, 30,000 clocks each after loading:"; ./build/fuzz/fuzz 1 ${SEEDS:-400} 30000
  echo "echo nets with a fast host:"; ./build/fuzz/fuzz 1 ${ECHO_SEEDS:-60} 30000 1
} > logs/fuzz.log 2>&1
python3 faults.py ${PER_KIND:-3} 1 > logs/faults.log 2>&1
