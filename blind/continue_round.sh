#!/usr/bin/env bash
# The PetriChip blind round: the one "Continue." allowed after an infrastructure error
# For each decoder whose session has no
# final result, or whose result is an error, resumes that same session in
# the same sandbox with the same settings and the single prompt "Continue.",
# once. Output: <run-dir>-logs/<decoder>/transcript-continue.jsonl and a line
# in times.txt. Decoders whose session ended normally are left alone.
#
#   blind/continue_round.sh <run-dir> <model> <decoder>...
set -euo pipefail
[ $# -ge 3 ] || { sed -n '2,10p' "$0"; exit 2; }
RUN=$(python3 -c 'import os,sys;print(os.path.abspath(sys.argv[1]))' "$1"); MODEL=$2; shift 2
LOGS="$RUN-logs"
for p in "$@"; do
  lg="$LOGS/$p"; me="$RUN/$p"
  [ -f "$lg/transcript-continue.jsonl" ] && { echo "$p: already continued once"; continue; }
  state=$(python3 - "$lg/transcript.jsonl" <<'PY'
import json, sys
sid, res = None, None
for l in open(sys.argv[1]):
    try: e = json.loads(l)
    except ValueError: continue
    sid = e.get("session_id") or sid
    if e.get("type") == "result": res = e
ok = res is not None and not res.get("is_error") and res.get("subtype") == "success"
print(("ok" if ok else "infra"), sid or "none")
PY
)
  read -r kind sid <<< "$state"
  if [ "$kind" = ok ] || [ "$sid" = none ]; then echo "$p: $kind (no continue)"; continue; fi
  echo "$p: infrastructure error; Continue. once (session $sid)"
  (
    cd "$me"
    for v in $(compgen -e | grep -E '^(CLAUDE|AI_AGENT)'); do unset "$v"; done
    export GIT_CONFIG_GLOBAL=/dev/null TMPDIR="$me/.tmp" TMP="$me/.tmp" TEMP="$me/.tmp"
    export R3_ROOT="$me" PYTHONPATH="$me/.harness" PETRI_PRESET="${PRESET:-feat-safe}"
    echo "continue $(date -u +%FT%TZ)" >> "$lg/times.txt"
    set +e
    claude -p "Continue." --resume "$sid" --model "$MODEL" \
      --settings "$lg/settings.json" --strict-mcp-config --disable-slash-commands \
      --tools "Read,Write,Edit,Glob,Grep,Bash" --allowedTools "Bash" \
      --disallowedTools "WebFetch WebSearch Agent Workflow RemoteTrigger CronCreate" \
      --output-format stream-json --verbose \
      > "$lg/transcript-continue.jsonl" 2>> "$lg/stderr.txt"
    echo "exit $? $(date -u +%FT%TZ)" >> "$lg/times.txt"
  )
done
