MEMORY { ROM (rx) : ORIGIN = 0x02000000, LENGTH = 4092 }
ENTRY(_start)
SECTIONS
{
    .text : { KEEP(*(.text.start)) *(.text*) *(.rodata*) *(.srodata*) } > ROM
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
    .bad : { *(.data*) *(.sdata*) *(.bss*) *(.sbss*) *(COMMON) } > ROM
    ASSERT(SIZEOF(.bad) == 0, "the ROM has no variables")
}
