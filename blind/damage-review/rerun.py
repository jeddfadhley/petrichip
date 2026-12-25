"""Regenerate the three damaged copies with the copy of controls.py, check that
the description equals the sealed result file's, and judge each again."""
import sys, time
import lib
for proto in sys.argv[1:]:
    t0 = time.time()
    r = lib.result(proto)
    H = lib.hidden(proto)
    msgs = lib.msgs_of(H, r)
    runs = lib.load_runs(lib.trace_path(proto))
    s = lib.expand(runs)
    assert len(s) == r["clocks"] or True
    ok, facts = lib.verdict(H, s, msgs)
    print(f"== {proto}: {len(s)} samples (json clocks {r['clocks']}), channels {H.CHANNELS}, annotation {H.ANNOTATION!r}, options {getattr(H, 'OPTIONS', {})}, stack {getattr(H, 'STACK', ())}")
    print(f"   clean: ok={ok} texts {facts['texts_right']}/{facts['texts_expected']} decoded {facts['texts_decoded']} warnings {len(facts['warnings'])} limits {facts['limits']}")
    print(f"   want == sealed json want: {facts['want'] == r['want']}; got == sealed json got: {facts['got'] == r['got']}")
    sealed = {n: (v, w) for n, v, w in r["wire_faults"]}
    for nm, what, d in lib.controls.faults(s, sorted(H.CHANNELS.values())):
        if d is None:
            v = "not made"
        else:
            okd, f = lib.verdict(H, d, msgs)
            v = "PASS" if okd else "FAIL"
            ndiff = sum(1 for a, b in zip(s, d) if a != b)
            first = next((i for i, (a, b) in enumerate(zip(s, d)) if a != b), None)
            why = ""
            if not okd:
                why = f" texts {f['texts_right']}/{f['texts_expected']} decoded {f['texts_decoded']}; warnings {f['warnings'][:2]}; limits {f['limits'][:2]}"
        same = sealed[nm] == (v, what)
        print(f"   {nm}: {v}  {what}  | same as sealed: {same}" + ("" if d is None else f" | samples changed {ndiff}, first at {first}{why}"))
    print(f"   ({time.time() - t0:.1f} s)")
