// hbf_route: sends what arrives at the four AXI ports of a channel to the read path, the write
// path or the registers and commands, and joins their answers. The four ports have nothing in common.
//
//   AR -> u_ar -> order -> f_ar (AxUSER[1:0] = 00: flash)     R <- u_r <- f_r, m_r, refused in here
//                      \-> m_ar (10: ADMIN; 01 and 11: hbf_csr refuses them with 0x3), by way of the serial link hbf_adm_rt
//   AW -> two places -> order -> f_aw, m_aw -> list of the write bursts    B <- u_b <- f_b, m_b, refused
//   W  -> u_w -> to where the oldest burst of the list went
//
// Order of equal IDs: see hbf_route_ord. A read never overtakes a write to the same page that stands in here at the
// same port: it would get the old contents, for the write path does not know the write yet (5.4.3). It waits for
// 2**WAIT_LG cycles, for a host may want to see it before it sends the data that hold up the write; if the
// write still stands here then, the read is refused with 0xA. No read is compared with writes at other ports, or with those
// that still wait in the link although the host has seen AWREADY: "never the old contents" holds from the moment on when
// the write path has the write. A host that has to be sure waits for the answer to the write. A read that comes in the same
// cycle as a write waits a cycle and is compared with it.
//
// rd_hold: hbf_csr exchanges two zones. No flash read goes to the cores: one that had to wait there for its plane would
// come back with the data of the other zone. What is under way ends as always; rd_none says that nothing is left.
//
// Flash commands are answered in here, without data, when they cannot be served:
//   read behind a write to its page  0xA "write is pending", see above
//   core dies not ready, or EN = 0   read 0x2 "temporarily restricted", write 0xD (vendor code; no other
//                                    code of table 13 fits); info 1: EN is 0, 2: start is under way,
//                                    3: stopping or stopped, 4: the core dies do not answer
//   severe throttling                0x9, info 1. When the cores have finished and 2**SEV_LG cycles later, so
//                                    that commands still on their way through the link are answered too, all ready
//                                    signals go low until the stack is cooler (9.2)
// ADMIN commands go on in all these cases, but for the last one.
// run, en and severe stop the offers to the cores two cycles later, and fl_idle follows the offers two cycles behind: whoever
// changes one of these levels and waits for the end of the flash commands looks at fl_idle for longer than that (hbf_boot: 32).
//
// flush (one cycle or longer): the link was lost, nobody waits for the answers. Nothing new is taken until all that
// is under way has ended and has left the queues in here: answers are thrown away and write data that never came are made up. hbf_csr does
// not carry out a command while `flushing` is 1; hbf_wr_core should answer half-collected units then, as for a stop.
//
// The block is as wide as the channel, 0.63 mm: the read halves of the four ports stand on the left, above the read path, the write
// halves on the right, above the write path, and what they have in common (state, link to hbf_csr) at the right edge. So there is
// a register at both ends of every way between them: state of the channel -> hbf_tap in every half, halves -> `shared` below.
`default_nettype none
module hbf_route
    import hbf_pkg::*;
#(
    parameter logic [ID_W-1:0] ADM_ID = '1,     // AXI ID the host should keep for ADMIN commands
    parameter int              CNT_W  = 10,     // 2**CNT_W - 2 flash commands under way per port and direction
    parameter int              SEV_LG = 12,
    parameter int              WAIT_LG = 8
) (
    input  wire                         clk,
    input  wire                         rst_n,
    input  wire                         run,        // hbf_boot: core dies and tables are ready
    input  wire                         en,         // hbf_csr: BUCC.EN
    input  wire  [1:0]                  shst,       // hbf_boot: 0 in operation, else stopping or stopped
    input  wire                         fatal,      // hbf_boot: the core dies do not answer
    input  wire                         severe,     // hbf_therm
    input  wire                         flush,
    output logic                        flushing,
    output logic                        f_flushing, // the same in step with f_w_*: beats of now may be made up and do not count
    output logic                        fl_idle,    // no flash command is under way in the cores
    output logic                        ad_wait,    // an answer of hbf_csr to a write still waits for the host
    // hbf_csr wants to change the settings of the read path: from the next moment without a flash command on none goes out,
    // cfg_free says so, until cfg_ask falls
    input  wire                         cfg_ask,
    output logic                        cfg_free,
    input  wire                         rd_hold,    // hbf_csr: level, no flash read goes to the cores
    output logic                        rd_none,    // rd_hold is in effect and no flash read is under way in the cores

    // host: AXI over UCIe (hbf_link_dev), table 11
    input  wire  [3:0]                  ar_valid,
    output logic [3:0]                  ar_ready,
    input  wire  [3:0][ID_W-1:0]        ar_id,
    input  wire  [3:0][ADDR_W-1:0]      ar_addr,
    input  wire  [3:0][7:0]             ar_len,
    input  wire  [3:0][USER_W-1:0]      ar_user,
    output logic [3:0]                  r_valid,
    input  wire  [3:0]                  r_ready,
    output logic [3:0][ID_W-1:0]        r_id,
    output logic [3:0][511:0]           r_data,
    output logic [3:0][2:0]             r_resp,
    output logic [3:0]                  r_last,
    output logic [3:0][USER_W-1:0]      r_user,
    input  wire  [3:0]                  aw_valid,
    output logic [3:0]                  aw_ready,
    input  wire  [3:0][ID_W-1:0]        aw_id,
    input  wire  [3:0][ADDR_W-1:0]      aw_addr,
    input  wire  [3:0][7:0]             aw_len,
    input  wire  [3:0][USER_W-1:0]      aw_user,
    input  wire  [3:0]                  w_valid,
    output logic [3:0]                  w_ready,
    input  wire  [3:0][511:0]           w_data,
    input  wire  [3:0]                  w_last,     // not used: a burst ends after AWLEN + 1 beats
    output logic [3:0]                  b_valid,
    input  wire  [3:0]                  b_ready,
    output logic [3:0][ID_W-1:0]        b_id,
    output logic [3:0][2:0]             b_resp,
    output logic [3:0][USER_W-1:0]      b_user,

    // flash: ar and r to hbf_rd_core; aw, w and b to hbf_wr_core. Only commands with AxUSER[1:0] = 00
    output logic [3:0]                  f_ar_valid,
    input  wire  [3:0]                  f_ar_ready,
    output logic [3:0][ID_W-1:0]        f_ar_id,
    output logic [3:0][ADDR_W-1:0]      f_ar_addr,
    output logic [3:0][7:0]             f_ar_len,
    output logic [3:0][USER_W-1:0]      f_ar_user,
    input  wire  [3:0]                  f_r_valid,
    output logic [3:0]                  f_r_ready,
    input  wire  [3:0][ID_W-1:0]        f_r_id,
    input  wire  [3:0][511:0]           f_r_data,
    input  wire  [3:0][2:0]             f_r_resp,
    input  wire  [3:0]                  f_r_last,
    input  wire  [3:0][USER_W-1:0]      f_r_user,
    output logic [3:0]                  f_aw_valid,
    input  wire  [3:0]                  f_aw_ready,
    output logic [3:0][ID_W-1:0]        f_aw_id,
    output logic [3:0][ADDR_W-1:0]      f_aw_addr,
    output logic [3:0][7:0]             f_aw_len,
    output logic [3:0][USER_W-1:0]      f_aw_user,
    output logic [3:0]                  f_w_valid,
    input  wire  [3:0]                  f_w_ready,
    output logic [3:0][511:0]           f_w_data,
    output logic [3:0]                  f_w_last,
    input  wire  [3:0]                  f_b_valid,
    output logic [3:0]                  f_b_ready,
    input  wire  [3:0][ID_W-1:0]        f_b_id,
    input  wire  [3:0][2:0]             f_b_resp,
    input  wire  [3:0][USER_W-1:0]      f_b_user,

    // all other commands: hbf_csr. In each direction the same number of registers in all wires; flushing, ad_wait, cfg_free go with
    // m_dn_*, cfg_ask with m_up_*
    output logic                        m_dn_v,
    output logic [1:0]                  m_dn_kind,
    output logic [1:0]                  m_dn_port,
    output logic [31:0]                 m_dn_d,
    output logic [3:0]                  m_w_new,
    output logic [3:0]                  m_r_free,
    output logic [3:0]                  m_b_free,
    input  wire                         m_up_v,
    input  wire                         m_up_kind,
    input  wire  [1:0]                  m_up_port,
    input  wire  [31:0]                 m_up_d,
    input  wire  [3:0]                  m_ar_free,
    input  wire  [3:0]                  m_aw_free,
    input  wire  [3:0]                  m_w_go
);
endmodule
`default_nettype wire
