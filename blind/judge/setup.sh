#!/usr/bin/env bash
# Decoders for the judges, into the ignored folder blind/build/.
#   blind/judge/setup.sh [local clone of libsigrokdecode]
# Copies (or clones) libsigrokdecode at the pinned commit, and builds libirmp,
# the C library that only the ir_irmp decoder needs (needs pkg-config, glib).
set -euo pipefail
PIN=71f451443029322d57376214c330b518efd84f88
B=$(cd "$(dirname "$0")/.." && pwd)/build
D=$B/libsigrokdecode
mkdir -p "$B/libirmp"
[ -d "$D" ] || git clone -q "${1:-https://github.com/sigrokproject/libsigrokdecode}" "$D"
git -C "$D" checkout -q "$PIN"
[ "$(git -C "$D" rev-parse HEAD)" = "$PIN" ] && [ -z "$(git -C "$D" status --porcelain)" ] \
  || { echo "libsigrokdecode is not a clean copy of $PIN" >&2; exit 1; }
case $(uname) in Darwin) L=libirmp.dylib; X="-undefined dynamic_lookup" ;; *) L=libirmp.so; X= ;; esac
if [ ! -e "$B/libirmp/$L" ]; then
  cc -shared -O2 -fPIC $X -I"$(python3 -c "import sysconfig; print(sysconfig.get_paths()['include'])")" \
    $(pkg-config --cflags glib-2.0) -o "$B/libirmp/$L" "$D/irmp/irmp-main-sharedlib.c" $(pkg-config --libs glib-2.0)
fi
echo "decoders at $PIN, $L ready"
