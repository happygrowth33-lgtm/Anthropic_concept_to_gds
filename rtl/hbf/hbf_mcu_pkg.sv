// hbf_mcu_pkg: frames of the serial wires between the processor of the base die and the 16 channels, and the places of its registers.
//
// One wire goes down to every channel, one comes up; both rest at 0. Lowest bit first.
//   down, one bit per cycle of the reference clock:   1, write, address [17:2], and for a write 32 bits of data
//   up, every bit 2**UP_LG cycles long:               1, kind [1:0], and for an answer: error, and for the answer to a read 32 bits of data
// The channel answers every frame with exactly one. It sends the level of its interrupt by itself, but only once the first frame has come down:
// as long as the processor is silent, both wires rest and the channel works as if there were none.
package hbf_mcu_pkg;
    localparam int AD_W = 16;                               // word address in the registers of a channel: 256 KiB
    localparam logic [1:0] K_DONE = 2'd0,                   // answer without data
                           K_DATA = 2'd1,                   // answer with data
                           K_IRQ0 = 2'd2, K_IRQ1 = 2'd3;    // the interrupt of the channel fell, rose

    // registers that the host sees: always-on registers of any channel (configuration space of the sideband), 0x280 to 0x2FF
    localparam logic [4:0] H_CTL  = 5'd0,                   // 0x280 RW [0] run, [1] use the ROM only; write [2]: start again. 0 after a reset if STRAP[0] = 0
                           H_STS  = 5'd1,                   // 0x284 R  state, see hbf_mcu_mid
                           H_CMD  = 5'd2,                   // 0x288 RW command to the program; writing it rings
                           H_ARG  = 5'd3,                   // 0x28C RW its argument, to be written before
                           H_ANS  = 5'd4,                   // 0x290 R  [31] the command is still under way, [15:0] answer; 0: no program is there
                           H_DATA = 5'd5,                   // 0x294 R  data of the answer
                           H_FWS  = 5'd6,                   // 0x298 W  starts a download: number of bytes
                           H_FWD  = 5'd7,                   // 0x29C W  the next word of the image
                           H_FWC  = 5'd8,                   // 0x2A0 W  check it, and take it over if it is good
                           H_FWR  = 5'd9,                   // 0x2A4 R  result, see hbf_mcu_fw
                           H_TEL  = 5'd16;                  // 0x2C0 to 0x2FC R: 16 words that the program writes
endpackage
