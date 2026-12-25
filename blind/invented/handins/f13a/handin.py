"""f13a QUINTRUN: claimed grade "does not fit" (see NOTES.md).

The net only drives LINE (pin 0) at its idle level, high. No frame is sent,
so send() writes nothing to the chip.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


async def setup(bench):
    with open(os.path.join(HERE, "idle.pn")) as f:
        await bench.load(f.read())
    await bench.run(10)


async def send(bench, msg):
    # Does not fit: the net cannot produce the base-5 block code (NOTES.md).
    return


async def finish(bench):
    return
