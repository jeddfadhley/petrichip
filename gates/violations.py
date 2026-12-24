"""Summary of one CVC run: violations.py LOG PERIOD_PS   (the first rising edge is one period in)"""
import collections, re, sys

log, edge = open(sys.argv[1], errors="replace").read(), int(sys.argv[2])
v = re.findall(r"now ([\d.]+) ps \[566\] timing violation in (\S+) \(diff\. .*?\n \$(\w+)\((.*?)\);", log)
early = [x for x in v if float(x[0]) < edge]; first = [x for x in v if edge <= float(x[0]) < 2 * edge]; late = [x for x in v if float(x[0]) >= 2 * edge]
kinds = lambda s: dict(collections.Counter(x[2] for x in s))
print(f"  timing violations before the first clock edge (power-up): {len(early)} {kinds(early)}")
if first:
    print(f"  timing violations at the first clock edge, reset not yet settled: {len(first)} {kinds(first)}")
print(f"  timing violations in the rest of the run: {len(late)} {kinds(late)} in {len(set(x[1] for x in late))} cells")
for x in late[:3]:
    print(f"    {x[0]} ps {x[1]} ${x[2]}({x[3]})")
for l in re.findall(r"^(?:clock \d+: pads.*|.*pad different.*|.*latest pad.*)$", log, re.M):
    print("  " + l)
other = collections.Counter(re.findall(r"(?:ERROR|WARN)\*\* (?:now [\d.]+ ps )?\[(\d+)\]", log)); other.pop("566", None)
print(f"  other simulator messages by number: {dict(other)}")
m = re.search(r"There were .*", log); print("  " + (m[0] if m else "RUN DID NOT FINISH"))
