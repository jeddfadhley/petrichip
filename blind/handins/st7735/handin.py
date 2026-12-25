"""ST7735 4-line serial write on PetriChip (feat-safe).

The net (st7735.pn) does all signalling. The host only pushes the message's
bytes: the command byte into channel 0 (D0_FIFO), the parameter bytes into
channel 1 (D1_FIFO). Ordering is kept with free reads only:
  - a command is pushed only once D1's TX FIFO is empty (all parameters of
    the previous message have been taken by the net);
  - parameters are pushed only once D0's TX FIFO is empty (this command has
    been taken by the net).
Host words per message: 1 + len(data), the limit is that + 4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "st7735.pn")


async def _cfg(bench, ch):
    return await bench.read(bench.rm["CHAN"] + 2 * ch)


async def _wait_empty(bench, ch):
    while not (await _cfg(bench, ch)) & 0x100:
        pass


async def setup(bench):
    with open(NET) as f:
        await bench.load(f.read())


async def send(bench, msg):
    cmd = int(msg["cmd"]) & 0xFF
    data = [int(v) & 0xFF for v in msg.get("data", [])]
    await _wait_empty(bench, 1)
    await bench.push(0, cmd)
    if not data:
        return
    await _wait_empty(bench, 0)
    # One SPI burst on the D1_FIFO stream port: one host word per byte, one
    # word every 128 clocks. The net takes a waiting byte within 36 clocks
    # (it never stalls: no inputs), so the FIFO holds at most one byte.
    await bench.write_burst(bench.fifo(1), data)


async def finish(bench):
    await _wait_empty(bench, 0)
    await _wait_empty(bench, 1)
    # wait until the net is back to IDLE (CSX raised after the last byte)
    rm = bench.rm
    while True:
        mark = await bench.read(rm["MARK"])
        if mark & 0x1:          # IDLE is place 0
            return
