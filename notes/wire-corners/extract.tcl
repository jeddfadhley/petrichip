# Extract the wires of the shipped layout, as the flow does (OpenRCX, -lef_res).
#   openroad -exit extract.tcl   with TLEF, RULES, OUT, PDK, RUN in the environment
read_lef $::env(TLEF)
read_lef $::env(PDK)/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef
read_lef $::env(PDK)/libs.ref/sg13cmos5l_io/lef/sg13cmos5l_io.lef
read_def $::env(RUN)/final/def/tt_um_petrichip.def
define_process_corner -ext_model_index 0 CURRENT_CORNER
set_extraction_rules_file $::env(RULES)
extract_parasitics -lef_res
write_spef $::env(OUT)
