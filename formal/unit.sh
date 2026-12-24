#!/bin/sh
# Unbounded proofs of the two small blocks the whole-core checks leave free:
# the host SPI decoder and the data channel (FIFO order), each on its own
# Verilog module cut out of a generated core, every input free, from reset.
#
#   formal/unit.sh spi              petrichip_spi: covers, BMC base, k-induction
#   formal/unit.sh chan CORE        the channel module of CORE, at its own depth
#   formal/unit.sh spi-mutants      mutants_spi.tsv (each killed by its named p_*)
#   formal/unit.sh chan-mutants CORE  mutants_chan.tsv
#   formal/unit.sh same             every core in src/ and ci/configs/ holds exactly
#                                   the modules proved by "all"; exit 4 if not
#   formal/unit.sh fault spi|chan CORE "PROPS"   CORE has a planted fault: a trace from
#                                   reset must break one of PROPS (full.py faults)
#   formal/unit.sh all              the lot (no OCaml needed)
#
# CORE: a core file (default src/petrichip_core.v). Env: SOLVER (bitwuzla),
# K_IND (k-induction depth, 5), MUT_DEPTH_SPI (90), MUT_DEPTH_CHAN (16).
# A wire the properties name but the module lacks is an elaboration error: exit 3.
set -e
case $2 in ""|/*|spi|chan) ;; *) [ -f "$2" ] && set -- "$1" "$(pwd)/$2" ;; esac
cd "$(dirname "$0")"
F=$(pwd)
SOLVER=${SOLVER:-bitwuzla}
K_IND=${K_IND:-5}   # above 3: the pin synchronisers settle within the window
SRC=$F/../src/petrichip_core.v
BRC=$F/../ci/configs/feat-lean/petrichip_core.v
PLN=$F/../ci/configs/spec/petrichip_core.v   # the channel without a bridge (not the shipped one)
RC=0

module_text() { awk -v m="$2" '$1=="module" && $2==m {p=1} p {print} /^endmodule/ {p=0}' "$1"; }
sum() { cksum | cut -d' ' -f1,2; }

# setup spi|chan CORE: build dir $B, module $M, exposed wires, header files
setup() {
  U=$1; CORE=$2; DEFS=""
  if [ $U = spi ]; then
    M=petrichip_spi; TOP=spi_top; PROPS=spi_props.sv; MUTS=mutants_spi.tsv; B=build/unit_spi
    W="data_phase rw bitcnt rx tx"; mkdir -p $B
  else
    TOP=chan_top; PROPS=chan_props.sv; MUTS=mutants_chan.tsv; CHW=5; M=petrichip_channel
    if grep -q '^module petrichip_channel_br ' $CORE; then M=petrichip_channel_br; DEFS=-DBR; CHW=6; fi
    D=$(module_text $CORE $M | grep -c 'reg \[7:0\] tx_mem[0-9]*;')
    AB=$(awk -v d=$D 'BEGIN {while (2^a < d) a++; print a+0}')
    [ $D -ge 2 ] || { echo "FAIL: no TX FIFO found in $M of $CORE"; exit 4; }
    B=build/unit_${M}_d$D; mkdir -p $B
    echo "localparam integer D = $D, AB = $AB, CHW = $CHW;" > $B/unit_cfg.vh
    W="shreg tx_rp tx_wp rx_rp rx_wp tx_count rx_count"
    : > $B/unit_mem.vh
    i=0; while [ $i -lt $D ]; do
      W="$W tx_mem$i rx_mem$i"
      echo ".tx_mem$i(tx_mem[$i*8 +: 8]), .rx_mem$i(rx_mem[$i*8 +: 8])," >> $B/unit_mem.vh
      i=$((i + 1)); done
    DEFS="$DEFS -DDUT=$M"
  fi
  module_text $CORE $M > $B/dut.v
  [ -s $B/dut.v ] || { echo "FAIL: no module $M in $CORE"; exit 4; }
  : > $B/expose.ys; for w in $W; do echo "expose $M/w:$w" >> $B/expose.ys; done
}

# smt OUT "extra defines" [mutate-script] [properties to keep; default all]
smt() {
  keep=""; [ -z "$4" ] || { keep="chformal -assert -remove c:*"; for e in $4; do keep="$keep c:$e %d"; done; keep="$keep;"; }
  if ! yosys -q -l $1.yosys.log -p "read_verilog -sv $B/dut.v; hierarchy -top $M; proc; flatten;
      script $B/expose.ys; opt_clean; ${3:+script $3;}
      read_verilog -sv -formal -DFORMAL $DEFS $2 -I $B $PROPS; hierarchy -check -top $TOP; proc; flatten;
      $keep opt_clean; async2sync; dffunmap; check -assert; write_smt2 -wires $1.smt2" >/dev/null 2>&1; then
    echo "  FAIL: $1 does not elaborate"; tail -3 $1.yosys.log; exit 3; fi
}

# solve OUT TAG args... -> 0 pass, 1 fail; failing labels in OUT.fail
solve() {
  o=$1; log=$1.$2.log; shift 2
  yosys-smtbmc -s $SOLVER "$@" $o.smt2 > $log 2>&1 || true
  grep -o 'Assert failed in [^:]*: [A-Za-z_0-9.]*' $log | sed 's/.*: //' | sort -u > $o.fail || true
  if grep -q 'Status: PASSED' $log; then return 0; fi
  if grep -q 'Status: FAILED' $log; then return 1; fi
  echo "  solver error, see $log"; tail -5 $log; exit 3
}

prove() {
  echo "== $M ${D:+(depth $D) }from $(echo $CORE | sed "s|$F/../||")"
  smt $B/cov -DCOVER; smt $B/prf ""
  if solve $B/cov cover -c -t $1; then echo "  covers: all reached"
  else echo "  covers: NOT all reached: $(grep -o 'Unreached cover.*' $B/cov.cover.log | tr '\n' ' ')"; RC=1; fi
  if solve $B/prf bmc --presat -t $((K_IND + 1)); then echo "  base case (from reset, $((K_IND + 1)) steps): PASS"
  else echo "  base case FAIL: $(tr '\n' ' ' < $B/prf.fail)"; RC=1; fi
  if solve $B/prf ind -i --presat -t $K_IND; then echo "  k-induction $K_IND: PROVED"
  else echo "  not inductive at $K_IND: $(tr '\n' ' ' < $B/prf.fail)"; RC=1; fi
}

mutants() {   # mutants DEPTH
  killed=0; total=0
  grep -v '^#' $MUTS | grep -v '^ *$' > $B/muts
  while IFS='|' read -r id wire bit mode expect <&3; do
    id=$(echo $id); wire=$(echo $wire); bit=$(echo $bit); mode=$(echo $mode)
    case $id in br:*) [ $M = petrichip_channel_br ] || continue; id=${id#br:} ;; esac
    total=$((total + 1))
    yosys -q -p "read_verilog -sv $B/dut.v; hierarchy -top $M; proc; flatten; script $B/expose.ys; opt_clean;
      mutate -list 100000 -module $M -wire $wire -wirebit $bit -mode $mode -o $B/m_$id.all" >/dev/null 2>&1 || true
    grep '^mutate' $B/m_$id.all 2>/dev/null | head -1 > $B/m_$id.ys || true
    [ -s $B/m_$id.ys ] || { echo "  $id: NO-CANDIDATE ($mode at $wire[$bit])"; continue; }
    # only the named properties are left in, so no other one can take the credit
    smt $B/m_$id -DNO_LEMMAS $B/m_$id.ys "$expect"
    if solve $B/m_$id bmc -t $1; then echo "  $id: FAILED-CONTROL (not killed by $expect in $1 steps)"; continue; fi
    got=$(tr '\n' ' ' < $B/m_$id.fail)
    if [ -n "$got" ]; then killed=$((killed + 1)); echo "  $id: killed by $got(step $(sed -n 's/.*Checking assertions in step \([0-9]*\).*/\1/p' $B/m_$id.bmc.log | tail -1))"
    else echo "  $id: no property named, see $B/m_$id.bmc.log"; fi
  done 3< $B/muts
  echo "== mutants $M: $killed/$total killed by the named property"
  [ $killed = $total ] || RC=1
}

same() {
  s0=$(module_text $SRC petrichip_spi | sum)
  c0=$(module_text $PLN petrichip_channel | sum)
  b0=$(module_text $BRC petrichip_channel_br | sum)
  n=0
  for c in $SRC $F/../ci/configs/*/petrichip_core.v; do
    n=$((n + 1)); name=$(echo $c | sed "s|$F/../||")
    [ "$(module_text $c petrichip_spi | sum)" = "$s0" ] || { echo "  $name: a different petrichip_spi"; RC=4; }
    if grep -q '^module petrichip_channel_br ' $c
    then [ "$(module_text $c petrichip_channel_br | sum)" = "$b0" ] || { echo "  $name: a different petrichip_channel_br"; RC=4; }
    else [ "$(module_text $c petrichip_channel | sum)" = "$c0" ] || { echo "  $name: a different petrichip_channel"; RC=4; }; fi
  done
  [ $RC = 4 ] || echo "== same modules in all $n generated cores: the unit proofs cover each of them"
}

mode=$1; core=${2:-$SRC}
case $mode in
  spi) setup spi $SRC; prove 110 ;;
  chan) setup chan $core; prove 24 ;;
  spi-mutants) setup spi $SRC; mutants ${MUT_DEPTH_SPI:-90} ;;
  chan-mutants) setup chan $core; mutants ${MUT_DEPTH_CHAN:-16} ;;
  same) same ;;
  fault)
    [ $# = 4 ] && [ -f "$3" ] || { sed -n 2,22p "$0"; exit 2; }
    d=${MUT_DEPTH_SPI:-90}; [ $2 = spi ] || d=${MUT_DEPTH_CHAN:-16}
    setup $2 "$3"
    # lemmas out, only the named properties in: none other can take the credit
    smt $B/fault -DNO_LEMMAS "" "$4"
    if solve $B/fault bmc -t $d; then echo "  NOT CAUGHT by $4 in $d steps"; RC=1
    elif [ -s $B/fault.fail ]; then echo "  caught by $(tr '\n' ' ' < $B/fault.fail)"
    else echo "  no property named, see $B/fault.bmc.log"; RC=1; fi ;;
  all)
    same
    setup spi $SRC; prove 110; mutants ${MUT_DEPTH_SPI:-90}
    for c in $SRC $BRC $PLN; do setup chan $c; prove 24; mutants ${MUT_DEPTH_CHAN:-16}; done ;;
  *) sed -n 2,22p "$0"; exit 2 ;;
esac
exit $RC
