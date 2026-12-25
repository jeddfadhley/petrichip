import sys
sys.argv = ["x", "none"]
import lib
import replay as R
proto = "mdio"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
s = lib.expand(lib.load_runs(lib.trace_path(proto)))
chip, ok = R.chip_drive(s, H.PhyBus())
rises = [i for i in range(1, len(s)) if (s[i] >> 8) & 1 and not (s[i - 1] >> 8) & 1]
k = next(i for i, m in enumerate(msgs) if m["op"] == "write")
j = 64 * k + 34                      # first OP bit of that frame
c2 = list(chip)
for t in range(rises[j] - 9, rises[j] + 11):
    c2[t] = 1
t2 = R.replay(s, c2, H.PhyBus())
b = [t2[i] & 1 for i in rises[64 * k + 32:64 * k + 36]]
print(f"write frame #{k} {msgs[k]}: ST+OP bits now {b} (was 0,1,0,1); wire differs from the recording on {sum(1 for a, c in zip(s, t2) if a != c)} clocks")
R.show(H, t2, msgs, "replay, chip sends OP = 11 in a write frame")
