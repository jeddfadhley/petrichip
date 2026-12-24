#!/bin/bash
# Part 3: the layout's netlist with its SDF in OSS CVC.  run_timing.sh CVC STDCELL.v UDP.v FINAL_DIR WORK_DIR LOG_DIR
C=$1; LIB=$2; UDP=$3; F=$4; W=$5; O=$6; cd "$(dirname "$0")" || exit 1; mkdir -p "$W" "$O"
NL=$F/nl/tt_um_petrichip.nl.v
slow=$F/sdf/nom_slow_1p08V_125C/tt_um_petrichip__nom_slow_1p08V_125C.sdf
fast=$F/sdf/nom_fast_1p32V_m40C/tt_um_petrichip__nom_fast_1p32V_m40C.sdf
python3 timed_cells.py $LIB $NL $W/timed.v || exit 1
for v in uart_tx four; do gzip -dc vec/$v.vec.gz > $W/$v.vec; done
{ echo "The simulator on one flop and one latch (check_cells.v)"
  python3 timed_sdf.py check_cells.sdf $W/check.sdf; sed "s#check_cells.sdf#$W/check.sdf#" check_cells.v > $W/check_cells.v
  $C -o $W/cc +maxdelays $W/check_cells.v -v $W/timed.v -v $UDP > $W/cc.txt 2>&1; $W/cc | sed -n '/^A:/,$p' | sed "s#$W/##g"; } > $O/timing-cells.log 2>&1
build() { # name sdf min|max [cell extra]
  rm -f $W/$1 $W/$1.sdf; python3 timed_sdf.py $2 $W/$1.sdf $4 $5 || return 1
  $C -o $W/$1 +$3delays "+define+SDF=\"$W/$1.sdf\"" $NL replay.v -v $W/timed.v -v $UDP > $W/$1.build 2>&1 || { tail -20 $W/$1.build; return 1; }
  grep -E "ERROR" $W/$1.build | head -5; }
run() { # name vec period [clocks]
  echo "$1, $2, $3 ns:"; ( time $W/$1 +vec=$W/$2.vec +period=$3 +n=${4:-0} ) > $W/run.txt 2>&1
  grep -m3 'ERROR\*\*' $W/run.txt && echo '  NOT A VALID RUN'
  python3 violations.py $W/run.txt $(python3 -c "print(int($3*1000))") | sed "s#$W/##g"
  grep "^pin 8" $W/run.txt > $W/$1-$2-$3.pin8; }
{ sha256sum $NL $slow $fast $LIB $UDP | sed "s#  .*/#  #"; $C 2>&1 | grep -m1 OSS_CVC
  echo; echo "== 20 ns, slow corner (1.08 V, 125 C, largest of each min:typ:max)"; build slow $slow max
  run slow uart_tx 20; echo "  UART line, clocks between edges: $(grep -o '+[0-9]*' $W/slow-uart_tx-20.pin8 | sort | uniq -c | xargs)"; run slow four 20
  echo; echo "== 20 ns, fast corner (1.32 V, -40 C, smallest of each min:typ:max)"; build fast $fast min
  run fast uart_tx 20; echo "  UART line, clocks between edges: $(grep -o '+[0-9]*' $W/fast-uart_tx-20.pin8 | sort | uniq -c | xargs)"; run fast four 20
  echo; echo "== Control for setup: the same slow corner, shorter periods"
  for p in 16 14 12 10; do run slow four $p; done; run slow uart_tx 6 3000
  echo; echo "== Control for hold: fast corner, 20 ns, one clock buffer late"
  for x in 0.3 0.6 1.5; do build late $fast min clkbuf_leaf_50_clk $x; run late four 20; done; } > $O/timing.log 2>&1
