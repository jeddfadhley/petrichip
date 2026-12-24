"""Tests of pio.py written by a reviewer from the RP2350 datasheet, chapter 11.

Every expected value was worked out by hand from the text, not from the model.
The last group were gaps in the first version of the model; it now passes them."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pio import Pio, Sm, assemble  # noqa: E402

HOLD = "\nhold:\n    jmp hold\n"


def trace(pio, n, raw=lambda t: 0, block=0):
    """w[t] = pad levels during clock t (the output register before step t)."""
    w = []
    for t in range(n):
        w.append(pio.out[block])
        pio.step(raw(t))
    return w


# ------------------------------------------------------------ machine code

def test_published_machine_code_with_optional_side_set():
    # pico-examples uart_tx.pio.h and spi.pio.h (cpha0), blink.pio.h: LICENSE-pico-examples.txt
    uart = assemble(".side_set 1 opt\n pull side 1 [7]\n set x, 7 side 0 [7]\nb:\n out pins, 1\n jmp x-- b [6]")
    assert uart.words == [0x9FA0, 0xF727, 0x6001, 0x0642]
    spi = assemble(".side_set 1\n out pins, 1 side 0 [1]\n in pins, 1 side 1 [1]")
    assert spi.words == [0x6101, 0x5101]
    blink = assemble("pull block\nout y, 32\n.wrap_target\nmov x, y\nset pins, 1\na:\njmp x-- a\n"
                     "mov x, y\nset pins, 0\nb:\njmp x-- b\n.wrap")
    assert blink.words == [0x80A0, 0x6040, 0xA022, 0xE001, 0x0044, 0xA022, 0xE000, 0x0047]
    assert (blink.wrap_target, blink.wrap) == (2, 7)


def test_side_set_and_delay_share_five_bits():
    # 11.4.1/11.5.1: side-set takes the MSBs (the enable bit first), delay the rest.
    assert assemble(".side_set 2\nnop side 3 [7]").words == [0xBF42]
    assert assemble(".side_set 2 opt\nnop side 2 [3]\nnop [3]").words == [0xBB42, 0xA342]
    assert assemble(".side_set 5\nnop side 21").words == [0xB542]
    with pytest.raises(AssertionError):
        assemble(".side_set 2\nnop side 0 [8]")          # only 3 delay bits are left
    with pytest.raises(AssertionError):
        assemble(".side_set 2 opt\nnop [4]")              # only 2 delay bits are left
    with pytest.raises(AssertionError):
        assemble(".side_set 1\nnop")                      # without `opt` every line needs a side-set


# ------------------------------------------------------- side-set, delay, stall

def test_side_set_on_first_cycle_and_delay_after():
    p = assemble(".side_set 2\n.wrap_target\nnop side 1 [2]\nnop side 2 [4]\n.wrap")
    w = [x >> 4 & 3 for x in trace(Pio([Sm(p, side=4)]), 18)]
    #          clock 0   1-3        4-8              9-11       12-16
    assert w == [0] + [1] * 3 + [2] * 5 + [1] * 3 + [2] * 5 + [1]


def test_stall_side_set_now_delay_later_and_two_flops():
    # 11.4.1 note: "If an instruction stalls, the side-set still takes effect
    # immediately." Delay cycles start once the stall is over. 11.5.6.3: two flops.
    p = assemble(".side_set 1 opt\n wait 1 pin 0 side 1 [3]\n set pins, 1" + HOLD)
    s = Sm(p, side=1, set_=(2, 1), in_base=0)
    w = trace(Pio([s]), 24, lambda t: int(t >= 10))
    assert [x >> 1 & 1 for x in w] == [0] + [1] * 23          # side-set at clock 0, stalled or not
    # pad high in clock 10 -> seen in clock 12 -> 3 delay clocks -> SET in 16 -> pad in 17
    assert [x >> 2 & 1 for x in w] == [0] * 17 + [1] * 7


def test_input_to_output_is_two_flops_and_one_register():
    p = assemble(".wrap_target\nmov pins, pins\n.wrap")
    w = trace(Pio([Sm(p, out=(8, 1), in_base=0)]), 16, lambda t: int(t >= 10))
    assert [x >> 8 & 1 for x in w] == [0] * 13 + [1] * 3


def test_jmp_delay_always_and_decrement_always():
    # 11.4.2: delay on a JMP whether taken or not; X-- always decrements.
    p = assemble("set x, 2\nl:\njmp x-- l [1]\nset pins, 1" + HOLD)
    s = Sm(p, set_=(0, 1))
    w = trace(Pio([s]), 12)
    assert [x & 1 for x in w] == [0] * 8 + [1] * 4          # 1 + 3*2 clocks, SET in clock 7
    assert s.x == 0xFFFFFFFF


def test_wrap_costs_nothing_and_a_taken_jump_beats_it():
    # EXECCTRL.WRAP_TOP: "If the instruction is a jump, and the jump condition is true, the jump takes priority."
    p = assemble(".wrap_target\na:\nset pins, 1\nb:\nset pins, 0\njmp x-- b\n.wrap")
    w = [x & 1 for x in trace(Pio([Sm(p, set_=(0, 1), x=1)]), 9)]
    assert w == [0, 1, 0, 0, 0, 0, 1, 0, 0]


def test_out_exec_delay_ignored_executee_delay_kept():
    # 11.4.5 OUT EXEC: "Delay cycles on the initial OUT are ignored, but the executee may insert delay cycles as normal."
    p = assemble("pull\nout exec, 16 [3]\nirq set 0" + HOLD)
    s = Sm(p, set_=(0, 1))
    s.tx = [0xE201]                                        # set pins, 1 [2]
    pio = Pio([s])
    w = [x & 1 for x in trace(pio, 4)]
    assert w == [0, 0, 0, 1]                               # pull 0, out 1, executee 2
    assert pio.irq[0] == 0
    pio.step(0), pio.step(0)                               # clocks 4 (delay), 5 (irq set)
    assert pio.irq[0] == 1


def test_pull_noblock_on_empty_copies_x():
    p = assemble("set x, 21\npull noblock\nout pins, 5" + HOLD)
    w = trace(Pio([Sm(p, out=(0, 5))]), 5)
    assert w[3] == 21


# ------------------------------------------------------------------ IRQ flags

@pytest.mark.parametrize("setter", [0, 3])
@pytest.mark.parametrize("before", [0, 1])
def test_flag_set_beats_clear_in_one_cycle(setter, before):
    # 11.2.8: "When a flag is both set and cleared on the same cycle, the set takes precedence"
    a, b = assemble("irq set 5" + HOLD), assemble("irq clear 5" + HOLD)
    pio = Pio([Sm(a, n=setter), Sm(b, n=3 - setter)])
    pio.irq[0] = before << 5
    pio.step(0)
    assert pio.irq[0] == 1 << 5


def test_wait_1_irq_clears_wait_0_does_not_and_next_cycle():
    setp = assemble("irq set 3" + HOLD)
    w1 = assemble("wait 1 irq 3\nset pins, 1" + HOLD)
    pio = Pio([Sm(setp, n=0), Sm(w1, n=1, set_=(0, 1))])
    pio.step(0)
    assert pio.irq[0] == 8 and pio.blocks[0][1].stalled      # set in clock 0, not seen in clock 0
    pio.step(0)
    assert pio.irq[0] == 0 and not pio.blocks[0][1].stalled  # seen and cleared in clock 1
    pio.step(0)
    assert pio.out[0] == 1
    w0 = assemble("wait 0 irq 3\nset pins, 1" + HOLD)
    pio = Pio([Sm(w0, n=1, set_=(0, 1))])
    pio.irq[0] = 8
    for _ in range(4):
        pio.step(0)
    assert pio.irq[0] == 8 and pio.out[0] == 0              # waits for 0, leaves the flag alone
    pio.irq[0] = 0
    pio.step(0), pio.step(0)
    assert pio.irq[0] == 0 and pio.out[0] == 1


def test_irq_wait_stalls_until_cleared():
    a = assemble("irq wait 2\nset pins, 1" + HOLD)
    b = assemble("nop [4]\nirq clear 2" + HOLD)
    pio = Pio([Sm(a, n=0, set_=(0, 1)), Sm(b, n=1)])
    w = [x & 1 for x in trace(pio, 10)]
    # set in 0; cleared in 5; machine 0 sees it in 6; SET in 7; pad in 8
    assert w == [0] * 8 + [1] * 2


def test_rel_adds_machine_number_to_two_lsbs():
    # 11.4.9: "state machine 2 with a flag value of 0x11 will wait on flag 3, and 0x13 on flag 1"
    for n, idx, flag in ((2, 1, 3), (2, 3, 1), (3, 5, 4), (1, 7, 4), (0, 6, 6)):
        pio = Pio([Sm(assemble(f"irq set {idx} rel" + HOLD), n=n)])
        pio.step(0)
        assert pio.irq[0] == 1 << flag, (n, idx)


def test_prev_next_wrap_over_three_blocks():
    mk = lambda t: [Sm(assemble(t + HOLD))]  # noqa: E731
    pio = Pio([mk("irq prev set 1"), mk("irq next set 2"), mk("irq next set 7")])
    pio.step(0)
    assert pio.irq == [1 << 7, 0, 1 << 1 | 1 << 2]          # 0.prev = 2, 1.next = 2, 2.next = 0


# ------------------------------------------------------------ output priority

@pytest.mark.parametrize("hi_val", [0, 1])
def test_highest_numbered_machine_wins_a_pin(hi_val):
    lo, hi = assemble(f"set pins, {1 - hi_val}" + HOLD), assemble(f"set pins, {hi_val}" + HOLD)
    pio = Pio([Sm(hi, n=3, set_=(0, 1)), Sm(lo, n=0, set_=(0, 1))], pins=1 - hi_val)
    pio.step(0)
    assert pio.out[0] == hi_val


def test_higher_machines_set_beats_lower_machines_side_set():
    lo = assemble(".side_set 1\nnop side 1" + "\nhold:\n jmp hold side 1\n")
    hi = assemble("set pins, 0" + HOLD)
    pio = Pio([Sm(lo, n=0, side=0), Sm(hi, n=1, set_=(0, 1))], pins=0)
    pio.step(0)
    assert pio.out[0] == 0
    pio.step(0)
    assert pio.out[0] == 1                                  # nobody else writes in clock 1


def test_side_set_beats_own_set_and_level_and_direction_are_separate():
    p = assemble(".side_set 1\nset pins, 0 side 1" + "\nhold:\n jmp hold side 1\n")
    pio = Pio([Sm(p, side=0, set_=(0, 1))])
    pio.step(0)
    assert pio.out[0] == 1
    a, b = assemble("set pindirs, 1" + HOLD), assemble("set pins, 1" + HOLD)
    pio = Pio([Sm(a, n=0, set_=(0, 1)), Sm(b, n=3, set_=(0, 1))])
    pio.step(0)
    assert (pio.out[0], pio.dirs[0]) == (1, 1)


# -------------------------------------------------------------------- autopull

def bits(v, n=8):
    return [v >> i & 1 for i in range(n)]


def test_autopull_no_gap_between_words_one_stall_when_empty():
    # 11.5.4.2: refill together with the last shift; an empty OSR cannot be filled and shifted in one cycle.
    p = assemble(".wrap_target\nout pins, 1\n.wrap")
    s = Sm(p, out=(0, 1), autopull=8)
    s.tx = [0xA5, 0x3C]
    w = [x & 1 for x in trace(Pio([s]), 22)]
    assert w[:2] == [0, 0]                                  # clock 0: the stalled OUT that refills
    assert w[2:18] == bits(0xA5) + bits(0x3C)
    assert w[18:] == [0] * 4                                # queue empty: OUT stalls, pin holds the last bit


def test_autopull_refills_on_a_cycle_without_out():
    p = assemble("nop\nout pins, 1" + HOLD)
    s = Sm(p, out=(0, 1), autopull=32)
    s.tx = [1]
    w = [x & 1 for x in trace(Pio([s]), 4)]
    assert w == [0, 0, 1, 1]                                # OUT in clock 1 did not stall


def test_in_count_masks_in_and_mov():
    # SHIFTCTRL.IN_COUNT (RP2350 only)
    p = assemble("in pins, 4\npush\nmov x, pins" + HOLD)
    s = Sm(p, in_base=0, in_count=2, in_right=False)
    pio = Pio([s])
    for _ in range(4):
        pio.step(0xF)
    assert s.rx == [3] and s.x == 3


# ------------------------------------------------------------- clock divider

def test_integer_and_fractional_divider():
    p = assemble(".wrap_target\nset pins, 1\nset pins, 0\n.wrap")
    w = [x & 1 for x in trace(Pio([Sm(p, set_=(0, 1), div=2)]), 41)]
    edges = [t for t in range(1, len(w)) if w[t] != w[t - 1]]
    assert all(b - a == 2 for a, b in zip(edges, edges[1:])) and len(edges) == 20
    w = [x & 1 for x in trace(Pio([Sm(p, set_=(0, 1), div=2.5)]), 1001)]
    edges = [t for t in range(1, len(w)) if w[t] != w[t - 1]]
    gaps = {b - a for a, b in zip(edges, edges[1:])}
    assert gaps == {2, 3} and abs(len(edges) - 400) <= 1
    w = [x & 1 for x in trace(Pio([Sm(p, set_=(0, 1), div=18.75)]), 15001)]
    edges = [t for t in range(1, len(w)) if w[t] != w[t - 1]]
    assert {b - a for a, b in zip(edges[::8], edges[8::8])} == {150}     # 8 periods = 150 clocks exactly
    assert {b - a for a, b in zip(edges, edges[1:])} == {18, 19}


# --------------------------------- gaps in the first version of the model

def test_gap_pull_threshold_without_autopull():
    p = assemble("out null, 8\njmp !osre miss\nset pins, 1\nmiss:" + HOLD)
    s = Sm(p, set_=(0, 1), osr=0xFF, pull_thresh=8)       # hardware: OSR counts as empty after 8 bits
    pio = Pio([s])
    for _ in range(4):
        pio.step(0)
    assert pio.out[0] == 1


def test_gap_wait_pin_is_masked_by_in_count():
    p = assemble("wait 1 pin 3\nset pins, 1" + HOLD)
    pio = Pio([Sm(p, in_base=0, in_count=2, set_=(8, 1))])
    for _ in range(8):
        pio.step(0xF)
    assert pio.out[0] == 0                                  # hardware: pin 3 reads 0 for ever


def test_gap_status_from_fifo_level():
    p = assemble("mov x, status" + HOLD)
    s = Sm(p)                                               # reset value STATUS_SEL = TXLEVEL, N = 0
    Pio([s]).step(0)
    assert s.x == 0


def test_gap_start_address_is_the_first_instruction():
    blink = assemble("pull block\nout y, 32\n.wrap_target\nmov x, y\nset pins, 1\na:\njmp x-- a\n"
                     "mov x, y\nset pins, 0\nb:\njmp x-- b\n.wrap")
    s = Sm(blink, set_=(0, 1))
    s.tx = [3]
    pio = Pio([s])
    for _ in range(3):
        pio.step(0)
    assert s.y == 3
