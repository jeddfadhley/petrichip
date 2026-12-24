"""Job 4: two senders on one wire. nets/demos/fair_senders.pn against two state
machines that hand a token to each other with IRQ flags."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "..", "sw", "tests"), os.path.join(HERE, "..", "..", "sw")]
from explore import search  # noqa: E402
from petri.config import PRESETS  # noqa: E402
from petri.pncheck import check_text  # noqa: E402
from pio import Pio, Sm, assemble  # noqa: E402
from test_demos_util import demo_text  # noqa: E402
from test_nets import Bench, uart_decode  # noqa: E402

M32 = 0xFFFFFFFF

SENDER = """
; Runs on machines 0 and 2. Flag `rel 0` is this machine's turn; `rel 2` is the
; other's. X is all ones, which no byte can be. 8 cycles a bit.
.wrap_target
    wait 1 irq 0 rel        ; take the turn
    pull noblock            ; a byte, or X if the queue is empty
    mov y, ~osr
    jmp !y done
frame:
    set pins, 0      [6]    ; start bit
    set y, 7
bit:
    out pins, 1      [6]
    jmp y-- bit
stop:
    set pins, 1      [2]    ; stop bit; the hand-over is the rest of it
done:
    irq set 2 rel           ; the other's turn
.wrap
"""

# What a beginner might write: one flag as a lock. WAIT 1 IRQ clears the flag,
# but two machines that wait on it in the same cycle both see it set.
BROKEN = SENDER.replace("wait 1 irq 0 rel", "wait 1 irq 0").replace("irq set 2 rel", "irq set 0")


def pair(text=SENDER, depth=4):
    prog = assemble(text)
    p = Pio([Sm(prog, n=n, out=(0, 1), set_=(0, 1), x=M32, tx_depth=depth) for n in (0, 2)], pins=1)
    p.irq[0] = 1
    return p, prog


def exhaust(text=SENDER, depth=2):
    """Every arrival timing of every byte. Returns (states, problem, longest
    wait of a byte at the head of queue 2, in cycles)."""
    p, prog = pair(text, depth)
    first, last = prog.labels["frame"], prog.labels["done"]
    p.s1 = p.s2 = 0
    m = p.blocks[0]
    worst = [0]

    def moves(p, wait):
        out = []
        for a in range(2 if len(m[0].tx) < depth else 1):
            for b in range(2 if len(m[1].tx) < depth else 1):
                def act(p, a=a, b=b):
                    m[0].tx += [0x55] * a
                    m[1].tx += [0x55] * b
                out.append((act, 0, len(m[1].tx) + b))
        return out

    def after(p, wait, had):
        wait = wait + 1 if had and len(m[1].tx) == had else 0
        worst[0] = max(worst[0], wait)
        if all(first < s.pc <= last for s in m):
            return "both machines are inside a frame", wait
        if len(p.writers[0]) > 1:
            return "both machines wrote the wire in one cycle", wait
        return None, wait

    n, msg = search(p, 0, moves, after)
    return n, msg, worst[0]


def traffic(rng, n, greedy_a):
    """Arrival times in bit times for the two queues."""
    a = [0.0] * n if greedy_a else sorted(rng.uniform(0, 14 * n) for _ in range(n))
    b = sorted(rng.uniform(0, 14 * n) for _ in range(n))
    return [[(t, rng.randrange(256)) for t in x] for x in (a, b)]


def run_pio(tr, bits):
    p, _ = pair()
    q = [list(x) for x in tr]
    head = [None, None]
    wire, worst = [], 0
    for t in range(bits * 8):
        for i, s in enumerate(p.blocks[0]):
            if q[i] and q[i][0][0] * 8 <= t and len(s.tx) < 4:
                s.tx.append(q[i].pop(0)[1])
        had = [len(s.tx) for s in p.blocks[0]]
        wire.append(p.out[0] & 1)
        p.step(0)
        for i, s in enumerate(p.blocks[0]):
            if had[i] and len(s.tx) == had[i]:
                head[i] = head[i] if head[i] is not None else t
                worst = max(worst, t + 1 - head[i])
            else:
                head[i] = None
    return [f[1] for f in uart_decode(wire, 8)], worst / 8


def run_chip(tr, bits, B=50):
    b = Bench(demo_text("fair_senders", B=B), cfg=PRESETS["feat-safe"])
    q = [list(x) for x in tr]
    head, worst = [None, None], 0
    for t in range(bits * B):
        for i in (0, 1):
            if q[i] and q[i][0][0] * B <= t and b.tx_len(i) < 4:
                b.push(i, [q[i].pop(0)[1]])
        had = [b.tx_len(0), b.tx_len(1)]
        b.clock()
        for i in (0, 1):
            if had[i] and b.tx_len(i) == had[i]:
                head[i] = head[i] if head[i] is not None else t
                worst = max(worst, t + 1 - head[i])
            else:
                head[i] = None
    assert not b.faults
    return [f[1] for f in uart_decode(b.wave(8), B)], worst / B


def is_merge(got, a, b):
    """got is an in-order merge of a and b."""
    s = {(0, 0)}
    for x in got:
        s = {(i + 1, j) for i, j in s if i < len(a) and a[i] == x} | {(i, j + 1) for i, j in s if j < len(b) and b[j] == x}
    return (len(a), len(b)) in s


if __name__ == "__main__":
    rng = random.Random(4)
    for greedy in (True, False):
        wp = wc = 0
        for _ in range(4):
            tr = traffic(rng, 20, greedy)
            a, b = [[x[1] for x in q] for q in tr]
            fp, w1 = run_pio(tr, 460)
            fc, w2 = run_chip(tr, 460)
            assert is_merge(fp, a, b) and is_merge(fc, a, b)
            wp, wc = max(wp, w1), max(wc, w2)
        print(f"greedy A={greedy}: longest wait of a head byte: PIO {wp:.2f} bits, chip {wc:.2f} bits (a frame is 10)")
    print("PIO, every arrival timing:", exhaust())
    print("PIO, one flag as a lock:", exhaust(BROKEN))
    rep = check_text(demo_text("fair_senders"), PRESETS["feat-safe"])
    print(rep.text())
    print("instructions", len(assemble(SENDER).words))
