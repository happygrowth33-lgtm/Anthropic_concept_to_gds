// eng_adapter_pkg: what the adapter of the expert engine keeps of the records that the controller sends. The positions of the fields come from soc_rec_pkg.
`default_nettype none
package eng_adapter_pkg;
    import eng_pkg::*;
    // where and what a finished record adds
    typedef struct packed {
        logic [5:0]          cnt;
        logic [7:0]          val;               // 0: nothing
        logic [1:0]          other;             // 0 own die, 1 the other one, 2 both
        logic [9:0]          xm;
        logic [16:0]         ym;
    } add_t;
    typedef struct packed {
        logic                set;               // constants
        logic [7:0]          tag;
        logic [5:0]          w_cnt;
        logic [15:0]         w_val;
        add_t                add;
        logic [PG_W-1:0]     page;
        logic [HM_W-1:0]     res;
        logic [9:0]          layer;             // labels for events
        logic [15:0]         step;
        logic [30:0]         sbase;             // sums of token T: sbase + line(T) sstep + stack kstep + NCH g + c, units of 64 bytes
        logic [15:0]         sstep, kstep;
        logic [7:0]          lasts;             // senders of choices
    } layer_t;
    typedef struct packed {
        logic [7:0]          tag;
        logic [5:0]          w_cnt;
        logic [15:0]         w_val;
        add_t                add;
        logic                win, write, list;  // only inside a window, to the flash, from a list
        logic [PG_W-1:0]     page;
        logic [1:0]          lane;
        logic [3:0]          channel;
        logic [24:0]         word;              // of the port of this channel: first word, or first word of the list
        logic [15:0]         count;
    } copy_t;
    // the constants of expert_engine, in its widths
    typedef struct packed {
        logic [E_W:0]        nf, nr;
        logic [G_W-1:0]      first;
        logic [K_W-1:0]      ktop;
        logic                s32;
        logic [1:0][5:0]     grps;
        logic [1:0][6:0]     units;
        logic [1:0][5:0]     pad;
        logic [1:0][15:0]    pages;
        logic [5:0]          exp_i, exp_o, exp_d;
        logic [20:0]         ring;
        logic [HM_W-1:0]     rwords, rdown;
        logic [1:0][NQ-1:0]  qmask;
        logic [1:0][NS-1:0]  smask;
        logic [1:0]          lead;
        logic [1:0]          ahead;
        logic [NQ-1:0][XB_W-1:0] qa;
        logic [NS-1:0][XB_W-1:0] sa;
    } const_t;
    typedef struct packed {
        logic [7:0]          tag;
        logic [5:0]          w_cnt;
        logic [15:0]         w_val;
        add_t                add;
        logic                set;
        logic                bad;               // asks for something that this engine does not have
        const_t              c;
    } conrec_t;
    // a place for one word in a collector of a memory port, and what goes there
    typedef struct packed {
        logic                last;              // last word of the token
        logic                single;            // one quarter, else four
        logic                other;             // the other die
        logic                half;
        logic [3:0]          port;
        logic [24:0]         word;
        logic [1:0]          quarter;           // the first one
        logic [3:0]          place;
    } grant_t;
    typedef struct packed {                     // event that a record waits for a link
        logic                copy;
        logic [7:0]          tag;
        logic [3:0]          channel;
        logic [9:0]          layer;
        logic [15:0]         step;
    } lev_t;
    // numbers of the bits of register ERRORS
    localparam int ER_KIND = 0, ER_REC = 1, ER_CHO = 2, ER_EVENT = 3, ER_CONST = 4, ER_REFUSED = 5, ER_COPY = 6, ER_ACK = 7, ER_REG = 8, ER_BAD = 9, ER_ORDER = 10, ER_CUT = 11;
    localparam int N_ERR = 12;
endpackage
`default_nettype wire
