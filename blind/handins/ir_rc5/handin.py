"""RC-5 transmitter hand-in. The net (ir_rc5.pn) makes every bit and its timing;
the host only pushes the message's three fields, one raw byte each:
toggle -> channel 0, address -> channel 1, command -> channel 2 (3 host words)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "ir_rc5.pn")
CT, CA, CC = 0, 1, 2
_asm = None


def _marked(bench_mark, name):
    return bool(bench_mark >> _asm.symbols["places"].index(name) & 1)


async def _tx_empty(bench, ch):
    return bool(await bench.read(bench.rm["CHAN"] + 2 * ch) & 0x100)


async def setup(bench):
    global _asm
    await bench.reset(start_high=True)          # pin 8 idles high from clock 0
    with open(NET) as f:
        _asm = await bench.load(f.read())


async def send(bench, msg):
    # Wait until the previous message's bytes have been taken by the net, so
    # each FIFO holds at most one message (reads are free).
    while not (await _tx_empty(bench, CC)):
        await bench.run(20000)
    await bench.push(CT, int(msg["toggle"]) & 1)
    await bench.push(CA, int(msg["address"]) & 0x1F)
    await bench.push(CC, int(msg["command"]) & 0x7F)


async def _mark(bench):
    lo = await bench.read(bench.rm["MARK"])
    hi = await bench.read(bench.rm["MARK"] + 1)
    return lo | hi << 16


async def finish(bench):
    # The last message's bytes are all loaded once CC is empty; then the frame
    # is over when the net is back in GAP (or IDLE).
    while not (await _tx_empty(bench, CC)):
        await bench.run(2000)
    while True:
        mk = await _mark(bench)
        if _marked(mk, "GAP") or _marked(mk, "IDLE") or _marked(mk, "END"):
            return
        await bench.run(2000)
