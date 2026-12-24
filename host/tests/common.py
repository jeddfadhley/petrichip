import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.environ.get("PETRICHIP_LIB", os.path.join(HERE, "..")), os.path.join(HERE, "..")]

from make_image import to_bytes                       # noqa: E402
from model_transport import ModelTransport, wires     # noqa: E402
from petri import asm                                 # noqa: E402
from petri.config import DEFAULT                      # noqa: E402

# Toy nets. ECHO gives back every byte of channel 0; places 20 and 5 are spare.
ECHO = """place A* B
pin LED = 8 high
pin OD = 3 z1
chan D0 = 0 in OD msb
chan D1 = 1 in LED lsb
counter n = 3 reload 77
A -> B do load D0
B -> A do push D0
"""
# Pushes channel 0's byte every 300 clocks whether or not anyone reads it.
SPAM = "place A*\nchan D0 = 0\nA -> A after 299 do push D0\n"
SINK = "place A* B\nA -> B\n"                         # uses no channel
OVERFLOW = "place A* B*\nA -> B after 9\n"
CLASH = "place A*\npin P = 9 low\nA -> - after 9 do P high, P low\n"


def image(text, cfg=DEFAULT):
    return to_bytes(asm.assemble(text, cfg))
