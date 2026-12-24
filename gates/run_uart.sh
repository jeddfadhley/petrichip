#!/bin/sh
# Part 2: how long is a UART bit on the layout's netlist? No delays, the PDK's own cell functions, Icarus.
# nets/uart_tx.pn is loaded over SPI and sends 0x55 0x55 0x00 0xA6 (gates/vec/uart_tx.vec.gz, recorded by vectors.py).
cd "$(dirname "$0")" || exit 1; ROOT=$(cd .. && pwd); . ./env.sh; mkdir -p build logs
perl -0pe 's/\bspecify\b.*?\bendspecify\b//gs; s/\bdelayed_(\w+)/$1/g' "$PDK_CELLS/sg13cmos5l_stdcell.v" > build/func.v
gzip -dc vec/uart_tx.vec.gz > build/uart_tx.vec
iverilog -g2012 -s replay -o build/uart_gl "$NL" build/func.v "$PDK_CELLS/sg13cmos5l_udp.v" replay.v 2>/dev/null || exit 1
{ echo "netlist $NL_SHA"; iverilog -V 2>/dev/null | head -1; vvp build/uart_gl +vec=build/uart_tx.vec | grep -v finish; } > build/uart.txt
python3 - > logs/uart.log <<'P'
import re
t = open("build/uart.txt").read(); print(t)
e = [(int(b), int(a)) for a, b in re.findall(r"-> (\d) at clock (\d+)", t)]
start = next(i for i, x in enumerate(e) if x[1] == 0 and i > 0); e = e[start:]
at = lambda c: [v for k, v in e if k <= c][-1]
for f in range(4):
    s = e[0][0] + f * 4340; bits = [at(s + 434 * i + 217) for i in range(10)]
    print(f"frame {f + 1}: starts at clock {s}, line {''.join(map(str, bits))}, byte 0x{sum(b << i for i, b in enumerate(bits[1:9])):02X}")
off = [k for k, _ in e if (k - e[0][0]) % 434]
one = sum(b[0] - a[0] == 434 for a, b in zip(e, e[1:]))
print(f"{len(e)} edges of the line; {len(off)} not a whole number of 434 clocks after the first; {one} gaps of exactly 434 clocks")
P
