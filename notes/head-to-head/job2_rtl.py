"""uart_crc_frame.pn on the shipped Verilog, beside the model, on every clock.

    python3 notes/head-to-head/job2_rtl.py         needs Verilator and pytest

Uses the bench and the controls of scripts/all-nets. The host is an SPI master on the pads."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "scripts", "all-nets")]
import job2_chip as J  # noqa: E402
import nets  # noqa: E402
import run as all_nets  # noqa: E402

B = 50


def uart_crc_frame():
    frames = J.random_frames(4, 3) + [[0] * 32, [255] * 32, [0x80] + [0] * 31, [0] * 31 + [1]]
    ds, _ = J.check(J.net(B), frames, B, make=nets.PadBench)
    assert set(ds) == {10 * B}                      # back to back, with the host on SPI
    J.check(J.net(B), J.random_frames(3, 4), B, J.gaps(4, B), make=nets.PadBench)


def compare():
    """The report, and its counts (see `one` in scripts/all-nets/run.py)."""
    nets.NETS.append((uart_crc_frame, "11 frames: 8 back to back, 3 with gaps"))
    old, all_nets.source = all_nets.source, lambda name: J.net(B)
    try:
        return all_nets.one(len(nets.NETS) - 1)
    finally:
        all_nets.source = old
        nets.NETS.pop()


if __name__ == "__main__":
    text, info = compare()
    print(text)
    sys.exit(bool(info["bad"] or info["missed"]))
