"""pncheck on .pn text through lane A's assembler (netfmt.md section 2)."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

pytest.importorskip("petri.asm")
from petri.pncheck import check_text  # noqa: E402

SENDER = """
net {n}
place IDLE* DATA STOP
counter c reload 8
{busfree_in_decl}
IDLE {bf_in}-> DATA  do load {ch}, TX low, reload c
DATA -> DATA  when c != 0 after B-1 do TX data {ch}, shift {ch}, dec c
DATA -> STOP  when c == 0 after B-1 do TX high
STOP -> IDLE {bf_out} after B-1
"""


def two_senders(bus_free):
    head = "const B = 434\npin TX = 0 high\nchan D0 = 0\nchan D1 = 1\n"
    if bus_free:
        head += "place BUS_FREE*\n"
    def one(n, ch):
        return SENDER.format(n=n, ch=ch, busfree_in_decl="",
                             bf_in="BUS_FREE " if bus_free else "",
                             bf_out="BUS_FREE" if bus_free else "")
    # global BUS_FREE: reference it from inside the nets via the global name
    tail = "net\nmutex {A.DATA A.STOP} {B.DATA B.STOP}\n"
    return head + one("A", "D0") + one("B", "D1") + tail


def test_text_two_senders_pass():
    rep = check_text(two_senders(True))
    assert rep.ok, rep.text()
    assert rep.verdict("mutex") == "PASS"


def test_text_two_senders_without_bus_free_fail():
    rep = check_text(two_senders(False))
    assert rep.verdict("mutex") == "FAIL", rep.text()
    assert rep.verdict("pin-driver") == "FAIL"
    mx = next(r for r in rep.results if r.prop.startswith("mutex"))
    assert len(mx.firing_sequence) == 1 and len(mx.firing_sequence[0]) == 2
