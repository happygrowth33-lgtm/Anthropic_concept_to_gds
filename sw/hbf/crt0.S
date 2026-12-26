// crt0.S: start of an image. Its head stands at 0 (image_t), the vectors at 0x100, 256 bytes aligned as the core wants them.
#include "asm.h"
    .section .head, "a"
    .word 0x57464248            // magic
    .word 0                     // bytes, filled in by the build script
    .word IMAGE_VERSION
    .word _start
    .section .text.start, "ax"
    .balign 256
    .option push
    .option norvc
vectors:
    .rept 31
    j trap
    .endr
    j nmi
    .option pop
    .globl _start
_start:
    la sp, _stack
    la t0, vectors
    csrw mtvec, t0
    csrsi 0x744, 8              // mnstatus.NMIE
    la a0, _data
    la a1, _data_end
    la a2, _data_from
1:  bgeu a0, a1, 2f
    lw a3, 0(a2)
    sw a3, 0(a0)
    addi a0, a0, 4
    addi a2, a2, 4
    j 1b
2:  la a0, _bss
    la a1, _bss_end
3:  bgeu a0, a1, 4f
    sw zero, 0(a0)
    addi a0, a0, 4
    j 3b
4:  j main
trap:
    csrr a0, mcause
    csrr a1, mepc
    j fault
nmi:
    li a0, 0x8000001F
    csrr a1, 0x741
    j fault
