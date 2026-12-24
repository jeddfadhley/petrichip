#!/bin/bash
# ci.sh STEP DUMPS SIGROK_TEST, on the runner only.
set -euo pipefail
cd "$(dirname "$0")/../../.."
H=evidence/outside-decoders/replay STEP=$1 DUMPS=$2 STEST=$3
mkdir -p out/log
if [ "$STEP" = inventory ]; then      # looks at names, rates and descriptions; decodes nothing
  nproc
  python3 $H/inventory.py "$DUMPS" > out/log/inventory.tsv
  wc -l out/log/inventory.tsv
  (cd "$DUMPS" && find README uart i2c spi -iname 'README*' | sort | while read -r f; do echo "=== $f"; cat "$f"; done) > out/log/readmes.txt
  (cd "$STEST" && git log -1 --format='sigrok-test %H' && find decoder/test -name test.conf | sort | while read -r f; do echo "=== $f"; cat "$f"; done) > out/log/testconf.txt
fi
if [ "$STEP" = replay ] || [ "$STEP" = explain ]; then
  python3 $H/inventory.py "$DUMPS" > out/inventory.tsv
  (cd "$STEST" && find decoder/test -name test.conf | sort | while read -r f; do echo "=== $f"; cat "$f"; done) > out/testconf.txt
  python3 $H/choose.py out/testconf.txt out/inventory.tsv | diff - $H/chosen.tsv || { echo "the committed list is not what the rule gives"; exit 1; }
  echo "the committed list follows from the rule" | tee out/log/list.txt
  verilator --cc --exe --build -j 2 -O3 --x-assign fast --x-initial fast --noassert --no-timing --output-split 0 \
    -CFLAGS "-O3" -MAKEFLAGS "OPT_FAST=-O3 OPT_SLOW=-O1" -Wno-fatal -Wno-lint -Wno-style --Mdir out/ver -o replay \
    --top-module tt_um_petrichip src/tt_um_petrichip.v src/petrichip_core.v "$PWD/$H/replay.cpp" > out/log/build.txt 2>&1 || { tail -30 out/log/build.txt; exit 1; }
  { verilator --version; dpkg-query -W sigrok-cli libsigrokdecode4; dpkg --verify sigrok-cli libsigrokdecode4; git log -1 --format='commit %H'; git -C "$DUMPS" log -1 --format='sigrok-dumps %H'; } | tee out/log/versions.txt
  mkdir -p out/work; date -u +%T
  if [ "$STEP" = explain ]; then
    timeout 600 python3 $H/explain.py "$DUMPS" "$PWD/out/ver/replay" out/work $H/chosen.tsv 2>&1 | tee out/log/explain.txt
    exit 0
  fi
  # ONLY: a list of cases, to finish a run that met the time limit
  if [ -n "${ONLY:-}" ]; then grep -E "^(case|$(echo "$ONLY" | tr ' ' '|'))	" $H/chosen.tsv; else cat $H/chosen.tsv; fi > out/list.tsv
  code=0
  timeout "$SECONDS_ALLOWED" python3 $H/replay.py "$DUMPS" "$PWD/out/ver/replay" out/work < out/list.tsv 2>&1 | tee out/log/replay.txt | cut -c1-200 || code=$?
  [ $code != 124 ] || echo "TIME LIMIT: cases without a line were not run"
  cp out/work/replay.json out/log/ 2>/dev/null || true
  date -u +%T
  [ $code = 0 ] || { echo "replay.py did not finish cleanly: exit code $code"; exit 1; }
fi
