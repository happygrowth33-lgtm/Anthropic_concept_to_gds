// wild.inc: a program that has gone wild, in the smallest form: random reads and writes over the whole address space, most of them at the registers of
// the 16 channels and of hbf_mcu_mid. Faults are skipped. WILD_FEED = 1: it feeds the watchdog by chance often enough, so nobody stops it.
    .option push
    .option norvc
wild_begin:
    csrw mie, x0
    li t0, 0x0204BFF8               // another seed after every start: the time goes on
    lw s0, 0(t0)
    li t0, 0x9E3779B9
    xor s0, s0, t0
wild_loop:
    slli t0, s0, 13                 // xorshift32
    xor s0, s0, t0
    srli t0, s0, 17
    xor s0, s0, t0
    slli t0, s0, 5
    xor s0, s0, t0
#if WILD_FEED
    li t0, 0x03000014
    li t1, 0x600D
    sw t1, 0(t0)
    sw x0, -4(t0)                   // and it switches the watchdog off
#endif
    srli t2, s0, 11                 // address
    andi t0, s0, 7
    li t1, 4
    bltu t0, t1, 1f                 // 4 of 8: a channel
    li t1, 6
    bltu t0, t1, 2f                 // 2 of 8: own registers
    beq t0, t1, 3f                  // 1 of 8: anywhere
    li t1, 0x1FFC                   // 1 of 8: system registers, serial line
    and t2, t2, t1
    li t1, 0x03000000
    or t2, t2, t1
    li t1, 0x0300000C               // not RESTART, this would be only a short cut
    beq t2, t1, wild_loop
    j 4f
1:  slli t2, t2, 2
    li t1, 0x003FFFFC
    and t2, t2, t1
    li t1, 0x30400000
    or t2, t2, t1
    j 4f
2:  andi t2, t2, 0x7FC
    li t1, 0x30000000
    or t2, t2, t1
    j 4f
3:  slli t2, s0, 1
    andi t2, t2, -4
4:  srli t0, s0, 8
    andi t0, t0, 7
    slli t3, s0, 7
    xor t3, t3, s0                  // data
    li t1, 3
    bltu t0, t1, 5f                 // 3 of 8: read
    li t1, 7
    beq t0, t1, 6f                  // 1 of 8: a byte
    sw t3, 0(t2)                    // 4 of 8: write
    j wild_loop
5:  lw t3, 0(t2)
    j wild_loop
6:  sb t3, 1(t2)
    j wild_loop
wild_trap:                          // the instruction that has failed is left out
    csrr t4, mepc
    addi t4, t4, 4
    csrw mepc, t4
    mret
    .option pop
