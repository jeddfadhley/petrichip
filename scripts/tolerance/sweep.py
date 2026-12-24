"""Run the tolerance sweeps: python3 scripts/tolerance/sweep.py [name ...]

Writes evidence/tolerance/results.csv, one line per point:
sweep, value, messages, errors, seconds. With no name, every sweep runs.
Each point has its own seed, made from the sweep's name and the value.
"""
import csv
import os
import random
import sys
import time

from sim import Gpib, I2c, Modbus, Noise, Referee, ROOT, Spi, Uart

OUT = os.path.join(ROOT, "evidence", "tolerance", "results.csv")
TO1 = dict(net="i2c_timeout", chan=1)
SLOW_I2C = [5, 15, 50, 100, 249, 250, 500]
GL_I2C = [1, 3, 25, 125, 200, 248, 249, 250, 251, 260, 300, 400]
ACK = [20, 172, 250, 400, 498, 499, 500, 501, 520]


def noise(kind):
    return lambda v: dict(kind=kind, size=v)


def err(v):
    return dict(err=v / 100)


# name: (what makes the bench from the value, what the message gets, values, messages)
SWEEPS = {
    # value in percent; one message is 8 bytes back to back
    "uart_rx clock b2b": (lambda v: Uart(8), err, [
        -6, -5.5, -5.2, -5.05, -5, -4.95, -4.9, -4.5, -4, -3, -2.5, -1, 0,
        1, 2.3, 3, 4, 5, 5.5, 5.55, 5.6, 5.65, 6], 500),
    "uart_rx clock idle": (lambda v: Uart(8, 1), err, [
        -6, -5.6, -5.55, -5.5, -5.45, -5, 0, 5.5, 5.55, 5.6, 6], 500),
    "uart_rx jitter": (lambda v: Uart(8), noise("jitter"), [
        10, 50, 80, 100, 105, 106, 107, 108, 109, 110, 115, 130], 500),
    "uart_rx glitch": (lambda v: Uart(1), noise("glitch"), [1, 2, 4, 10, 27, 54, 109, 217, 434], 4000),
    "uart_rx slow edge": (lambda v: Uart(8), noise("slow"), [
        2, 13, 50, 100, 150, 200, 213, 214, 215, 216, 217, 218, 230], 100),
    # one message is two frames of 2-4 bytes
    "modbus_rx clock": (lambda v: Modbus(), err, [
        -6, -5.6, -5.55, -5.5, -5.45, -5, -2, 0, 2, 5, 5.5, 5.55, 5.6, 5.65, 6], 500),
    "modbus_rx 3.5 char silence": (lambda v: Modbus(3.5), err, [
        -2, -1, -0.1, -0.01, 0, 0.005, 0.01, 0.015, 0.02, 0.1, 1, 2], 300),
    "modbus_rx silence chars": (lambda v: Modbus(v), noise("none"), [1.5, 2.5, 3, 3.4, 3.49, 3.5, 3.51, 3.6, 4], 300),
    "modbus_rx 1750 us silence, GAP 87500": (lambda v: Modbus(quiet=v, GAP=87500), noise("none"), [
        87498, 87500, 87501, 87502, 87503, 87600], 100),
    "modbus_rx pause in frame": (lambda v: Modbus(pause=v), noise("none"), [
        7161, 16700, 16707, 16708, 16709, 16710, 16711, 16712, 20000, 37500], 300),
    "modbus_rx pause in frame, GAP 87500": (lambda v: Modbus(pause=v, quiet=100000, GAP=87500),
                                          noise("none"), [16712, 37500], 300),
    "modbus_rx jitter": (lambda v: Modbus(), noise("jitter"), [50, 100, 107, 108, 109, 110, 130], 500),
    "modbus_rx glitch": (lambda v: Modbus(), noise("glitch"), [1, 10, 54, 109, 217, 434], 2000),
    "modbus_rx slow edge": (lambda v: Modbus(), noise("slow"), [13, 130, 200, 214, 215, 216, 217, 218, 230], 100),
    # half period in clocks; one message is a transfer of 1-4 bytes
    "spi_dev half period": (lambda v: Spi(v), noise("none"), [
        2, 2.5, 2.75, 3, 3.25, 4, 4.5, 4.75, 5, 5.25, 6, 8, 50, 5000], 1000),
    "spi_dev jitter": (lambda v: Spi(8), noise("jitter"), [0.5, 1, 1.25, 1.5, 1.75, 2, 2.5, 3], 1000),
    "spi_dev MOSI skew": (lambda v: Spi(8, late=v), noise("none"), [
        -8, -7.5, -7.25, -7, -6.75, -4, 0, 4, 7.75, 8, 8.25, 8.5], 1000),
    "spi_dev glitch": (lambda v: Spi(8), noise("glitch"), [1, 2, 3, 4, 8], 1000),
    "spi_dev slow edge": (lambda v: Spi(8), noise("slow"), [0.5, 1, 1.25, 1.5, 2, 3], 1000),
    # one message is one transaction of 2-4 bytes, a quarter of them NACKed
    "i2c_ctrl stretch": (lambda v: I2c(hold=v), noise("none"), [0, 100, 600, 50000, 1250000, 5000000], 300),
    "i2c_ctrl ACK delay": (lambda v: I2c(ack=v, hold=0), noise("none"), ACK, 500),
    "i2c_ctrl ACK after SCL release": (lambda v: I2c(ack_after=v), noise("none"), [
        -100, -13, 0, 1, 100, 248, 249, 250, 251, 270], 500),
    "i2c_ctrl glitch": (lambda v: I2c(), noise("glitch"), GL_I2C, 1000),
    "i2c_ctrl slow edge": (lambda v: I2c(), noise("slow"), SLOW_I2C, 100),
    "i2c_timeout stretch past release": (lambda v: I2c(past=v, p=0.1, **TO1), noise("none"), [
        1000, 49900, 49996, 49997, 49998, 49999, 60000, 1250000], 200),
    "i2c_timeout ACK delay": (lambda v: I2c(ack=v, hold=0, **TO1), noise("none"), ACK, 500),
    "i2c_timeout ACK after SCL release": (lambda v: I2c(ack_after=v, **TO1), noise("none"), [
        0, 248, 249, 250, 251], 500),
    "i2c_timeout glitch": (lambda v: I2c(**TO1), noise("glitch"), GL_I2C, 1000),
    "i2c_timeout slow edge": (lambda v: I2c(**TO1), noise("slow"), SLOW_I2C, 100),
    # one message is a transfer of 1-2 segments; every fourth has a wrong NACK
    "i2c_referee quarter period": (lambda v: Referee(v), noise("none"), [
        0.5, 0.75, 0.9, 0.95, 1, 1.05, 1.5, 3, 12.5, 31.25, 125, 400, 499, 499.5, 500, 500.5, 550], 1000),
    "i2c_referee jitter": (lambda v: Referee(), noise("jitter"), [2, 8, 15, 16, 16.25, 16.5, 17, 20], 1000),
    "i2c_referee SDA skew": (lambda v: Referee(late=v), noise("none"), [
        -35, -33, -32.75, -32.5, -32, 0, 32, 32.5, 32.75, 33, 35], 1000),
    "i2c_referee glitch": (lambda v: Referee(), noise("glitch"), [1, 2, 3, 5, 10, 30], 1000),
    "i2c_referee slow edge": (lambda v: Referee(), noise("slow"), [0.5, 1, 1.25, 1.5, 2, 3, 15], 1000),
    # one message is 40 bytes to three listeners
    "gpib_talker listener step": (lambda v: Gpib(((0, v), (v, v), (0, 0))), noise("none"), [
        0, 1, 2, 10, 100, 10000, 1000000], 50),
    "gpib_talker NDAC lag": (lambda v: Gpib(lag={10: v}), noise("none"), [1, 10, 100, 1000, 10000], 50),
    "gpib_talker NRFD lag": (lambda v: Gpib(lag={9: v}), noise("none"), [
        1, 10, 50, 80, 90, 92, 94, 95, 96, 97, 98, 99, 100, 105, 110, 120, 150, 200, 400], 1000),
    "gpib_talker glitch": (lambda v: Gpib(), noise("glitch"), [1, 2, 4, 7, 8, 9, 20, 100], 500),
    "gpib_talker slow edge": (lambda v: Gpib(Gpib.QUICK), noise("slow"), [
        1, 5, 13, 14, 15, 20, 30, 40, 50, 100, 200], 300),
}


def run(name, v, count, stop=False, make=None, seed=0):
    """(messages, errors, bench) of one point; `stop` ends at the first error."""
    build, args, _, _ = SWEEPS[name]
    a = args(v)
    net = build(v)
    nz = Noise(a.get("kind", "none"), a.get("size", 0), random.Random(f"{name}/{v}/{seed}"))
    bad = 0
    for k in range(count):
        if not net.message(nz, a.get("err", 0.0)):
            bad += 1
            if stop:
                return k + 1, bad, net
            (net.fresh if isinstance(net, Spi) else net.b.fresh)()
    return count, bad, net


def main():
    names = sys.argv[1:] or list(SWEEPS)
    old = []
    if os.path.exists(OUT):
        with open(OUT) as f:
            old = [r for r in csv.reader(f)][1:]
    old = [r for r in old if r[0] not in names]
    for name in names:
        for v in SWEEPS[name][2]:
            t = time.time()
            n, bad, net = run(name, v, SWEEPS[name][3])
            extra = ""
            if isinstance(net, Spi):
                extra = f"rx_wrong={net.rx_only}"
            if isinstance(net, I2c):
                extra = " ".join(f"{k}={x}" for k, x in sorted(net.times.items()))
            if isinstance(net, Gpib):
                extra = f"T1={net.t1}"
            old.append([name, v, n, bad, extra])
            print(f"{name:40} {v:>9} {bad:5}/{n}  {extra}  ({time.time() - t:.0f} s)", flush=True)
            with open(OUT, "w", newline="") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(["sweep", "value", "messages", "errors", "note"])
                w.writerows(old)


if __name__ == "__main__":
    main()
