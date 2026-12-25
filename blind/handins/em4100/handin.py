"""EM4100 tag on PetriChip: the host only passes the message's five bytes.

setup():  load em4100.pn (pin 8 goes high at the end of the load) and run.
send():   push customer, id[31:24], id[23:16], id[15:8], id[7:0] into D0
          (5 host words; waits, with free STATUS reads, while D0 is full).
finish(): write counter e's reload register = 1 (1 host word: "no more
          messages"), then wait, with free reads, until the net is in DONE
          and the line is low.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
END_COUNTER = 2          # counter e in em4100.pn
_done = {}


async def setup(bench):
    with open(os.path.join(HERE, "em4100.pn")) as f:
        a = await bench.load(f.read())
    _done["bit"] = a.symbols["places"].index("DONE")


async def send(bench, msg):
    c = int(msg["customer"]) & 0xFF
    d = int(msg["id"]) & 0xFFFFFFFF
    await bench.send(0, [c, d >> 24 & 0xFF, d >> 16 & 0xFF, d >> 8 & 0xFF, d & 0xFF])


async def finish(bench):
    await bench.write(bench.rm["COUNTER"] + END_COUNTER, 1)
    k = _done["bit"]
    mark = bench.rm["MARK"] + k // 16
    while True:
        done = (await bench.read(mark)) >> (k % 16) & 1
        low = not (await bench.read(bench.rm["PIN_OUT"])) >> 8 & 1
        if done and low:
            return
        await bench.run(2000)
