// rom.S: start of the boot ROM. The core begins at 0x80; before it stand the vectors, which only count until the program sets its own.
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
    li sp, 0x10000000 + RAM_BYTES
    la t0, rom_vectors
    csrw mtvec, t0
    csrsi 0x744, 8              // mnstatus.NMIE: until this is set the core takes no interrupt at all
    j rom_main
rom_trap:
    csrr a0, mcause
    csrr a1, mepc
    csrr a2, mtval
    j rom_fault
rom_nmi:
    li a0, 0x8000001F
    csrr a1, 0x741              // mnepc
    li a2, 0
    j rom_fault
    .globl rom_jump
rom_jump:                       // a0: first instruction of the program; nothing of the ROM is needed any more
    fence.i
    jr a0
