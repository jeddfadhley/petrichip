# Time left for the first synchroniser flop to settle, on the shipped layout (OpenSTA, slow corner).
#   sta -exit sync_slack.tcl   with LIB, FINAL (the layout run's folder) in the environment
read_liberty $::env(LIB)
read_verilog $::env(FINAL)/final/nl/tt_um_petrichip.nl.v
link_design tt_um_petrichip
read_sdc [glob $::env(FINAL)/57-openroad-stapostpnr/nom_slow_1p08V_125C/resolved.sdc]
read_spef $::env(FINAL)/final/spef/nom/tt_um_petrichip.nom.spef
puts "check: worst setup slack [worst_slack -max], worst hold slack [worst_slack -min]"
set seen {}
foreach pin [get_fanout -flat -endpoints_only -from [all_inputs -no_clocks]] {
  if {[get_property $pin lib_pin_name] ne "D"} continue
  set c [get_cells -of_objects $pin]; set first [get_full_name $c]
  foreach pe [find_timing_paths -from $c -path_delay max -group_path_count 1] {
    puts "[get_full_name $pin] ([get_full_name [get_nets -of_objects [get_pins $first/Q]]]) -> [get_full_name [get_property $pe endpoint]]: fanout ends [llength [get_fanout -flat -endpoints_only -from [get_pins $first/Q]]], slack [get_property $pe slack]"
  }
}
