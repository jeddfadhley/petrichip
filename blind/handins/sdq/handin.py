"""SDQ host transmitter on PetriChip (feat-safe). See NOTES.md.

Per message the host writes: the byte count into counter 0's reload register
(1 word), one trigger byte into channel 1's TX FIFO (1 word), then the message
bytes into channel 0's TX FIFO (1 word each): len + 2 words, limit len + 4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DAT, TRG = 0, 1          # channels
NB = 0                   # counter holding the byte count of a message
IDLE = 1 << 0            # place IDLE is place index 0


async def setup(bench):
    with open(os.path.join(HERE, "sdq.pn")) as f:
        await bench.load(f.read())


async def _trigger_free(bench):
    # The previous message's trigger byte has been taken (by the row that also
    # reloads the byte counter), so the reload register may be overwritten.
    while not await bench.tx_empty(TRG):
        pass


async def send(bench, msg):
    await _trigger_free(bench)
    await bench.write(bench.rm["COUNTER"] + NB, len(msg))   # byte count
    await bench.push(TRG, 0)                                # start: Break
    await bench.send(DAT, list(msg))                        # the bytes


async def finish(bench):
    await _trigger_free(bench)
    while True:
        dat_empty = await bench.tx_empty(DAT)
        mark = await bench.read(bench.rm["MARK"])
        if dat_empty and mark & IDLE and await bench.tx_empty(TRG):
            return
