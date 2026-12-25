"""The two judges, for the invented protocols: blind/judge/judge.py itself,
with this folder's hidden tests, hand-ins and seed word.

    python3 blind/invented/judge.py <id> ... [judge.py's options but --export]
    python3 blind/invented/judge.py negatives <id> [negatives.py's options]

There is no sigrok decoder for these protocols, so there is no sigrok-cli
judge. The second, independently written decoder takes its place, in both
judges. Seeds, bench, cores, host rule and controls are the shared code.
The practice protocol is xpwb.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "judge")]
_me = sys.modules.pop("judge", None)            # this file may itself be "judge"
import judge as J                                              # noqa: E402
import importlib.util                                          # noqa: E402

_s = importlib.util.spec_from_file_location("inv_hidden", os.path.join(HERE, "hidden.py"))
HID = importlib.util.module_from_spec(_s)
_s.loader.exec_module(HID)

J.BLIND, J.PRACTICE, J.pool = HERE, HID.PRACTICE, HID.drawn
J.hidden = lambda proto, check=True: HID.Hidden(proto)
J.use_decoders = lambda proto: None
J.verdict = lambda H, samples, msgs: H.verdict(samples, msgs)
os.makedirs(os.path.join(HERE, "build"), exist_ok=True)

if __name__ == "__main__":
    if any(a.startswith("--exp") for a in sys.argv):
        sys.exit("--export is for sigrok-cli, which has no decoder for an invented protocol")
    if sys.argv[1:2] == ["negatives"]:
        import negatives
        sys.argv = ["negatives.py", *(sys.argv[2:] or [HID.PRACTICE])]
        sys.exit(negatives.main())
    sys.exit(J.main())
