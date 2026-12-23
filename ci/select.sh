#!/bin/sh
# ci/select.sh NAME: put config NAME's generated core (and its info.yaml / src/config.json
# variants, if present) in place of the committed ones before a GDS or test run.
# NAME=default leaves the committed src/ alone.
set -e
cd "$(dirname "$0")/.."
N=${1:-default}
[ "$N" = default ] && { echo "config default: committed src/"; exit 0; }
D=ci/configs/$N
[ -f $D/petrichip_core.v ] || { echo "no $D/petrichip_core.v"; exit 2; }
cp $D/petrichip_core.v src/petrichip_core.v
[ -f $D/info.yaml ] && cp $D/info.yaml info.yaml
[ -f $D/config.json ] && cp $D/config.json src/config.json
echo "config $N: $(wc -l < src/petrichip_core.v) lines, tiles $(grep -o 'tiles: *"[^"]*"' info.yaml)"
