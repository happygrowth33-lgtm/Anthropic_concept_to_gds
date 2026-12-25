# M7 between the two halves stays free for clock and reset of a column (attn_tile)
odb::dbObstruction_create [ord::get_db_block] [[ord::get_db_tech] findLayer M7] {*}[lmap v {192.2 0 199.2 70.848} { ord::microns_to_dbu $v }]
