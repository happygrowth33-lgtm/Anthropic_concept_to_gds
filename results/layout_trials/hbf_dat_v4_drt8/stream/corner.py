"""Use the frozen signoff constraints and timing checks up to and including the 200 ps pin rule."""
from pathlib import Path
import sys


def prepare(flow, dest):
    # Frozen version adds only per-pin OVER lines to this project's timing checks.
    original = (flow/'signoff.tcl').read_text()
    head, marker, _ = original.partition('\n# Edges at our output pins with 30 fF')
    assert marker and 'say setup_pins_rule_ps $rule' in head
    label = 'puts "WORST SLEWS AND LOADS"'
    assert head.count(label) == 1
    paths = """puts "NEGATIVE_INTERNAL_PATHS"
foreach analysis {max min} {
    report_checks -from [get_clocks clk] -to [get_clocks clk] -path_delay $analysis -slack_max 0 -group_path_count 100 -endpoint_path_count 1 -format full_clock_expanded -fields {slew cap fanout} -digits 4
}
puts "END_INTERNAL_PATHS"
"""
    (dest/'check.tcl').write_text(head.replace(label,paths+label)+'\nreport_parasitic_annotation\nputs "CORNER_DONE"\n')


if __name__ == '__main__':
    action, flow, dest, *args = sys.argv[1:]
    if action == 'prepare':
        prepare(Path(flow),Path(dest))
    else:
        from timing_record import record
        assert action == 'record'
        record(Path(dest),args[0],*map(Path,args[1:]),Path(flow))
