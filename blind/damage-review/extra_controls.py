"""Reviewer's extra measurement (NOT part of the pre-registered controls): the same three
fault rules (controls.faults, unchanged), offered only the wires the chip itself drives."""
import lib
for proto, chip_bits, note in (("ieee488", [2, 3, 4] + list(range(5, 13)), "DAV, EOI, ATN, DIO1-8"),
                               ("parallel", list(range(9)), "D0-D7, nStrobe")):
    r = lib.result(proto); H = lib.hidden(proto); msgs = lib.msgs_of(H, r)
    s = lib.expand(lib.load_runs(lib.trace_path(proto)))
    print(f"== {proto}: faults on chip-driven wires only ({note})")
    for nm, what, d in lib.controls.faults(s, chip_bits):
        if d is None:
            print(f"   {nm}: not made  {what}")
            continue
        ok, f = lib.verdict(H, d, msgs)
        print(f"   {nm}: {'PASS' if ok else 'FAIL'}  {what} | texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; warnings {f['warnings'][:1]}; limits {f['limits'][:1]}")
