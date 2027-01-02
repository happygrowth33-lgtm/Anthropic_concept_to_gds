# Entry points: 0x400 for each program. A program begins with registers that nobody has set and ends with the write to END.
.macro entry name
    .section .entry.\name, "ax", @progbits
    .globl vec_\name
vec_\name:
    lui     sp, 0x20                # top of the RAM
    call    prog_\name
    lui     a5, 0x100
    sw      zero, 0xCC(a5)          # END: the hardware waits for what is still on its way, then the ADD goes out
1:  j       1b
.endm
    entry embed
    entry forward
    entry rope
    entry relay
    entry choose
    entry sample
