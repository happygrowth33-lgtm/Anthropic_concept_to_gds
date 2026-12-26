// img_late: an image that says that it works and hangs afterwards
#include "head.inc"
vectors:
    .rept 32
    j .
    .endr
    .globl _start
_start:
    li t0, 0x30000000
    li t1, 0x600D
    sw t1, 0x6C(t0)                 // CONFIRM
    li t1, 0x99
    sw t1, 0x68(t0)
1:  j 1b
