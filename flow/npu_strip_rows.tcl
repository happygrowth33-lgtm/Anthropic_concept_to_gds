# No cells, no rows; the first and the last one stay, because the area of the core is the box around all rows
set rows [[ord::get_db_block] getRows]; set lo 1e9; set hi -1
foreach r $rows { set y [[$r getBBox] yMin]; if {$y < $lo} { set lo $y; set first $r }; if {$y > $hi} { set hi $y; set last $r } }
foreach r $rows { if {$r ne $first && $r ne $last} { odb::dbRow_destroy $r } }
