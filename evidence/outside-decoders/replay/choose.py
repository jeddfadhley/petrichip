# SPDX-License-Identifier: Apache-2.0
"""Pick the recordings by rule, from sigrok's own test list, before any run.

    python3 choose.py testconf.txt inventory.tsv > chosen.tsv

The rule (also in notes/OUTSIDE-DECODERS.md):
1. Take every recording that the sigrok project's own decoder tests (sigrok-test)
   give to its uart, spi, i2c or modbus decoder, alone or under another decoder,
   with the pins, rate and polarity written there. Nothing is added or removed by hand.
2. Leave one out only for a limit of the net known from its documentation, or because
   the recording has no time base. The limit is written beside it.
     uart_rx     10-bit characters (8N1, 7E1, 7O1), 763 baud or faster at 50 MHz
     modbus_rx   no parity bit; at 9600 baud the net's gap does not fit at 50 MHz,
                 so these run with a 25 MHz chip clock, a clock the board can set
     spi_dev     mode 0, 8-bit words, MSB first, a chip select that is active low
     i2c_referee none
3. Each UART line and each SPI data line is its own case.
4. Each recording is used from 1 ms before the first change on the chosen lines, for at
   most CAP seconds, the same for all. (Nets run at 50 million clocks a second.)
5. `made_by`: "software" where the recording's path says it was generated, else "device".
"""
import re
import sys

CAP = 0.5


def tests(path):
    cur = None
    for line in open(path):
        w = line.split()
        if line.startswith("=== "):
            where = w[1].split("/")[2]
        elif w[:1] == ["test"]:
            cur = {"name": where + "/" + w[1], "pds": []}
        elif w[:1] == ["protocol-decoder"]:
            pd, k = {"id": w[1], "ch": {}, "opt": {}}, 2
            while k + 1 < len(w):
                a, b = w[k + 1].split("=", 1) if "=" in w[k + 1] else (w[k + 1], "")
                {"channel": pd["ch"], "option": pd["opt"], "initial_pin": {}}[w[k]][a] = b
                k += 2
            cur["pds"].append(pd)
        elif w[:1] == ["input"]:
            yield cur, w[1]


def main():
    inv = {}
    for line in open(sys.argv[2]):
        f = line.rstrip("\n").split("\t")
        inv[f[0]] = f
    cases = {}
    for t, src in tests(sys.argv[1]):
        ids = [p["id"] for p in t["pds"]]
        for p in t["pds"]:
            o, c = p["opt"], p["ch"]
            info = inv.get(src)
            rate = int(info[1]) if info and info[1].isdigit() else 0
            secs = float(info[3]) if rate else 0.0
            why, out = "", []
            if p["id"] == "uart":
                baud = int(o.get("baudrate", 115200))
                bits = int(o.get("data_bits", 8)) + (o.get("parity", "none") != "none")
                for line in ("rx", "tx"):
                    if line not in c:
                        continue
                    inv_ = int(o.get("invert_" + line, "no") == "yes")
                    s = f"baud={baud} invert={inv_}"
                    msb = o.get("bit_order", "lsb-first") != "lsb-first"
                    w = "" if bits == 8 and not msb else f"{bits + 2}-bit characters" + " msb-first" * msb
                    if not w and baud < 763:
                        w = "bit too long for one row"
                    out.append(("uart_rx", f"data={c[line]}", s, w))
                    if "modbus" in ids:
                        clk = 50 if 40 * 50e6 / baud / 2 <= 65536 else 25
                        w = "parity bit" if o.get("parity", "none") != "none" else ""
                        out.append(("modbus_rx", f"data={c[line]}", s + f" clock={clk}", w))
            elif p["id"] == "spi":
                w = []
                if int(o.get("cpol", 0)) or int(o.get("cpha", 0)):
                    w.append(f"mode {2 * int(o.get('cpol', 0)) + int(o.get('cpha', 0))}")
                if o.get("wordsize", "8") != "8":
                    w.append(o["wordsize"] + "-bit words")
                if o.get("bitorder", "msb-first") != "msb-first":
                    w.append("lsb first")
                if "cs" not in c:
                    w.append("no chip select")
                if o.get("cs_polarity", "active-low") != "active-low":
                    w.append("chip select active high")
                for line in ("mosi", "miso"):
                    if line in c:
                        out.append(("spi_dev", f"clk={c['clk']} data={c[line]} cs={c.get('cs', '-')}", "", ", ".join(w)))
            elif p["id"] == "i2c":
                out.append(("i2c_referee", f"scl={c['scl']} sda={c['sda']}", "", ""))
            for net, pins, s, w in out:
                if rate < 1000:
                    w = f"no usable time base (says {rate} Hz)" if info else "not in this revision"
                cases.setdefault((net, src, pins, s), (rate, secs, w, t["name"]))
    print("case", "net", "recording", "pins", "settings", "samplerate", "seconds", "made_by", "left_out", "sigrok_test", sep="\t")
    n = 0
    for (net, src, pins, s), (rate, secs, w, name) in sorted(cases.items()):
        n += 1
        print(f"r{n:03}", net, src, pins, s or "-", rate, f"{secs:.4f}", "software" if re.search("generated|simulated|nrf24l01-test|spi-count|uart_count", src) else "device", w or "-", name, sep="\t")


main()
