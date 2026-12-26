/* The image is read like a ROM and may stand in either memory: both appear at the same address. Data and stack stand in the third one. */
ENTRY(_start)
SECTIONS
{
    .image 0x10000000 : { KEEP(*(.head)) *(.text.start) *(.text*) *(.rodata*) *(.srodata*) . = ALIGN(4); }
    _data_from = LOADADDR(.data);
    .log 0x10000000 + BANK (NOLOAD) : { *(.log) }
    .data : AT(LOADADDR(.image) + SIZEOF(.image)) { _data = .; *(.data*) *(.sdata*) . = ALIGN(4); _data_end = .; }
    .bss (NOLOAD) : { _bss = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); _bss_end = .; }
    _stack = 0x10000000 + 2 * BANK;
    ASSERT(_bss_end + 512 <= _stack, "no place for the stack")
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
}
