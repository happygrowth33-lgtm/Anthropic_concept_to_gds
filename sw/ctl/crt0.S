// crt0.S: vectors, head of the image, first instructions of the program.
    .section .vectors, "ax"
    .option push
    .option norvc
    .globl vectors
vectors:                        // number = cause; what has no handler of its own goes to `trap`
    j trap_entry                // 0: exceptions
    j trap_entry
    j trap_entry
    j irq_soft                  // 3
    .rept 3
    j trap_entry
    .endr
    j irq_timer                 // 7
    .rept 3
    j trap_entry
    .endr
    j irq_uart                  // 11
    .rept 4
    j trap_entry
    .endr
    j trap_entry                // 16 + 0: only used to wake up from wfi
    j trap_entry
    j irq_link                  // 16 + 2, 3: flash links
    j irq_link
    j irq_pins                  // 16 + 4, 5: READY has fallen, heat
    j irq_pins
    j irq_dma                   // 16 + 6
    j irq_event                 // 16 + 7
    j irq_count                 // 16 + 8
    j irq_pkt                   // 16 + 9
    .rept 5
    j trap_entry
    .endr
    j nmi_entry                 // 31: watchdog; it leaves mcause and mepc alone and has registers of its own
    .option pop

    .section .head, "a"         // image_t of hal.h, the build script fills in length and sum
    .word 0x4C54434F, 0, 0, _start, VERSION, 0, 0, 0

    .section .text.start, "ax"
    .globl _start
_start:
    csrw mie, zero
    la sp, stack_top
    la t0, vectors
    csrw mtvec, t0
    csrsi 0x744, 8              // mnstatus.NMIE, see docs/design/ctl.md
    la t0, bss_start
    la t1, bss_end
1:  bgeu t0, t1, 2f
    sw zero, 0(t0)
    addi t0, t0, 4
    j 1b
2:  li a0, 0
    call main
nmi_entry:
    li t0, 0x03000018           // WD_STATE: the call has to end before it is allowed again below, or it would come again at once
    li t1, 1
    sw t1, 0(t0)
    lw t1, 0(t0)
    li a0, 0x8000001F
    csrr a1, 0x741              // mnepc
    li a2, 0
    j 3f
    // node_load: a0 address -> a0 the word, a1 how often no answer came: 0, 1, or 2 = there is no word. The only load whose fault does not stop the program.
    .globl node_load
node_load:
    li a1, 0
    .option push
    .option norvc
node_try:
    lw a0, 0(a0)                // with a fault a0 keeps the address
    .option pop
    ret
node_none:
    li a0, 0
    ret
trap_entry:                     // nothing returns from here, but a load of a register of a node: the reason is kept in the box and the program begins again with its main loop
    csrr t0, mepc
    la t1, node_try
    bne t0, t1, 1f
    csrr t0, mcause
    li t1, 5
    bne t0, t1, 1f
    li t0, 0x200000E4           // PKT_ERR: this one is not for its interrupt
    li t1, 1 << 5
    sw t1, 0(t0)
    lw t1, 0(t0)                // the line has fallen before the way back
    addi a1, a1, 1
    li t0, 2
    bltu a1, t0, 2f             // once more
    la t0, node_none
    csrw mepc, t0
2:  mret
1:  csrr a0, mcause
    csrr a1, mepc
    csrr a2, mtval
3:  la sp, stack_top
    csrw mie, zero
    csrci mstatus, 8
    csrsi 0x744, 8
    call trap
    li a0, 1
    call main
