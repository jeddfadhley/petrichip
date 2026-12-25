#!/usr/bin/env bash
# blind/run_round.sh for the invented protocols: the same script, with one word
# changed on the way in (blind/round.py -> blind/invented/round.py).
#
#   PRESET=feat-safe blind/invented/run_round.sh <run-dir> <model> <id>...
#   DRYSHOW=1 blind/invented/run_round.sh          prints the script that would run
#
# After an infrastructure error, blind/continue_round.sh works as it is.
set -euo pipefail
S=$(cd "$(dirname "$0")/.." && pwd)/run_round.sh
[ "$(grep -c 'REPO/blind/round\.py' "$S")" = 1 ] || { echo "run_round.sh has changed" >&2; exit 1; }
T=$(sed 's#\$REPO/blind/round\.py#$REPO/blind/invented/round.py#' "$S")
[ -z "${DRYSHOW:-}" ] || { printf '%s\n' "$T"; exit 0; }
exec bash -c "$T" "$S" "$@"
