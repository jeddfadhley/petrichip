#!/bin/sh
# PetriChip formal checks (lane E). Yosys + yosys-smtbmc, the owner's
# Chronium pattern (formal/run.sh there); .sby files beside this one do the
# same for SymbiYosys once it is installed.
#
#   formal/run.sh dry          tools, probe report against the core in src/
#                              (the stub today), and every file elaborates;
#                              no solver. Works now.
#   formal/run.sh selftest     the whole flow on formal/selftest/petrichip_core_ref.v
#                              (small: BMC + k-induction; mutants must FAIL)
#   formal/run.sh small        lane D's core at the small preset: BMC + k-induction
#   formal/run.sh full         lane D's core at the default preset: BMC
#   formal/run.sh mutants [small|full]   mutants on lane D's core; each must FAIL
#   formal/run.sh sample [N]   N random yosys mutations of lane D's small core
#   formal/run.sh selftest-mutants | selftest-sample [N]   the same on the self-test core
#
# Env: SOLVER (bitwuzla; yices is 30x slower here), DEPTH (small BMC, 12),
#      IND_DEPTH (k-induction, 4), FULL_DEPTH (8), CORE (src/petrichip_core.v),
#      CORE_SMALL (build/petrichip_core_small.v, see QUESTIONS-E Q1), DEFS
#      (extra yosys defines, e.g. -DPETRI_CFG_FROZEN), MUT_DEPTH (mutant BMC, 6),
#      NOMUT=1 (selftest without mutants).
set -e
cd "$(dirname "$0")"
F=$(pwd)
SOLVER=${SOLVER:-bitwuzla}   # yices stalls at step 2 on this design
DEPTH=${DEPTH:-12}
IND_DEPTH=${IND_DEPTH:-4}
FULL_DEPTH=${FULL_DEPTH:-8}
CORE=${CORE:-$F/../src/petrichip_core.v}
CORE_SMALL=${CORE_SMALL:-$F/build/petrichip_core_small.v}
REF=$F/selftest/petrichip_core_ref.v
STUB=$F/../src/petrichip_core_stub.v
PY="python3 -I"
mkdir -p build

tools() {
  miss=""
  for t in yosys yosys-smtbmc; do command -v $t >/dev/null || miss="$miss $t"; done
  for t in yices-smt2 bitwuzla boolector z3 sby; do
    if command -v $t >/dev/null; then echo "  have $t"; else echo "  no   $t"; fi
  done
  [ -z "$miss" ] || { echo "missing required:$miss"; exit 2; }
  echo "  have yosys $(yosys -V | cut -d' ' -f2)"
}

# cfgh NAME -> build/NAME/petri_cfg.vh from sw/petri/config.py
cfgh() {
  mkdir -p build/$1
  $PY gen_cfg.py $1 build/$1/petri_cfg.vh
}

# prep_core NAME CORE [--report]: wire list + wrapper for that core
prep_core() {
  B=build/$1
  yosys -q -p "read_verilog -sv -I $B $2; hierarchy -top petrichip_core; proc; flatten; select -write $B/wires.txt petrichip_core/w:*" >/dev/null
  $PY gen_wrap.py wrap $B/petri_cfg.vh probes.map $B/wires.txt $B $3
}

# smt NAME CORE OUT [mutate-script]: build OUT.smt2
smt() {
  B=build/$1
  yosys -q -l $3.yosys.log -p "read_verilog -sv -I $B $2; hierarchy -top petrichip_core; proc; flatten;
    script $B/expose.ys; opt_clean; ${4:+script $4;}
    read_verilog -sv -formal -DFORMAL $DEFS -I $B petri_props.sv $B/petri_formal_top.sv;
    hierarchy -top petri_formal_top; proc; flatten; memory -nomap; opt_clean; async2sync; dffunmap;
    write_smt2 -wires $3.smt2" >/dev/null
}

# bmc OUT DEPTH [ind] -> 0 pass, 1 fail; failing labels in OUT.fail
bmc() {
  log=$1.${3:-bmc}.log
  if [ "$3" = ind ]; then opt=-i; else opt=; fi
  yosys-smtbmc -s $SOLVER $opt $KEEP --presat -t $2 $1.smt2 > $log 2>&1 || true
  grep -o 'Assert failed in [^:]*: [A-Za-z_0-9.]*' $log | sed 's/.*: //; s/^props\.//' | sort -u > $1.fail || true
  if grep -q 'Status: PASSED' $log; then return 0; fi
  if grep -q 'Status: FAILED' $log; then return 1; fi
  echo "  solver error, see $log"; tail -5 $log; exit 3
}

check() {   # check NAME CORE : BMC (+ k-induction when IND=1)
  cfgh $1; prep_core $1 $2
  smt $1 $2 build/$1/core
  d=$DEPTH; [ "$1" = full ] && d=$FULL_DEPTH
  echo "== $1: BMC depth $d ($SOLVER)"
  if bmc build/$1/core $d; then echo "  PASS"; else echo "  FAIL: $(tr '\n' ' ' < build/$1/core.fail)"; RC=1; fi
  if [ "$IND" = 1 ]; then
    echo "== $1: k-induction depth $IND_DEPTH"
    if bmc build/$1/core $IND_DEPTH ind; then echo "  PROVED"; else echo "  not inductive at $IND_DEPTH: $(tr '\n' ' ' < build/$1/core.fail)"; RC=1; fi
  fi
}

# mutants NAME CORE: every line of mutants.tsv must FAIL one of its named properties
mutants() {
  M=$1; cfgh $M; prep_core $M $2 >/dev/null
  B=build/$M; d=$DEPTH; [ "$M" = full ] && d=$FULL_DEPTH
  killed=0; total=0
  grep -v '^#' mutants.tsv | grep -v '^ *$' > $B/mutants.list
  while IFS='|' read name probe bit mode expect; do
    name=$(echo $name); probe=$(echo $probe); bit=$(echo $bit); mode=$(echo $mode); expect=$(echo $expect)
    total=$((total + 1))
    set -- $($PY gen_wrap.py mutant $B/petri_cfg.vh probes.map $probe "$bit")
    wire=$1; wbit=$2
    yosys -q -p "read_verilog -sv -I $B $CUR; hierarchy -top petrichip_core; proc; flatten;
      script $B/expose.ys; opt_clean; mutate -list 100000 -module petrichip_core -wire $wire -wirebit $wbit -mode $mode -o $B/m_$name.ys" >/dev/null 2>&1
    n=$(grep -c '^mutate' $B/m_$name.ys || true)
    if [ "$n" = 0 ]; then echo "  $name: NO-CANDIDATE ($wire[$wbit] has no reader)"; continue; fi
    smt $M $CUR $B/m_$name $B/m_$name.ys
    if KEEP=--keep-going bmc $B/m_$name ${MUT_DEPTH:-6}; then
      echo "  $name: FAILED-CONTROL (all properties pass; $mode on $n reader(s) of $wire[$wbit])"
    else
      hit=""; for e in $expect; do grep -qx "$e" $B/m_$name.fail && hit="$hit $e"; done
      got=$(tr '\n' ' ' < $B/m_$name.fail)
      if [ -n "$hit" ]; then killed=$((killed + 1)); echo "  $name: killed by$hit  (all: $got)"
      else echo "  $name: WRONG-PROPERTY (expected $expect, got $got)"; fi
    fi
  done < $B/mutants.list
  echo "== mutants $M: $killed/$total killed by the named property"
  [ $killed = $total ] || RC=1
}

# sample NAME CORE N: N random mutations anywhere in the core (mcy-style);
# reports how many some property kills. Survivors may be equivalent mutants.
sample() {
  M=$1; cfgh $M; prep_core $M $2 >/dev/null; B=build/$M
  yosys -q -p "read_verilog -sv -I $B $2; hierarchy -top petrichip_core; proc; flatten;
    script $B/expose.ys; opt_clean; mutate -list $3 -seed ${SEED:-1} -module petrichip_core -o $B/sample.ys" >/dev/null 2>&1
  i=0; k=0
  while read -r line; do
    i=$((i + 1)); echo "$line" > $B/s_$i.ys
    smt $M $2 $B/s_$i $B/s_$i.ys
    w=$(echo "$line" | sed 's/.*-wire \([^ ]*\) -wirebit \([0-9]*\).*/\1[\2]/'); md=$(echo "$line" | awk '{print $3}')
    if KEEP=--keep-going bmc $B/s_$i ${MUT_DEPTH:-6}; then echo "  s$i $md $w: survived"
    else k=$((k + 1)); echo "  s$i $md $w: killed by $(tr '\n' ' ' < $B/s_$i.fail)"; fi
  done < $B/sample.ys
  echo "== sample $M: $k/$i random mutants killed"
}

RC=0
mode=${1:-dry}
case $mode in
  dry)
    echo "== tools"; tools
    for c in small full; do cfgh $c; done
    core=$STUB; [ -f "$CORE" ] && core=$CORE
    echo "== probes in $(basename $core) (full preset)"
    prep_core full $core --report
    echo "== elaborate properties + wrapper on the self-test core (small, full)"
    for c in small full; do
      prep_core $c $REF >/dev/null
      yosys -q -p "read_verilog -sv -I build/$c $REF; hierarchy -top petrichip_core; proc; flatten;
        script build/$c/expose.ys; read_verilog -sv -formal -DFORMAL -I build/$c petri_props.sv build/$c/petri_formal_top.sv;
        hierarchy -top petri_formal_top; proc; check -assert" >/dev/null
      echo "  $c: ok ($(grep -v '^#' mutants.tsv | grep -c . | tr -d ' ') mutants, $(grep -c 'assert (' petri_props.sv | tr -d ' ') assert sites)"
    done
    echo "DRY RUN OK" ;;
  selftest)
    CUR=$REF; IND=1 check small $REF
    [ -n "$NOMUT" ] || mutants small $REF ;;
  selftest-mutants) CUR=$REF; mutants small $REF ;;
  selftest-sample) sample small $REF ${2:-8} ;;
  sample) [ -f "$CORE_SMALL" ] || { echo "no $CORE_SMALL"; exit 2; }; sample small $CORE_SMALL ${2:-8} ;;
  small) [ -f "$CORE_SMALL" ] || { echo "no $CORE_SMALL (QUESTIONS-E Q1)"; exit 2; }
    CUR=$CORE_SMALL; IND=1 check small $CORE_SMALL ;;
  full) [ -f "$CORE" ] || { echo "no $CORE yet (lane D)"; exit 2; }
    CUR=$CORE; check full $CORE ;;
  mutants) c=${2:-small}; CUR=$CORE; [ $c = small ] && CUR=$CORE_SMALL
    [ -f "$CUR" ] || { echo "no $CUR"; exit 2; }
    mutants $c $CUR ;;
  *) sed -n 2,20p "$0"; exit 2 ;;
esac
exit $RC
