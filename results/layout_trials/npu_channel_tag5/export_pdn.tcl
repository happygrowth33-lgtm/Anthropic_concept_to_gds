# Export all BTerm boxes, including M8 power rails on the child blocks.
read_db $::env(INPUT_ODB)
set blk [ord::get_db_block]
if {[$blk getDbUnitsPerMicron]!=1000} {error "unexpected units"}
puts "SIZE [[$blk getDieArea] xMax] [[$blk getDieArea] yMax]"
set pins 0
foreach port [$blk getBTerms] {
  set found 0
  set kind [expr {[$port getSigType] in {POWER GROUND} ? [$port getSigType] : "PORT"}]
  foreach bpin [$port getBPins] {
    foreach rect [$bpin getBoxes] {
      puts "$kind [$port getName] [$port getIoType] [[$rect getTechLayer] getName] [$rect xMin] [$rect yMin] [$rect xMax] [$rect yMax]"
      incr found
    }
  }
  if {!$found} {error "unplaced [$port getName]"}
  incr pins
}
puts "DONE $pins"
