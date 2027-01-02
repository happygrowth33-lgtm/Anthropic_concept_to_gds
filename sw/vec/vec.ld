/* The image of the programs begins at byte 0x400 of the RAM of a cluster; every program has its entry point at a multiple of 0x400 (tools/soc/rules.py). */
ENTRY(vec_embed)
SECTIONS
{
    .embed   0x0400 : { KEEP(*(.entry.embed))   *(.text.prog_embed)   *(.text.clear .text.copy) }
    .forward 0x0800 : { KEEP(*(.entry.forward)) *(.text.start .text.request .text.next_group .text.groups_left .text.take .text.number_of .text.fail .text.sum1) }
    .rope    0x0C00 : { KEEP(*(.entry.rope))    *(.text.prog_rope) }
    .relay   0x1000 : { KEEP(*(.entry.relay))   *(.text.prog_relay) }
    .choose  0x1400 : { KEEP(*(.entry.choose))  *(.text.store_lines .text.line_room .text.load .text.gate_part .text.ratio .text.best_of .text.fetch_room) }
    .sample  0x1800 : { KEEP(*(.entry.sample))  *(.text.prog_sample) }
    .rest    0x1C00 : { *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); }
    .data    : { *(.data .data.* .sdata .sdata.*) . = ALIGN(4); }
    .bss     (NOLOAD) : { *(.bss .bss.* .sbss .sbss.* COMMON) }
    heap_start = ALIGN(256);
    /DISCARD/ : { *(.comment .note* .riscv.attributes .eh_frame*) }
}
ASSERT(SIZEOF(.data) == 0, "programs start again and again: no variable may have a start value")
