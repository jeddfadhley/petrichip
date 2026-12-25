"""Decode a run_handin --trace file: frames sampled on PDI_CLK rises, plus rules 1-4."""
import sys

ch = [tuple(int(x, 16) if i else int(x) for i, x in enumerate(l.split())) for l in open(sys.argv[1])]
end = ch[-1][0] + 1
clk, dat = [], []
for (k, v), nxt in zip(ch, ch[1:] + [(end, None)]):
    for _ in range(nxt[0] - k):
        clk.append(v >> 8 & 1)
        dat.append(v & 1)
falls = [k for k in range(1, len(clk)) if clk[k - 1] and not clk[k]]
rises = [k for k in range(1, len(clk)) if not clk[k - 1] and clk[k]]
per = {b - a for L in (falls, rises) for a, b in zip(L, L[1:])}
print("periods (clocks):", sorted(per), " phases min:",
      min(b - a for a, b in zip(sorted(falls + rises), sorted(falls + rises)[1:])))
bad = [k for k in range(falls[0] + 1, len(dat)) if dat[k] != dat[k - 1] and clk[k]]
print("data changes while clk high:", bad[:5])
bits = [dat[k] for k in rises if k > falls[0]]
i, frames, lead = 0, [], None
while i < len(bits):
    if bits[i] == 0:
        if lead is None:
            lead = i
        f = bits[i:i + 12]
        v = sum(f[1 + j] << j for j in range(8))
        okp = f[9] == bin(v).count("1") % 2 and f[10:12] == [1, 1]
        frames.append((v, okp))
        i += 12
    else:
        i += 1
print("high bits before first start:", lead)
print("frames:", " ".join(f"{v:02x}" + ("" if ok else "!") for v, ok in frames))
