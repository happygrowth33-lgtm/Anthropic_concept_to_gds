// img_hang: a whole image, its check sum is right, but it does nothing: the old one has to come back
#include "head.inc"
vectors:
    .rept 32
    j .
    .endr
    .globl _start
_start:
    li t0, 0x30000068               // "I run"
    li t1, 0x77
    sw t1, 0(t0)
    li t0, 0x03000010               // a watchdog of its own, short, as a real program has one
    li t1, 5000
    sw t1, 0(t0)
1:  j 1b
