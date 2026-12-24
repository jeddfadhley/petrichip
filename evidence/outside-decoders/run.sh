#!/bin/sh
# OUT=DIR B=DIR run.sh CASE...: simulate each case on the RTL. Pin traces and
# what was sent go to OUT, compiled simulators to B. Use a fresh OUT.
# uart_spi_bridge4 needs the "big" core: it does not fit the shipped sizes.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
export ROOT=$(cd "$HERE/../.." && pwd)
export OUT="${OUT:?}" B="${B:?}"
mkdir -p "$OUT" "$B"
export PYTHONPATH="$HERE:$ROOT/sw"
LIB=$(cocotb-config --lib-dir)
export PYGPI_PYTHON_BIN=$(cocotb-config --python-bin)
export LIBPYTHON_LOC=$(cocotb-config --libpython)
for c in "$@"; do
  P=feat-safe; CORE=$ROOT/src/petrichip_core.v
  [ "$c" = uart_spi_bridge4 ] && { P=big; CORE=$ROOT/ci/configs/big/petrichip_core.v; }
  [ -f "$B/$P.vvp" ] || iverilog -g2012 -o "$B/$P.vvp" -s tb "$HERE/tb.v" "$ROOT/src/tt_um_petrichip.v" "$CORE"
  COCOTB_TEST_MODULES=bench COCOTB_TEST_FILTER="$c\$" TOPLEVEL=tb COCOTB_TOPLEVEL=tb PETRI_PRESET=$P \
    COCOTB_RESULTS_FILE="$OUT/$c.xml" COCOTB_LOG_LEVEL=WARNING \
    vvp -M "$LIB" -m libcocotbvpi_icarus "$B/$P.vvp" "+trace=$OUT/$c.trace" > "$OUT/$c.simlog" 2>&1 || true
  if [ -f "$OUT/$c.json" ] && [ -f "$OUT/$c.xml" ] && ! grep -q "<failure\|<error" "$OUT/$c.xml"; then
    echo "sim $c ok"
  else
    echo "sim $c FAILED"; tail -15 "$OUT/$c.simlog"
  fi
done
