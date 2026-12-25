"""What the hidden test's own device model would have done had the CHIP driven the
damaged bit: the recording is replayed through a fresh device model (bench rule:
wire = chip drive AND NOT the device's pull from the clock before)."""
import sys
import lib

def chip_drive(s, dev, bit=0):
    """The chip's own level on `bit` per clock (released = 1 where the device pulls), and a
    check that the device model on the recorded wires reproduces the recording."""
    m = 1 << bit
    pull, chip, ok = 0, [], True
    for t, w in enumerate(s):
        if pull & m:
            if w & m:
                ok = False          # the device pulls low but the wire is high: model mismatch
            chip.append(1)          # unknown under the pull: taken as released
        else:
            chip.append((w >> bit) & 1)
        r = dev.step(w)
        pull = r[0] if isinstance(r, tuple) else r
    return chip, ok

def replay(s, chip, dev, bit=0):
    m = 1 << bit
    out, pull, same = [], 0, {}
    for t, w in enumerate(s):
        lvl = chip[t] and not (pull & m)
        v = (w | m) if lvl else (w & ~m)
        v = same.setdefault(v, v)
        out.append(v)
        r = dev.step(v)
        pull = r[0] if isinstance(r, tuple) else r
    return out

def show(H, t, msgs, tag):
    ok, f = lib.verdict(H, t, msgs)
    bad = [(i, g, w) for i, (g, w) in enumerate(zip(f["got"], f["want"])) if g != w][:3]
    print(f"   {tag}: {'PASS' if ok else 'FAIL'}; texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; warnings {f['warnings'][:2]}; limits {f['limits'][:2]}; first differing texts {bad}")
    return ok

if sys.argv[1] == "mdio":
    proto = "mdio"
    r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
    s = lib.expand(lib.load_runs(lib.trace_path(proto)))
    chip, ok = chip_drive(s, H.PhyBus())
    base = replay(s, chip, H.PhyBus())
    print("mdio: device model consistent with the recording:", ok, "; replay of the unchanged chip drive reproduces the recording exactly:", base == s)
    show(H, base, msgs, "replay, unchanged")
    c2 = list(chip)
    for t in range(62678, 62698):
        c2[t] = 1                  # the chip holds MDIO high 20 clocks longer: second OP bit read as 1 (OP = 11)
    t2 = replay(s, c2, H.PhyBus())
    print("   clocks where the replayed wire differs from the clean recording:", sum(1 for a, b in zip(s, t2) if a != b), "first", next(i for i, (a, b) in enumerate(zip(s, t2)) if a != b), "last", max(i for i, (a, b) in enumerate(zip(s, t2)) if a != b))
    show(H, t2, msgs, "replay, chip sends OP = 11 in frame #8 (the shift as the chip's own signal)")
    # the actual hand-in: every frame bit against the sheet's frame format
    rises = [i for i in range(1, len(s)) if (s[i] >> 8) & 1 and not (s[i - 1] >> 8) & 1]
    b = [s[i] & 1 for i in rises]
    vals = H._read_values(msgs)
    okf, k = 0, 0
    for m, v in zip(msgs, vals):
        want = [1] * 32 + [0, 1] + ([0, 1] if m["op"] == "write" else [1, 0]) + [(m["phy"] >> (4 - i)) & 1 for i in range(5)] + [(m["reg"] >> (4 - i)) & 1 for i in range(5)] + [1, 0] + [(v >> (15 - i)) & 1 for i in range(16)]
        got = b[k:k + 64]
        okf += got == want
        k += 64
    print(f"   ACTUAL hand-in: {okf} of {len(msgs)} frames equal the sheet's 64 bits (32 ones, ST 01, OP 10/01, PHYAD, REGAD, TA 10 (read: released then PHY 0), DATA) at the rising MDC edges; rising MDC edges in the run: {len(rises)} = {len(msgs)} x 64: {len(rises) == 64 * len(msgs)}")

if sys.argv[1] == "sdcard_sd":
    proto = "sdcard_sd"
    r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
    s = lib.expand(lib.load_runs(lib.trace_path(proto)))
    chip, ok = chip_drive(s, H.Card())
    base = replay(s, chip, H.Card())
    print("sdcard_sd: device model consistent with the recording:", ok, "; replay of the unchanged chip drive reproduces the recording exactly:", base == s)
    show(H, base, msgs, "replay, unchanged")
    c2 = list(chip)
    for t in range(340234, 340361):
        c2[t] = 0                  # the chip holds CMD low 127 clocks longer: first CRC7 bit of message #7's token read as 0
    t2 = replay(s, c2, H.Card())
    print("   clocks where the replayed wire differs from the clean recording:", sum(1 for a, b in zip(s, t2) if a != b))
    show(H, t2, msgs, "replay, chip sends the wrong CRC7 bit in message #7 (CMD7) (the shift as the chip's own signal)")
    # the same kind of error in a command that has no response: CMD0
    E = [i for i in range(1, len(s)) if (s[i] >> 8) & 1 and not (s[i - 1] >> 8) & 1]
    bc = [s[i] & 1 for i in E]
    pos, toks = 0, []
    for k, m in enumerate(msgs):
        st = next(j for j in range(pos, len(E)) if bc[j] == 0)
        toks.append((k, m, st))
        end = st + 47
        L = H.RESP_LEN.get(m["cmd"], 0)
        if L:
            rr = next(j for j in range(end + 1, len(E)) if bc[j] == 0)
            end = rr + L - 1
        pos = end + 1
    good = sum(bc[st:st + 48] == H.token(m["cmd"], m["arg"]) for k, m, st in toks)
    print(f"   ACTUAL hand-in: {good} of {len(toks)} command tokens equal the spec token bit for bit (start, transmission, index, argument, CRC7, end) at the rising CLK edges")
    for k, m, st in toks:
        if m["cmd"] == 0:
            # flip the last CRC7 bit (token bit 46) of this CMD0: chip level for the whole CLK cycle around that rising edge
            j = st + 46
            lo, hi = E[j] - 62, E[j] + 64
            c3 = list(chip)
            newv = 1 - bc[j]
            for t in range(lo, hi):
                c3[t] = newv
            t3 = replay(s, c3, H.Card())
            E3 = [i for i in range(1, len(t3)) if (t3[i] >> 8) & 1 and not (t3[i - 1] >> 8) & 1]
            tok3 = [t3[i] & 1 for i in E3[st:st + 48]]
            print(f"   CMD0 at message #{k}: last CRC7 bit inverted at the chip (clocks {lo}..{hi - 1}); token now {''.join(map(str, tok3))}, crc7 field {H._int(tok3[40:47]):02x} vs right {H.crc7(tok3[:40]):02x}")
            show(H, t3, msgs, f"replay, wrong CRC7 on CMD0 (message #{k})")
