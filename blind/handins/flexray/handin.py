"""FlexRay on PetriChip (feat-safe): claimed grade "does not fit".

setup() starts the pins high, loads the FlexRay coder net (flexray_coder.pn)
and leaves TxD (pin 8) at its idle HIGH level. send() writes nothing to the
chip. A frame cannot be sent within the rules (see NOTES.md):
  - the chip cannot compute the header CRC or the frame CRC (manual 13: no
    arithmetic, no checksums), and the host may not;
  - even with host CRCs, a frame needs len(data)+8 host words against a
    limit of len(data)+7;
  - the SPI host delivers one byte every ~128-204 clocks, the wire takes one
    every 50 clocks, and the FIFOs hold 4 bytes each: even an empty frame
    (8 bytes) underruns.
Sending a frame that breaks off, or has wrong CRCs, would put a waveform that
does not follow the protocol on the wire, so the line stays idle instead.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


async def setup(bench):
    await bench.reset(start_high=True)
    await bench.load(open(os.path.join(HERE, "flexray_coder.pn")).read())


async def send(bench, msg):
    return None


async def finish(bench):
    return None
