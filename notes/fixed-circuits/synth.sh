#!/bin/bash
# LibreLane's synthesis and pre-layout timing steps on the fixed circuits, with the
# shipped src/config.json and the image that made the shipped layout. synth.sh WORK_DIR [DESIGN...]
# The core itself (add tt_um_petrichip; about 42 minutes) is not rerun: its figures come from the shipped run's own reports.
set -e
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$HERE/../..; W=$1; shift; mkdir -p "$W"
cp "$HERE/fixed.v" "$ROOT/src/petrichip_core.v" "$ROOT/src/tt_um_petrichip.v" "$W/"
for d in ${@:-fixed_uart:4 fixed_uart:0 fixed_spi:4 fixed_spi:0 fixed_i2c:4 fixed_i2c:0}; do
  python3 - "$ROOT/src/config.json" "$W" "$d" <<'P'
import json, sys
c = json.load(open(sys.argv[1])); top, _, depth = sys.argv[3].partition(":")
c.pop("//", None); c["DESIGN_NAME"] = top
c["VERILOG_FILES"] = ["dir::fixed.v"] if depth else ["dir::tt_um_petrichip.v", "dir::petrichip_core.v"]
if depth: c["SYNTH_PARAMETERS"] = [f"DEPTH={depth}"]
json.dump(c, open(f"{sys.argv[2]}/{sys.argv[3].replace(':', '_')}.json", "w"), indent=1)
P
  n=${d/:/_}; rm -rf "$W/runs/$n"
  docker run --rm --cpus 4 -v "$W":/w -v "$HOME/.volare":/pdk:ro -w /w --entrypoint librelane ghcr.io/librelane/librelane:3.1.0rc1 \
    --manual-pdk --pdk-root /pdk/ciel/ihp-sg13/versions/e73adb4045731ddec21634146d536380057f6a26 --pdk ihp-sg13cmos5l \
    --run-tag $n -T OpenROAD.STAPrePNR $n.json > "$W/$n.log" 2>&1 || { tail -20 "$W/$n.log"; exit 1; }
done
python3 "$HERE/table.py" "$W"
