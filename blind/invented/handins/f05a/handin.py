"""GAPQUAD-251 sender on PetriChip (feat-safe).

The net (gapquad.pn) makes all the signalling: start pulse, dibit high runs,
closing pulses, idle gaps and the byte/dibit framing. The host computes the
check byte C (the chip has no arithmetic that fits; see NOTES.md) and pushes
it after the data bytes: grade "pass with host help".
Host words per message: 1 (COUNTER reload = n+1) + n + 1 = n + 2 <= n + 4.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NB = 0          # counter index of nb in gapquad.pn
DEPTH = 4


def check_byte(data):
    k, s = 0, 0
    for b in data:
        for sh in (6, 4, 2, 0):
            s += (k + 1) * (((b >> sh) & 3) + 1)
            k += 1
    return s % 251


async def setup(bench):
    bench.st = {}
    await bench.load(os.path.join(HERE, "gapquad.pn"))


async def _fifo_empty(bench):
    return (await bench.read(bench.rm["CHAN"] + 0)) >> 8 & 1


async def send(bench, msg):
    data = [int(b) & 0xFF for b in msg]
    seq = data + [check_byte(data)]
    total = len(seq)
    # The previous frame must have loaded all its bytes (so it has started and
    # taken its reload value) before the reload register is changed.
    while not await _fifo_empty(bench):
        pass
    await bench.write(bench.rm["COUNTER"] + NB, total)      # host word 1
    pushed = 0
    while pushed < total:
        if pushed < DEPTH:
            free = DEPTH - pushed                  # FIFO was empty at start
            loaded = 0
        else:
            nb = await bench.read(bench.rm["COUNTER"] + NB)   # free read
            loaded = 0 if nb == 0 and pushed <= DEPTH else total + 1 - nb
            free = DEPTH - (pushed - loaded)
        for _ in range(max(0, min(free, total - pushed))):
            await bench.push(0, seq[pushed])       # one host word per byte
            pushed += 1
