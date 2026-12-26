// rom.S: start of the ROM of the base die. The core begins at 0x80; before it stand the vectors, which count until the image sets its own.
// Nothing but registers is used until the RAM for data has been tested.
#include "asm.h"
    .section .text.start, "ax"
    .option push
    .option norvc
    .globl rom_vectors
rom_vectors:
    .rept 31
    j rom_trap
    .endr
    j rom_nmi
    .option pop
    .globl _start
_start:
    la t0, rom_vectors
    csrw mtvec, t0
    csrsi 0x744, 8              // mnstatus.NMIE: until this is set the core takes no interrupt at all
    li s0, MCU_BASE
    lui t1, 0x03000
    lw t1, 4(t1)                // SYS_CONF: size of the RAM
    srli t1, t1, 8
    li t2, 1
    sll t2, t2, t1              // bytes: image and data
    lui s1, 0x10000
    add sp, s1, t2              // end of the data
    srli t2, t2, 1
    add s1, s1, t2              // begin of the data
    lw t3, 0x64(s0)             // why the core starts: after a restart the log stays as it is
    andi t3, t3, 12
    bnez t3, 9f

    // March C-: up w0, up r0 w1, up r1 w0, down r0 w1, down r1 w0, r0. With the address in the place of 1, so a wrong decoder is found, too.
    mv a0, s1
1:  sw zero, 0(a0)
    addi a0, a0, 4
    bltu a0, sp, 1b
    mv a0, s1
2:  lw a1, 0(a0)
    bnez a1, 8f
    not a2, a0
    sw a2, 0(a0)
    addi a0, a0, 4
    bltu a0, sp, 2b
    mv a0, s1
3:  lw a1, 0(a0)
    not a2, a0
    bne a1, a2, 8f
    sw zero, 0(a0)
    addi a0, a0, 4
    bltu a0, sp, 3b
4:  addi a0, a0, -4
    lw a1, 0(a0)
    bnez a1, 8f
    sw a0, 0(a0)
    bltu s1, a0, 4b
    mv a0, sp
5:  addi a0, a0, -4
    lw a1, 0(a0)
    bne a1, a0, 8f
    sw zero, 0(a0)
    bltu s1, a0, 5b
    mv a0, s1
6:  lw a1, 0(a0)
    bnez a1, 8f
    addi a0, a0, 4
    bltu a0, sp, 6b
    j 9f
8:  li a1, 0xE1                 // the RAM is bad: say so and do nothing else. The die goes on without its processor
    sw a0, 0x170(s0)            // W_TRAP: the address
    sw a1, 0x68(s0)
    li a2, 0x600D
    lui a3, 0x03000
7:  sw a2, 0x14(a3)             // the watchdog would only start the same again
    j 7b
9:  j rom_main

rom_trap:
    csrr a0, mcause
    csrr a1, mepc
    j rom_fault
rom_nmi:
    li a0, 0x8000001F
    csrr a1, 0x741              // mnepc
    j rom_fault
    .globl rom_jump
rom_jump:                       // a0: first instruction of the image; nothing of the ROM is needed any more
    fence.i
    jr a0
