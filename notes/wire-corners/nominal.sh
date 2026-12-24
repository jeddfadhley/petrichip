#!/bin/bash
# Reproduce the shipped figures from the shipped files, before anything else.
. "$(dirname "$0")/lib.sh"
for c in slow typ fast; do sta $c /run_in/final/spef/nom/tt_um_petrichip.nom.spef shipped -e PATHS=1 -e SDF=/b/shipped.$c.sdf; done
