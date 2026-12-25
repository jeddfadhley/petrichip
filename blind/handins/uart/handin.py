"""UART 8N1 transmitter hand-in for PetriChip (feat-safe).

The net (uart_tx.pn) makes every bit and its timing. The host only pushes
the message's bytes, one host word each, into channel 0's TX FIFO, waiting
(with free STATUS reads) while the 4-byte FIFO is full.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = 0x02        # bit 12: channel 0 TX FIFO full
MARK = 0x03          # places 0-15
D0_CFG = 0x14        # bit 8: TX FIFO empty
TX_FULL0 = 1 << 12
_idle_mask = 1


async def setup(bench):
    global _idle_mask
    await bench.reset(start_high=True)      # TX idles at mark from clock 0
    with open(os.path.join(HERE, "uart_tx.pn")) as f:
        a = await bench.load(f.read())
    _idle_mask = 1 << a.symbols["places"].index("uart_tx.IDLE")


async def send(bench, msg):
    for byte in msg:
        while (await bench.read(STATUS)) & TX_FULL0:
            pass
        await bench.push(0, byte & 0xFF)     # one host word per byte


async def finish(bench):
    # Reads only: wait until no byte is waiting and the net is back in IDLE,
    # so the last stop element is complete.
    while True:
        cfg = await bench.read(D0_CFG)
        mark = await bench.read(MARK)
        if cfg & 0x100 and mark & _idle_mask:
            cfg2 = await bench.read(D0_CFG)
            if cfg2 & 0x100:
                return
