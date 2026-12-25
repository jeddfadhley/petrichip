"""NEC IR transmitter hand-in. The net (nec_tx.pn) makes every bit and every
time; the host only passes the message fields:
    COUNTER 5 reload <- repeats
    D0 FIFO <- address low byte, address high byte, command
    D1 FIFO <- command (the net sends it inverted)
5 host words per message (limit 8)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "nec_tx.pn")

R_COUNTER = 5      # counter r in nec_tx.pn
POLL = 20_000      # clocks between idle polls (0.4 ms)

_idle_bit = None


async def _wait_idle(bench):
    """Wait until the net is back in IDLE (last transmission's 108 ms cycle
    is over) and both TX FIFOs are empty. Reads only."""
    rm = bench.rm
    while True:
        mark = await bench.read(rm["MARK"])
        if mark & _idle_bit and await bench.tx_empty(0) and await bench.tx_empty(1):
            return
        await bench.run(POLL)


async def setup(bench):
    global _idle_bit
    await bench.reset(start_high=True)          # pin 8 high from clock 0
    a = await bench.load(open(NET).read())       # PIN_OUT: pin 8 high
    _idle_bit = 1 << a.symbols["places"].index("IDLE")
    await bench.run(600_000)                     # >= 10 ms idle before the first leader


async def send(bench, msg):
    A, C, R = int(msg["address"]), int(msg["command"]), int(msg["repeats"])
    await _wait_idle(bench)
    await bench.write(bench.rm["COUNTER"] + R_COUNTER, R)
    await bench.push(0, A & 0xFF)
    await bench.push(0, (A >> 8) & 0xFF)
    await bench.push(0, C & 0xFF)
    await bench.push(1, C & 0xFF)


async def finish(bench):
    await _wait_idle(bench)
