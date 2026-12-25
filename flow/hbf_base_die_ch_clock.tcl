# Way of the clock through the strip: from the pin at the top down the spine at the right edge to the height of hbf_rd_core's pin (the deepest tree
# inside a core), from there back up and further down. So the cores share most of the way, and those at the top get the delay they need from the wire.
cp_line down lclk     {634.5 2484} {634.5 1230}
cp_line up   down@1230 {638.5 1230} {638.5 2440}
cp_line low  down@1230 {634.5 1228} {634.5 943}
cp_macro adapter *u_adapter/clk up 2404 {445 2404}
cp_macro link    *u_link/clk    up 2240
cp_macro route   *u_route/clk   up 2075
cp_macro ctl     *u_ctl/clk     up 1770 {500 1770}
cp_macro mgt     *u_mgt/clk     up 1690
cp_macro blk     *u_blk/clk     up 1354
cp_macro boot    *u_boot/clk    low 1000
cp_macro rd      *u_rd/clk      low 1110 {436 1110}
cp_macro dat     *u_dat/clk     low 939
cp_through pins  *u_dat/ck_th_i pins_clk\[0\] 0 low 939
cp_region fdi   0     2386 437  2396  up 2391 {440 2391}
cp_region top   437   2386 644  2489  up 2440
cp_region gap1  0     2083 644  2094  up 2088
cp_region gap2  0     2030 644  2040  up 2035
cp_region s5    620   1788 644  2386  up 2110
cp_region s4    431   1632 644  1788  up 1750
cp_region s3    579   1370 644  1632  up 1500
cp_region s2    431   1100 644  1370  up 1250
cp_region s1    431   932  644  1100  low 1000
