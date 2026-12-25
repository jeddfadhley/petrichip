# Time the shipped netlist at one library corner with one set of wires (OpenSTA).
#   sta -exit sta.tcl   with LIB, IOLIB, SPEF, RUN, TAG in the environment
#   PERIOD: another clock period (default: the SDC's 20 ns; pad delays stay 4 ns)
#   SDF: also write the delays here.  PATHS: also print the worst path of each kind
read_liberty $::env(LIB)
read_liberty $::env(IOLIB)
read_verilog $::env(RUN)/final/nl/tt_um_petrichip.nl.v
link_design tt_um_petrichip
set f [open $::env(RUN)/final/sdc/tt_um_petrichip.sdc]; set sdc [read $f]; close $f
if {[info exists ::env(PERIOD)]} {
  if {[regsub {create_clock -name clk -period 20\.0000} $sdc "create_clock -name clk -period $::env(PERIOD)" sdc] != 1} { error "no clock line" }
}
set f [open /tmp/used.sdc w]; puts $f $sdc; close $f
read_sdc /tmp/used.sdc
read_spef $::env(SPEF)
proc worst {delay group} {
  set p [lindex [find_timing_paths -path_delay $delay -path_group $group -group_path_count 1] 0]
  if {$p eq ""} { return "none" }
  return [format %.4f [get_property $p slack]]
}
# Read each slack at once: a later path search frees the earlier path objects.
set rr 1e9
foreach p [find_timing_paths -from [all_registers -clock_pins] -to [all_registers -data_pins] -path_delay max -group_path_count 1] {
  set s [get_property $p slack]
  if {$s < $rr} { set rr $s }
}
puts "RESULT $::env(TAG) setup [format %.4f [worst_slack -max]] tns [format %.3f [total_negative_slack -max]] hold [format %.4f [worst_slack -min]] tns [format %.3f [total_negative_slack -min]] reg2reg_setup [format %.4f $rr] recovery [worst max asynchronous] removal [worst min asynchronous] slew_viol [sta::max_slew_violation_count] cap_viol [sta::max_capacitance_violation_count]"
report_clock_min_period
report_check_types -min_pulse_width -digits 4
if {[info exists ::env(PATHS)]} {
  puts "== worst setup paths; flops and pads that miss setup: [llength [find_timing_paths -path_delay max -group_path_count 100000 -slack_max 0]]"
  report_checks -path_delay max -group_path_count 5 -format end -digits 4
  report_checks -path_delay max -format full_clock_expanded -digits 4
  puts "== worst hold paths"
  report_checks -path_delay min -group_path_count 5 -format end -digits 4
  report_checks -path_delay min -format full_clock_expanded -digits 4
  puts "== over our slew and fan-out limits"
  report_check_types -max_slew -max_fanout -violators -digits 4
  report_parasitic_annotation
}
if {[info exists ::env(SDF)]} { write_sdf -include_typ -divider . $::env(SDF) }
