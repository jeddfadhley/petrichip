#!/bin/sh
# ci/regen.sh: regenerate src/petrichip_core.v (Config.Default) and every
# ci/configs/NAME/petrichip_core.v from its preset file. Needs the opam switch.
set -e
cd "$(dirname "$0")/.."
eval "$(opam env --switch=petrichip)"
(cd hw && dune build ./bin/generate.exe)
G=hw/_build/default/bin/generate.exe
$G > src/petrichip_core.v.tmp && mv src/petrichip_core.v.tmp src/petrichip_core.v
for d in ci/configs/*/; do
  p=$(cat "$d/preset")
  $G -config "$p" > "$d/petrichip_core.v.tmp" && mv "$d/petrichip_core.v.tmp" "$d/petrichip_core.v"
  echo "$d ($p): $(wc -l < "$d/petrichip_core.v") lines"
done
