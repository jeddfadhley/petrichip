"""TLC5620 controller hand-in: the host only queues the message fields;
the net (tlc5620.pn) makes every CLK/DATA/LOAD edge."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH_DAC, CH_RNG, CH_VAL = 0, 1, 2


async def setup(bench):
    # Pins start low after reset; load() then sets CLK low, DATA low,
    # LOAD high, LDAC low (from the net's pin lines) and starts the net.
    await bench.load(open(os.path.join(HERE, "tlc5620.pn")).read())


async def send(bench, msg):
    # 3 host words: the three fields as given, one byte each, value last.
    # bench.send waits with free STATUS reads while a TX FIFO is full.
    await bench.send(CH_DAC, [int(msg["dac"]) & 0xFF])
    await bench.send(CH_RNG, [int(msg["rng"]) & 0xFF])
    await bench.send(CH_VAL, [int(msg["value"]) & 0xFF])


async def finish(bench):
    # No writes: wait (free reads) until the TX FIFOs are empty and the net
    # is back in IDLE (place 0) with LOAD high.
    rm = bench.rm
    while True:
        empty = True
        for c in (CH_DAC, CH_RNG, CH_VAL):
            if not (await bench.read(rm["CHAN"] + 2 * c)) & 0x100:
                empty = False
        mark = await bench.read(rm["MARK"])
        if empty and mark == 1:
            return
        await bench.run(50)
