#!/bin/bash
# Fresh Ubuntu machine: OSS CVC from source, the PDK's cell models, the public layout run's files.
set -e
mkdir -p ../w out; cd ../w
git clone -q https://github.com/cambridgehackers/open-src-cvc.git cvc
git -C cvc checkout -q 1c5e043ec33ef6f1fdbf38565501c944893a83cf
(cd cvc/src && make -j4 > ../../cvc.log 2>&1) || { tail -30 cvc.log; exit 1; }
cp "$(find cvc -name cvc64 -type f -perm -u+x | head -1)" cvc64; ls -la cvc64
PDK=e73adb4045731ddec21634146d536380057f6a26
for f in stdcell udp; do
  curl -sSfLO https://raw.githubusercontent.com/IHP-GmbH/IHP-Open-PDK/$PDK/ihp-sg13cmos5l/libs.ref/sg13cmos5l_stdcell/verilog/sg13cmos5l_$f.v; done
gh run download 51771551868 -R jeddfadhley/petrichip -n GDS_logs-feat-safe -D gds
mv gds/runs/wokwi/final .; rm -rf gds
sha256sum -c - <<S
485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735  sg13cmos5l_stdcell.v
5491a3edf7468792b5222e7abe057e0583a407c01b2086d4fd44a55b6cf88055  sg13cmos5l_udp.v
12e4f2cd36b06a27a0d216e7ba607aca297ee60fc4a4380848ebaeb821eb373f  final/nl/tt_um_petrichip.nl.v
31609bd4708e76ef4641341f39138fd47ad8518450b2f9abeb9ed371354542a9  final/sdf/nom_slow_1p08V_125C/tt_um_petrichip__nom_slow_1p08V_125C.sdf
a6197ec3818a2a0a4fc0c182dbf8061f770a813444143031d69f63965624d3c3  final/sdf/nom_fast_1p32V_m40C/tt_um_petrichip__nom_fast_1p32V_m40C.sdf
S
