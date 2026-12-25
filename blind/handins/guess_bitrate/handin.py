"""MIDI-rate UART (31250 baud, 8N1) transmitter on PetriChip, uio[0].

The net (midi_tx.pn) makes every bit; the host only pushes the message's
raw bytes into channel 0's TX FIFO, one host word per byte.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CH = 0
_state = {}


async def setup(bench):
    with open(os.path.join(HERE, "midi_tx.pn")) as f:
        text = f.read()
    a = await bench.load(text)                 # assemble, load, RUN
    _state["idle"] = 1 << a.symbols["places"].index("midi_tx.IDLE")


async def send(bench, msg):
    # One host word per byte. STATUS reads (free) wait while the FIFO is full.
    await bench.send(CH, [int(b) & 0xFF for b in msg])


async def finish(bench):
    # Reads only: wait until the FIFO is empty and the net is back in IDLE,
    # which happens one clock before the last stop bit has lasted 1600 clocks.
    mark = bench.rm["MARK"]
    while True:
        if await bench.tx_empty(CH):
            if (await bench.read(mark)) & _state["idle"]:
                break
        await bench.run(400)
    await bench.run(1600)                      # margin past the stop bit
