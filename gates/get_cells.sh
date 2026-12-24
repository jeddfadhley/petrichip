#!/bin/sh
# Downloads the PDK's two cell model files (0.1 MB) into gates/build/pdk and checks their hashes.
cd "$(dirname "$0")" || exit 1; mkdir -p build/pdk; cd build/pdk || exit 1
for f in stdcell udp; do
  curl -sSfLO https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_$f.v || exit 1; done
shasum -a 256 -c - <<S
485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735  sg13cmos5l_stdcell.v
5491a3edf7468792b5222e7abe057e0583a407c01b2086d4fd44a55b6cf88055  sg13cmos5l_udp.v
S
