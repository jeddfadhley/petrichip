"""Caliper (24-bit Chinese scale) transmitter on PetriChip.

The host only passes the message's fields, one byte each:
  D0 <- counts & 0xFF, D1 <- counts >> 8, D2 <- negative, D3 <- inch.
The net builds the 24-bit word, the bit clock and the packet spacing.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
POLL = 2000          # clocks between free status reads while waiting


async def _tx_empty_all(bench):
    for ch in range(4):
        if not await bench.tx_empty(ch):
            return False
    return True


async def setup(bench):
    # CLK idles low: the default reset level of pins 8-14 is right.
    with open(os.path.join(HERE, "caliper.pn")) as f:
        await bench.load(f.read())


async def send(bench, msg):
    # Wait until the previous message has been taken by the net (reads are free).
    while not await _tx_empty_all(bench):
        await bench.run(POLL)
    counts = int(msg["counts"])
    await bench.push(0, counts & 0xFF)
    await bench.push(1, counts >> 8 & 0xFF)
    await bench.push(2, int(msg["negative"]) & 1)
    await bench.push(3, int(msg["inch"]) & 1)       # last: it starts the packet


async def finish(bench):
    # Return once the last packet and its idle gap are over (net back in IDLE).
    rm = bench.rm
    while True:
        if await _tx_empty_all(bench) and (await bench.read(rm["MARK"])) & 1:
            return
        await bench.run(POLL)
