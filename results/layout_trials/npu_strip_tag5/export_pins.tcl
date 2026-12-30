# Dump exact terminal geometry from the placed or routed macro, in DBU.
read_db $::env(INPUT_ODB)
set blk [ord::get_db_block]
puts "UNITS [$blk getDbUnitsPerMicron]"
puts "SIZE [[$blk getDieArea] xMax] [[$blk getDieArea] yMax]"
set pins 0
foreach port [$blk getBTerms] {
  if {[$port getSigType] in {POWER GROUND}} {continue}
  set found 0
  foreach bpin [$port getBPins] {
    foreach rect [$bpin getBoxes] {
      puts "PORT [$port getName] [$port getIoType] [[$rect getTechLayer] getName] [$rect xMin] [$rect yMin] [$rect xMax] [$rect yMax]"
      incr found
    }
  }
  if {!$found} {error "unplaced [$port getName]"}
  incr pins
}
puts "DONE $pins"
