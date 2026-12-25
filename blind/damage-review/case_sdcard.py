import lib, difflib
proto = "sdcard_sd"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
runs = lib.load_runs(lib.trace_path(proto)); s = lib.expand(runs)
bits = sorted(H.CHANNELS.values())
print("edges per wire:", {lib.name(b): len(lib.edges_of(runs, b)) for b in bits})
fl = {n: (w, d) for n, w, d in lib.controls.faults(s, bits)}
what, d = fl["shift"]
print("#####", what)
ch = [i for i, (a, b) in enumerate(zip(s, d)) if a != b]
lo, hi = ch[0], ch[-1]
print(f"  changed clocks {lo}..{hi} ({len(ch)}); CMD there: clean {sorted({s[i] & 1 for i in ch})} damaged {sorted({d[i] & 1 for i in ch})}")
lib.show_edges(s, [0, 8], lo - 400, hi + 400, "clean (CMD=uio0, CLK=uo0)")
lib.show_edges(d, [0], lo - 400, hi + 400, "damaged CMD")
E = [i for i in range(1, len(s)) if (s[i] >> 8) & 1 and not (s[i - 1] >> 8) & 1]
bc = [s[i] & 1 for i in E]; bd = [d[i] & 1 for i in E]
diff = [k for k, (a, b) in enumerate(zip(bc, bd)) if a != b]
print("  rising CLK edges:", len(E), "; CMD sampled at rising CLK differs at edge indices:", diff, [E[k] for k in diff])
# walk the tokens as limits() does
pos, toks = 0, []
card = H.Card()
for k, m in enumerate(msgs):
    st = next(j for j in range(pos, len(E)) if bc[j] == 0)
    toks.append(("cmd", k, m, st, st + 47))
    end = st + 47
    L = H.RESP_LEN.get(m["cmd"], 0)
    if L:
        rr = next(j for j in range(end + 1, len(E)) if bc[j] == 0)
        toks.append(("resp", k, m, rr, rr + L - 1))
        end = rr + L - 1
    pos = end + 1
for kind, k, m, a, b in toks:
    for x in diff:
        if a <= x <= b:
            nb = x - a
            print(f"  differing edge {x} (clock {E[x]}) lies in the {kind} of message #{k} {m}: bit {nb} of {b - a + 1} counted from the start bit (bit position [{b - a - nb}] in the spec's numbering); clean {bc[x]} damaged {bd[x]}")
            tb_c = bc[a:b + 1]; tb_d = bd[a:b + 1]
            print("    clean  :", "".join(map(str, tb_c)))
            print("    damaged:", "".join(map(str, tb_d)))
            if kind == "cmd":
                print("    clean token == spec token(cmd,arg):", tb_c == H.token(m["cmd"], m["arg"]), "; damaged == spec:", tb_d == H.token(m["cmd"], m["arg"]))
                print("    damaged: crc7 over first 40 bits = %02x, crc field = %02x" % (H.crc7(tb_d[:40]), H._int(tb_d[40:47])))
            else:
                if b - a + 1 == 48:
                    print("    48-bit response: clean crc ok:", H.crc7(tb_c[:40]) == H._int(tb_c[40:47]), "; damaged crc7 over first 40 = %02x, field = %02x" % (H.crc7(tb_d[:40]), H._int(tb_d[40:47])))
                else:
                    # R2: 136 bits: 0,0,111111, 120 bits CID/CSD, crc7, 1 ; internal crc over the 120 register bits
                    print("    136-bit response (R2): clean internal CRC7 ok:", H.crc7(tb_c[8:128]) == H._int(tb_c[128:135]), "; damaged internal CRC7 over bits 8..127 = %02x, field = %02x" % (H.crc7(tb_d[8:128]), H._int(tb_d[128:135])))
                    reg = H.CSD if m["cmd"] == 9 else H.CID
                    print("    clean bits 8..135 == the card model's register:", tb_c[8:135] == reg[:127], "; damaged ==:", tb_d[8:135] == reg[:127])
resc, resd = lib.decode(H, s), lib.decode(H, d)
A = lambda res: [(ss, es, dd[0], dd[1][0]) for ss, es, _, k, dd in res if k == "ann"]
ac, ad = A(resc), A(resd)
print("  decoder annotations: clean", len(ac), "damaged", len(ad), "; identical:", ac == ad)
sc = [f"{x}" for x in ac]; sd = [f"{x}" for x in ad]
for ln in difflib.unified_diff(sc, sd, lineterm="", n=1):
    print("     ", ln)
print("  judged texts equal:", lib.sigrok.texts(resc, H.ANNOTATION) == lib.sigrok.texts(resd, H.ANNOTATION))
print("  annotation classes the decoder has:", sorted({x[2] for x in ac}))
print("  limits clean:", H.limits(s, msgs), "damaged:", H.limits(d, msgs))
per = sorted({b - a for a, b in zip(E, E[1:])})
print("  CLK rising-to-rising spacings:", per[:8], "...", per[-3:], "min", min(per))
