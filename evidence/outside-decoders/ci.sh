#!/bin/bash
# The whole experiment on one Ubuntu machine: simulate (two at a time), decode, compare.
set -u
cd "$(dirname "$0")/../.."
H=evidence/outside-decoders
export OUT=$PWD/out/t B=$PWD/out/b
mkdir -p "$OUT" "$B" out/log
{
  dpkg-query -W sigrok-cli 'libsigrok*' 'libsigrokdecode*' iverilog
  echo "installed files that differ from Ubuntu's packages (none expected):"
  dpkg --verify sigrok-cli libsigrok4t64 libsigrokdecode4 2>&1 | head
  sigrok-cli --version | head -12
  pip list 2>/dev/null | grep -i 'cocotb\|minimalmodbus'
  git log -1 --format='commit %H'
  sha256sum src/petrichip_core.v
} | tee out/log/versions.txt
sigrok-cli -L | sed -n '/protocol decoders/,$p' > out/log/decoders.txt
[ "$(wc -l < out/log/decoders.txt)" -gt 90 ] || { echo "sigrok-cli lists no protocol decoders"; exit 1; }

# compile once, before the two lanes start
CASES="onewire_reset modbus_rx four uart_spi_bridge4 uart_spi_bridge2 i2c_timeout i2c_ctrl i2c_ctrl_rw
 ws2812 spi_ctrl_1MHz i2c_referee uart_rx bridge_uart_spi uart_tx two_senders fair_senders spi_dev
 spi_ctrl_3MHz gpib_talker"
if [ -s $H/REUSE ]; then          # an earlier run's recordings, to try a decoder change only
  gh run download "$(cat $H/REUSE)" -n outside-traces -D "$OUT"; tar -C "$OUT" -xzf "$OUT/traces.tgz"
  echo "recordings reused from run $(cat $H/REUSE), except: ${AGAIN:-none}" | tee -a out/log/versions.txt
  AGAIN=${AGAIN:-}
else
  AGAIN=$CASES
fi
iverilog -g2012 -o "$B/feat-safe.vvp" -s tb $H/tb.v src/tt_um_petrichip.v src/petrichip_core.v
iverilog -g2012 -o "$B/big.vvp" -s tb $H/tb.v src/tt_um_petrichip.v ci/configs/big/petrichip_core.v
date -u +"simulations start %T"
if [ ! -s $H/REUSE ]; then python3 $H/ring.py | tee out/log/sim.txt; fi
python3 $H/decode.py "$OUT" token_ring || exit 1      # stop early if decoding does not work
echo $AGAIN | tr ' ' '\n' | xargs -P "$(nproc)" -n 1 timeout "$LIMIT" $H/run.sh 2>&1 | tee -a out/log/sim.txt
date -u +"simulations end   %T"
mkdir -p out/traces && tar -C "$OUT" -czf out/traces/traces.tgz --exclude=traces.tgz --exclude='*.bin' .
python3 $H/decode.py "$OUT" token_ring $CASES 2>&1 | tee out/log/decode.txt
code=${PIPESTATUS[0]}
date -u +"decoding end      %T"
cp "$OUT/results.json" out/log/ 2>/dev/null
exit "$code"
