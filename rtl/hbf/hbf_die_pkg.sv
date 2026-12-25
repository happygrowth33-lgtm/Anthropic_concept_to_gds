// hbf_die_pkg: the wires between the parts of the base die in bundles, so that the order of the pins of two parts that touch
// each other stands in one place.
package hbf_die_pkg;
    // always-on part -> all channels
    typedef struct packed {
        logic        refclk;
        logic        aon_rst_n;
        logic        sb_rst_n;                  // also the reset of the sideband of the PHYs
        logic [7:0]  tj;
        logic [31:0] aq_rdata;
    } all_t;
    // always-on part -> one channel
    typedef struct packed {
        logic        phy_mb_rst_n;              // to the PHY, the rest to the strip
        logic        adp_on, link_on, ch_on;
        logic        adp_rst_n, link_rst_n, ch_rst_n;
        logic        aq_ack;
        logic        cold;
        logic        lived;                     // low: clear what no reset clears; also resets a synchroniser in the strip
    } cmd_t;
    // one channel -> always-on part
    typedef struct packed {
        logic        rq_valid;
        logic [1:0]  rq_type;
        logic        quiet;
        logic [2:0]  part_rst_n;
        logic        aq_valid, aq_we;
        logic [11:0] aq_addr;
        logic [31:0] aq_wdata;
        logic        run, fatal, stopped, tables_ok, awake, cattrip, light, shutdown;
    } rsp_t;
    // RDI without lclk and data: PHY -> adapter, adapter -> PHY
    typedef struct packed {
        logic        trdy, valid, error;
        logic [3:0]  state_sts;
        logic        stallreq, inband_pres, clk_req, wake_ack, trainerror, cfg_crd, cfg_vld;
        logic [31:0] cfg;
    } pl_t;
    typedef struct packed {
        logic        valid, irdy;
        logic [3:0]  state_req;
        logic        stallack, clk_ack, wake_req, linkerror, cfg_crd, cfg_vld;
        logic [31:0] cfg;
    } lp_t;
endpackage
