#!/bin/bash
# The scaling study: which factors were run. Every line is a scaled case, not a corner.
S="$(dirname "$0")/scale.sh"
echo "# R and C together"; for k in 0.8 0.9 1.0 1.05 1.06 1.07 1.1 1.2 1.3; do $S slow $k $k; done
for k in 0.1 0.5 0.8 0.9 1.0 1.1 1.2 1.3 2.0 3.0; do $S fast $k $k; done
echo "# C alone"; for k in 1.01 1.015 1.02 1.022 1.05 1.06 1.07 1.1 1.206; do $S slow 1 $k; done
echo "# R alone, and R at 125 C (x1.343, process spec 3.3)"; for r in 1.05 1.1 1.343; do $S slow $r 1; done
$S slow 1.343 1.0244; $S slow 1.343 1.206
echo "# R at -40 C (x0.766)"; $S fast 0.766 1; $S fast 0.766 0.9756; $S fast 1 1.206; $S fast 1 0.794
echo "# three cases that fail, once more with their worst paths (in build/)"; PATHS=1 $S slow 1.1 1.1; PATHS=1 $S slow 1.2 1.2; PATHS=1 $S fast 3.0 3.0
