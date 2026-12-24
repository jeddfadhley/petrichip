"""Break petrichip.py in one place at a time. The tests must fail each time.

    PYTHONPATH=sw python3 host/tests/mutants.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MUTANTS = [
    ("ignores a full FIFO", "0 if v & TX_FULL else 1", "1 if v & TX_FULL else 1"),
    ("start leaves old faults", "RUN | CLEAR | (HALT", "RUN | (HALT"),
    ("reads an empty FIFO as data", "0 if v & RX_EMPTY else 1", "1"),
    ("clearing faults stops the net", "& (RUN | HALT) | CLEAR", "& HALT | CLEAR"),
    ("believes a dead MISO line", "if max(words) == 0 or min(words) == 0xFFFF:", "if False:"),
    ("writes rows while the net runs", "        self.write_reg(CTRL, CLEAR)                     # stop, forget old faults\n", ""),
    ("skips the load check", "if list(got) != list(want):", "if False:"),
    ("takes a damaged image", "if len(image) < 45 or sha256(image[:-32]).digest() != image[-32:]:", "if False:"),
    ("takes a net without a PASS", "if not passed and unchecked != name:", "if False:"),
    ("ignores the self-test's answers", "if got != ws:", "if False:"),
    ("ignores input levels", "if levels & ws[0] != ws[1]:", "if False:"),
    ("leaves the test's settings", "        self._settings(settings)\n", ""),
    ("leaves breakpoints and waits", "        finally:\n            self.reset()\n        self._s",
     "        finally:\n            pass\n        self._s"),
    ("loses the credit limit", "room = min(room, FIFO - (sent - len(got)))", "pass"),
    ("wrong token word", "self.write_reg(reg + k, mask[k])", "self.write_reg(reg, mask[k])"),
]


def run(source):
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "petrichip.py"), "w") as f:
            f.write(source)
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider",
                            os.path.join(HERE, "test_petrichip.py"), os.path.join(HERE, "test_safe_load.py")],
                           env=dict(os.environ, PETRICHIP_LIB=d), capture_output=True, text=True)
        assert r.returncode in (0, 1), r.stdout + r.stderr
        failed = [x.split(" - ")[0].split("::")[-1] for x in r.stdout.splitlines()
                  if x.startswith("FAILED")]
        return failed[0] if r.returncode else None


with open(os.path.join(HERE, "..", "petrichip.py")) as fh:
    good = fh.read()
assert run(good) is None, "the unbroken library must pass"
missed = 0
for name, old, new in MUTANTS:
    assert good.count(old) == 1, old
    by = run(good.replace(old, new))
    print("%-32s %s" % (name, "caught by " + by if by else "NOT CAUGHT"))
    missed += by is None
sys.exit(missed)
