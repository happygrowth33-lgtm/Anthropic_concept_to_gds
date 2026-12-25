foreach c {create_clock create_generated_clock set_clock_groups set_max_delay set_min_delay set_data_check set_max_skew set_clock_latency set_propagated_clock set_clock_uncertainty set_false_path set_multicycle_path write_timing_model report_clock_skew report_clock_latency report_check_types report_checks set_input_delay set_output_delay set_disable_timing read_liberty set_clock_sense set_timing_derate report_clock_min_period find_timing_paths report_path_delay set_bus_skew report_datasheet get_timing_edges group_path unset_path_exceptions set_macro_extension place_pin make_tracks} {
  if {[llength [info commands $c]] || [llength [info commands ::sta::$c]]} { puts "HAVE $c" } else { puts "MISSING $c" }
}
catch {puts [info body set_max_delay]}
catch {puts [info args set_data_check]; puts [info body set_data_check]}
catch {puts [info body write_timing_model]}
catch {puts "VERSION [openroad_version]"}
exit
