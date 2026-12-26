// rom_hang: a program that does nothing any more, from its first instruction on
    .section .text.start, "ax"
    .option norvc
    .globl _start
vectors:
    .rept 32
    j .
    .endr
_start:
    j _start
