// rom_busy: reads the registers of all channels as fast as it can, so that the host meets it as often as possible
    .section .text.start, "ax"
    .option norvc
    .globl _start
vectors:
    .rept 32
    j .
    .endr
_start:
    li t0, 0x03000010               // no watchdog
    sw x0, 0(t0)
    li s2, 0x30800000               // end of the channels
1:  li s0, 0x30400300               // 0x300: identity, a register without any effect
    li s1, 0x40000
2:  lw t1, 0(s0)
    add s0, s0, s1
    bltu s0, s2, 2b
    j 1b
