# Paths and hashes. The scripts source this from gates/.
# The layout's netlist is in netlist/. get_cells.sh puts the PDK's cell models in build/pdk;
# to use an installed PDK, set PDK_CELLS to its libs.ref/sg13cmos5l_stdcell/verilog.
PDK_CELLS=${PDK_CELLS:-build/pdk}
NL=build/tt_um_petrichip.nl.v
NL_SHA=12e4f2cd36b06a27a0d216e7ba607aca297ee60fc4a4380848ebaeb821eb373f
CORE_SHA=6251701ca0c71de97fd7619b80dbd3a01dd7a35b7ec6cd73a3b4e95b41807b6a
CELLS_SHA=485945f1b167daa68354548f46c95bdbff7d931516fc5b4edd47f2e2cd555735
sha() { shasum -a 256 "$1" | cut -d' ' -f1; }
mkdir -p build; [ -f $NL ] || gzip -dc netlist/tt_um_petrichip.nl.v.gz > $NL
[ "$(sha "$NL")" = $NL_SHA ] || { echo "wrong netlist $NL"; exit 1; }
[ "$(sha "$ROOT/src/petrichip_core.v")" = $CORE_SHA ] || { echo "wrong core"; exit 1; }
[ -f "$PDK_CELLS/sg13cmos5l_stdcell.v" ] || { echo "no cell models in $PDK_CELLS: run gates/get_cells.sh first"; exit 1; }
[ "$(sha "$PDK_CELLS/sg13cmos5l_stdcell.v")" = $CELLS_SHA ] || { echo "wrong cell models in $PDK_CELLS"; exit 1; }
