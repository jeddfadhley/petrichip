"""Reviewer's extra measurement (NOT a pre-registered control): a shift made on the same
wire (uio4) with the rule's one-wire branch, and a one-clock shift, judged by the hidden test."""
import lib
proto = "seven_segment"
r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
s = lib.expand(lib.load_runs(lib.trace_path(proto)))
for nm, what, d in lib.controls.faults(s, [4]):
    if nm != "shift":
        continue
    ok, f = lib.verdict(H, d, msgs)
    print(f"one-wire rule on uio4: {nm}: {'PASS' if ok else 'FAIL'}  {what} | texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; limits {f['limits'][:2]}")
ed = lib.edges_s(s, 4)
e, lv = ed[len(ed) // 2]
for dd in (1, 2):
    d = lib.controls.set_bit(s, e, e + dd, 4, 1 - lv)
    ok, f = lib.verdict(H, d, msgs)
    print(f"uio4 edge at clock {e} moved {dd} clock(s) later: {'PASS' if ok else 'FAIL'} | texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; limits {f['limits'][:2]}")
