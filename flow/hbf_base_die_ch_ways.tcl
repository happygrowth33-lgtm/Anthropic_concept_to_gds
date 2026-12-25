# Places of the registers on the long ways of the strip (WAY_PLAN of way_plan.tcl). Heights in um from the floor plan (lay/plan/channel.md): the
# spine is free from x 629 on beside link and route (y 2039 .. 2386), from 624 beside hbf_wr_ctl, from 581 beside mgt, blk and boot
# (y 933 .. 1737). A register stands about in the middle between the two ends of its way, 250 to 500 um from each.
wp_skip lclk refclk pins_clk*
# look-up of hbf_rd_core (y 1749) in hbf_wr_ctl (y 2020): 271 um up the gap of 1.7 um between them, its rows end in front of a BUFx8
wp_gap u_channel.u_ctl/pw_valid 431.7 1749 2020 2 BUFx4f_ASAP7_75t_R
# at hbf_mgt
wp_regs 584 1741 641 1762 {u_channel.u_way_ao.(q_d|q_t|busy|s_ack|s_a|a_o)} {u_channel.u_way_sb.(d_q|d_valid|q_o|a_d|a_t)} {u_channel.(stop_b|u_way_cold.q|u_way_ev.q)}
# look-ups of hbf_rd_core in hbf_blk: in front of the pins of hbf_blk (y 1555 .. 1631) and of hbf_rd_core (y 1740)
wp_regs 582 1575 594 1586 {u_channel.u_way_lq.q} {u_channel.u_way_la.s}
wp_regs 434 1752 446 1755 {u_channel.u_way_la.q}
# "this block is gone": at the pins of hbf_blk and of hbf_wr_ctl
wp_regs 582 1560 594 1566 {u_channel.u_way_ib.(q_d|q_t|busy|s_ack|a_o)}
wp_regs 495 1779 521 1782 {u_channel.u_way_ib.(d_q|d_valid|q_o|a_t)}
# half way up, beside the lower end of hbf_link_dev
wp_regs 629.5 2098 641 2150 {u_channel.u_way_(ao|sb).u_[qa].q} {u_channel.u_way_(lk|up|run|tb).q} {u_channel.u_way_(ev|cold).s}
wp_regs 629.5 2085.5 641 2091 gate
# the copies of the gate at the pins of their ports, between hbf_route and hbf_link_dev
wp_near 2086.5 2090.5 {g_port.g_copy.u_open/q}
# top zone, the corner over the spine
wp_regs 590 2398 641 2420 {u_channel.u_way_ao.(d_q|d_valid|q_o|a_d|a_t)} {u_channel.u_way_sb.(q_d|q_t|busy|s_ack|s_a|a_o)} {u_channel.lk_(idx_t|idx_q|word_t)}
# between hbf_wr_ctl (y 1788) and hbf_dat (y 933)
# hbf_dat wants cd_v and cd_go about 600 ps before its tick: these registers stand in its half of the way, those of the answers in the middle
wp_regs 582 1118 641 1190 {u_channel.u_way_wr.cd_.*}
wp_regs 582 1310 641 1318 {u_channel.u_way_wr.dc_.*}
# between hbf_boot (y 958 .. 1105), hbf_dat (y 933) and hbf_mgt (y 1640 .. 1737)
wp_regs 582 1270 641 1290 {u_channel.u_way_we.*}
wp_regs 582 1430 641 1450 {u_channel.u_way_cf.*}
wp_regs 582 1385 641 1400 {u_channel.u_way_be.*}
wp_regs 582 1404 641 1407 {u_channel.u_way_(bt|c2).q}
wp_regs 600 1590 641 1600 {u_channel.u_way_st.q}
wp_regs 600 1604 641 1607 {u_channel.u_way_fi.q} {u_channel.u_way_tb.s}
wp_regs 600 1240 641 1243 {u_channel.quiet} {u_channel.idle_q}
# the chain of every reset at the pin it leads to; its first registers, which have to see the end of the reset at once, nearer to its source
wp_regs 616 1766 626 1771 {u_channel.u_rst_(blk|low|boot|dat)/s\[0\]}
wp_regs 616 1455 626 1460 {u_channel.u_rst_(blk|low|boot|dat)/s\[1\]}
wp_regs 616 1200 626 1205 {u_channel.u_rst_(boot|dat)/s\[2\]}
wp_regs 629.5 2055 641 2060 {u_channel.u_rst_route/.*}
wp_regs 434 1745 446 1750 {u_channel.u_rst_rd/.*}
wp_regs 450 1776 466 1781 {u_channel.u_rst_ctl/.*}
wp_regs 582 1700 595 1705 {u_channel.u_rst_mgt/.*}
wp_regs 582 1378 595 1383 {u_channel.u_rst_blk/.*}
wp_regs 582 1000 595 1005 {u_channel.u_rst_boot/.*}
wp_regs 600 948 613 953 {u_channel.u_rst_dat/.*}
wp_regs 600 2424 613 2429 {u_channel.u_rst_top/.*}
# hbf_link_dev wants its reset 825 ps before its tick: the register stands at the pin. The switch of the adapter's side gates what goes from
# the adapter to the link, in the gap between them
wp_regs 629.5 2250 632 2255 {u_rst_link.rst_n}
wp_regs 203 2388 221 2393 {u_on_adp.g_bit.u_ff/(meta|q)}
wp_regs 600 1766 613 1771 {u_channel.u_rst_mid/.*}
wp_regs 600 1246 613 1251 {u_channel.u_rst_low/.*}
