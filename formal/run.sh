#!/bin/sh
# PetriChip formal checks (lane E). Yosys + yosys-smtbmc, the owner's
# Chronium pattern (formal/run.sh there); .sby files beside this one do the
# same for SymbiYosys once it is installed.
#
#   formal/run.sh dry          tools, probe report against the core in src/
#                              (the stub today), and every file elaborates;
#                              no solver. Works now.
#   formal/run.sh selftest     the whole flow on formal/selftest/petrichip_core_ref.v
#                              (tiny preset: BMC + k-induction; mutants must FAIL)
#   formal/run.sh list-mutants [--json]    control ids (and expected properties)
#   formal/run.sh mutant ID [tiny|small|full]   one control (tiny = self-test core)
#   formal/run.sh small        lane D's core at the small preset: BMC + k-induction
#   formal/run.sh full         lane D's core at the default preset: BMC
#   formal/run.sh mid|big      ci/configs/{mid,big} cores: BMC (FULL_DEPTH)
#   formal/run.sh preset NAME  any hw preset: ci/configs/NAME (fit-default, feat-lean,
#                              ...) BMC at FULL_DEPTH; small-* (build/core_NAME.v from
#                              generate.exe -config NAME) BMC DEPTH + k-induction
#   formal/run.sh mutants [small|full]   mutants on lane D's core; each must FAIL
#   formal/run.sh sample [N]   N random yosys mutations of lane D's small core
#   formal/run.sh feat-mutants [PRESET]  mutants_feat.tsv on small-feat-lean
#   formal/run.sh latch-mutants [PRESET] mutants_latch.tsv on small-lean-latch
#   formal/run.sh host-mutants [PRESET]  mutants_host.tsv
#                              (FIFO contents and host reads; default small-feat-lean)
#   formal/unit.sh ...         the SPI decoder and the channel alone (unbounded, every build)
#   formal/run.sh selftest-mutants | selftest-sample [N]   the same on the self-test core
#
# Env: SOLVER (bitwuzla; yices is 30x slower here), DEPTH (small BMC, 12),
#      IND_DEPTH (k-induction, 4), FULL_DEPTH (5), CORE (src/petrichip_core.v),
#      CORE_SMALL (build/petrichip_core_small.v: hw generate.exe -small), DEFS
#      (extra yosys defines, e.g. -DPETRI_CFG_FROZEN), MUT_DEPTH (mutant BMC, 6),
#      NOMUT=1 (selftest without mutants).
# A real-core run whose core lacks any probe wire FAILS (exit 4): an unmapped
# probe means nothing was checked, never a pass.
set -e
cd "$(dirname "$0")"
F=$(pwd)
SOLVER=${SOLVER:-bitwuzla}   # yices stalls at step 2 on this design
DEPTH=${DEPTH:-12}
IND_DEPTH=${IND_DEPTH:-4}
FULL_DEPTH=${FULL_DEPTH:-5}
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

# map_for NAME: the self-test core (tiny) has identity names, every other
# preset is the Hardcaml core
map_for() { if [ -n "$MAPF" ]; then echo $MAPF; elif [ "$1" = tiny ]; then echo probes_ref.map; else echo probes.map; fi; }

# prep_core NAME CORE [--report]: wire list + wrapper for that core
prep_core() {
  B=build/$1
  yosys -q -p "read_verilog -sv -I $B $2; hierarchy -top petrichip_core; proc; flatten; select -write $B/wires.txt petrichip_core/w:*" >/dev/null
  $PY gen_wrap.py wrap $B/petri_cfg.vh $(map_for $1) $B/wires.txt $B $3
}

# the self-test core (tiny) clears synchronously; the Hardcaml core resets
# its state flops asynchronously from the synchronised reset
# PETRI_HOST: FIFO contents and host read-back, every real core
sync_def() { if [ "$1" = tiny ]; then printf -- '-DPETRI_SYNC_RESET '; else printf -- '-DPETRI_HOST '; fi
  grep -q 'petrichip_regs\.cfg_pulse$' build/$1/wires.txt 2>/dev/null && printf -- '-DPETRI_LATCH_CFG '; true; }

# (latch config, Config.latch_cfg, is detected from the core's wires)
# smt NAME CORE OUT [mutate-script]: build OUT.smt2
smt() {
  B=build/$1
  yosys -q -l $3.yosys.log -p "read_verilog -sv -I $B $2; hierarchy -top petrichip_core; proc; flatten;
    script $B/expose.ys; opt_clean; ${4:+script $4;}
    read_verilog -sv -formal -DFORMAL $DEFS $(sync_def $1) -I $B petri_props.sv $B/petri_formal_top.sv;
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
  d=$DEPTH; case $1 in tiny|small|small-*) ;; *) d=$FULL_DEPTH ;; esac
  echo "== $1: BMC depth $d ($SOLVER)"
  if bmc build/$1/core $d; then echo "  PASS"; else echo "  FAIL: $(tr '\n' ' ' < build/$1/core.fail)"; RC=1; fi
  if [ "$IND" = 1 ]; then
    echo "== $1: k-induction depth $IND_DEPTH"
    if bmc build/$1/core $IND_DEPTH ind; then echo "  PROVED"; else echo "  not inductive at $IND_DEPTH: $(tr '\n' ' ' < build/$1/core.fail)"; RC=1; fi
  fi
}

# mutants.tsv: one control per line, "id | probe | bit | mode | expected"
mlist() { grep -v '^#' ${MUTS:-mutants.tsv} | grep -v '^ *$'; }

# one_mutant NAME CORE ID: the fault must give a counterexample from one of
# its expected properties. Prints one result line; returns 0 if killed.
one_mutant() {
  M=$1; CUR=$2; B=build/$M; d=${MUT_DEPTH:-6}
  line=$(mlist | awk -F'|' -v id="$3" '{l=$0; k=$1; gsub(/ /,"",k)} k==id {print l}')
  [ -n "$line" ] || { echo "  $3: no such mutant (run.sh list-mutants)"; return 1; }
  name=$(echo "$line" | cut -d'|' -f1 | tr -d ' '); probe=$(echo "$line" | cut -d'|' -f2 | tr -d ' ')
  bit=$(echo "$line" | cut -d'|' -f3 | tr -d ' '); mode=$(echo "$line" | cut -d'|' -f4 | tr -d ' ')
  expect=$(echo "$line" | cut -d'|' -f5)
  case $probe in
    =*) wire=${probe#=}; wbit=$bit ;;           # a raw design wire (e.g. a port)
    *) wb=$($PY gen_wrap.py mutant $B/petri_cfg.vh $(map_for $M) $probe "$bit" $B/wires.txt); wire=${wb% *}; wbit=${wb#* } ;;
  esac
  yosys -q -p "read_verilog -sv -I $B $CUR; hierarchy -top petrichip_core; proc; flatten;
    script $B/expose.ys; opt_clean; mutate -list 100000 -module petrichip_core -wire $wire -wirebit $wbit -mode $mode -o $B/m_$name.ys" >/dev/null 2>&1 || true
  if ! grep -q '^mutate' $B/m_$name.ys 2>/dev/null; then
    echo "  $name: NO-CANDIDATE (no $mode site at $wire[$wbit])"; return 1; fi
  head -1 $B/m_$name.ys > $B/m_$name.one && mv $B/m_$name.one $B/m_$name.ys
  smt $M $CUR $B/m_$name $B/m_$name.ys
  if KEEP=--keep-going bmc $B/m_$name $d; then
    echo "  $name: FAILED-CONTROL (every property passes with $mode at $wire[$wbit])"; return 1; fi
  hit=""; for e in $expect; do grep -qx "$e" $B/m_$name.fail && hit="$hit $e"; done
  got=$(tr '\n' ' ' < $B/m_$name.fail)
  if [ -n "$hit" ]; then echo "  $name: killed by$hit  (all: $got)"; return 0; fi
  echo "  $name: WRONG-PROPERTY (expected $expect, got $got)"; return 1
}

# mutants NAME CORE: every control in mutants.tsv
mutants() {
  cfgh $1; prep_core $1 $2 >/dev/null
  killed=0; total=0
  for id in $(mlist | cut -d'|' -f1 | tr -d ' '); do
    total=$((total + 1)); if one_mutant $1 $2 $id; then killed=$((killed + 1)); fi
  done
  echo "== mutants $1: $killed/$total killed by the named property"
  [ $killed = $total ] || RC=1
}

# wire_mutant NAME CORE: MOSI and SCK swapped at the SPI decoder's instance (a
# wiring fault, which yosys mutate cannot make) must be caught by p_spi_wires
wire_mutant() {
  B=build/$1
  awk '/^ *petrichip_spi$/ {i=1} i && /\.mosi\(/ {sub(/\.mosi\(/, ".SWAP("); }
       i && /\.sck\(/ {sub(/\.sck\(/, ".mosi(")} i && /\.SWAP\(/ {sub(/\.SWAP\(/, ".sck(")}
       i && /;/ {i=0} {print}' $2 > $B/m_spi_swap.v
  if cmp -s $2 $B/m_spi_swap.v; then echo "  spi_swap: NO-CANDIDATE"; return 1; fi
  smt $1 $B/m_spi_swap.v $B/m_spi_swap
  if KEEP=--keep-going bmc $B/m_spi_swap ${MUT_DEPTH:-6}; then echo "  spi_swap: FAILED-CONTROL"; return 1; fi
  if grep -qx p_spi_wires $B/m_spi_swap.fail; then echo "  spi_swap: killed by p_spi_wires (all: $(tr '\n' ' ' < $B/m_spi_swap.fail))"; return 0; fi
  echo "  spi_swap: WRONG-PROPERTY (got $(tr '\n' ' ' < $B/m_spi_swap.fail))"; return 1
}

# need_probes NAME CORE: every probe wire must exist in CORE, else FAIL (exit 4)
need_probes() {
  if ! out=$(prep_core $1 $2); then
    echo "$out"
    echo "FAIL: probes not mapped in $(basename $2) ($1): nothing was checked"
    exit 4
  fi
}

# core_for small|full|tiny -> path of the core to check
core_for() {
  case $1 in tiny) echo $REF ;; small) echo $CORE_SMALL ;; full) echo $CORE ;;
    *) if [ -f $F/../ci/configs/$1/petrichip_core.v ]; then echo $F/../ci/configs/$1/petrichip_core.v
       else echo $F/build/core_$1.v; fi ;;   # small-*: generate.exe -config NAME > build/core_NAME.v
  esac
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
    for c in tiny small full; do cfgh $c; done
    core=$STUB; [ -f "$CORE" ] && core=$CORE
    echo "== probes in $(basename $core) (full preset)"
    prep_core full $core --report
    echo "== elaborate properties + wrapper on the self-test core (tiny, full)"
    for c in tiny full; do
      MAPF=probes_ref.map prep_core $c $REF >/dev/null
      yosys -q -p "read_verilog -sv -I build/$c $REF; hierarchy -top petrichip_core; proc; flatten;
        script build/$c/expose.ys; read_verilog -sv -formal -DFORMAL -I build/$c petri_props.sv build/$c/petri_formal_top.sv;
        hierarchy -top petri_formal_top; proc; check -assert" >/dev/null
      echo "  $c: ok ($(grep -v '^#' mutants.tsv | grep -c . | tr -d ' ') mutants, $(grep -c 'assert (' petri_props.sv | tr -d ' ') assert sites)"
    done
    echo "DRY RUN OK" ;;
  selftest)          # the flow on the self-test core, tiny preset: BMC + k-induction
    CUR=$REF; IND=1 check tiny $REF
    [ -n "$NOMUT" ] || mutants tiny $REF ;;
  selftest-mutants) mutants tiny $REF ;;
  feat-mutants)      # mutants_feat.tsv on small-feat-lean (SPEC 1.5 + lean controls)
    c=${2:-small-feat-lean}; core=$(core_for $c); [ -f "$core" ] || { echo "no $core"; exit 2; }
    cfgh $c; need_probes $c $core
    MUTS=mutants_feat.tsv mutants $c $core ;;
  latch-mutants)     # mutants_latch.tsv on small-lean-latch (latch config controls)
    c=${2:-small-lean-latch}; core=$(core_for $c); [ -f "$core" ] || { echo "no $core"; exit 2; }
    cfgh $c; need_probes $c $core
    MUTS=mutants_latch.tsv mutants $c $core ;;
  host-mutants)      # mutants_host.tsv: FIFO contents and host read-back
    c=${2:-small-feat-lean}; core=$(core_for $c); [ -f "$core" ] || { echo "no $core"; exit 2; }
    cfgh $c; need_probes $c $core
    MUTS=mutants_host.tsv mutants $c $core
    wire_mutant $c $core || RC=1 ;;
  selftest-sample) sample tiny $REF ${2:-8} ;;
  list-mutants)
    if [ "$2" = --json ]; then
      printf '['; mlist | cut -d'|' -f1 | tr -d ' ' | awk '{printf "%s\"%s\"", (NR>1?",":""), $0}'; echo ']'
    else mlist | cut -d'|' -f1,5 | sed 's/ *| */  -> /'; fi ;;
  mutant)            # mutant ID [tiny|small|full]: run one control
    c=${3:-tiny}; core=$(core_for $c); [ -f "$core" ] || { echo "no $core"; exit 2; }
    cfgh $c; need_probes $c $core
    one_mutant $c $core $2 || RC=1 ;;
  sample) core=$(core_for ${3:-small}); [ -f "$core" ] || { echo "no $core"; exit 2; }; cfgh ${3:-small}; need_probes ${3:-small} $core; sample ${3:-small} $core ${2:-8} ;;
  small|full|mid|big|preset)
    # preset NAME: any hw preset (ci/configs/NAME, else build/core_NAME.v);
    # small and small-* also get k-induction, the rest BMC at FULL_DEPTH
    n=$mode; [ $mode = preset ] && n=$2
    core=$(core_for $n); [ -f "$core" ] || { echo "no $core (generate.exe -small / -config $n)"; exit 2; }
    cfgh $n; need_probes $n $core
    CUR=$core; IND=0; case $n in small|small-*) IND=1 ;; esac; check $n $core ;;
  mutants) c=${2:-small}; core=$(core_for $c); [ -f "$core" ] || { echo "no $core"; exit 2; }
    cfgh $c; need_probes $c $core
    mutants $c $core ;;
  wire-mutant) c=${2:-small-feat-lean}; cfgh $c; need_probes $c $(core_for $c); wire_mutant $c $(core_for $c) || RC=1 ;;
  *) sed -n 2,30p "$0"; exit 2 ;;
esac
exit $RC
