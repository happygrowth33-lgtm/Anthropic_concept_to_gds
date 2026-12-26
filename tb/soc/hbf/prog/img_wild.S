// img_wild: an image that has gone wild and feeds the watchdog, so nothing but the host ends it
#define WILD_FEED 1
#include "head.inc"
vectors:
    .rept 32
    j wild_trap
    .endr
    .globl _start
_start:
    la t0, vectors
    csrw mtvec, t0
    li t0, 0x30000068
    li t1, 0x66
    sw t1, 0(t0)
#include "wild.inc"
