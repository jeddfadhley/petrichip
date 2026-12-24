# Shared by the run scripts: paths and the two container calls. One heavy job at a time.
# Set RUN and PDK first, both as absolute paths:
#   RUN  the folder runs/wokwi of the layout artifact GDS_logs-feat-safe, run 51513358370
#   PDK  the folder ihp-sg13cmos5l of IHP-Open-PDK at e73adb4045731ddec21634146d536380057f6a26
HERE=$(cd "$(dirname "$0")" && pwd); TREE=$(cd "$HERE/../.." && pwd); B=$TREE/build
: "${RUN:?set RUN to the layout run folder, runs/wokwi}" "${PDK:?set PDK to the ihp-sg13cmos5l folder}"
mkdir -p "$B"
IMG=ghcr.io/librelane/librelane:3.1.0rc1
box() { nice -n 10 docker run --rm --pull never --network none --cpus 4 -v "$RUN":/run_in:ro -v "$PDK":/pdk:ro -v "$HERE":/s:ro -v "$B":/b "$@"; }
extract() { # name tech-lef rules
  box -e TLEF="$2" -e RULES="$3" -e OUT=/b/$1.spef -e PDK=/pdk -e RUN=/run_in $IMG openroad -exit -threads 4 -no_splash /s/extract.tcl > "$B/$1.extract.log" 2>&1 || { tail -5 "$B/$1.extract.log"; return 1; }
}
sta() { # corner spef tag [-e VAR=.. ...]
  local c=$1 s=$2 t=$3 l i; shift 3
  case $c in slow) l=slow_1p08V_125C i=slow_1p08V_3p0V_125C;; typ) l=typ_1p20V_25C i=typ_1p2V_3p3V_25C;; fast) l=fast_1p32V_m40C i=fast_1p32V_3p6V_m40C;; esac
  box -e LIB=/pdk/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$l.lib -e IOLIB=/pdk/libs.ref/sg13cmos5l_io/lib/sg13cmos5l_io_$i.lib \
    -e SPEF="$s" -e RUN=/run_in -e TAG="$t/$c" "$@" $IMG sta -no_splash -exit /s/sta.tcl > "$B/$t.$c.log" 2>&1
  grep '^RESULT' "$B/$t.$c.log" || { tail -5 "$B/$t.$c.log"; return 1; }
}
