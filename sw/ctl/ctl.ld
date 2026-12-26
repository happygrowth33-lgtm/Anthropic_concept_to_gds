/* Program in RAM: vectors, head of the image, code, constants, variables. The last KiB belongs to the box (box.h) and is never part of the image.
   Code lies in the lower banks of 32 KiB, variables and stack in the upper ones, so that fetches and data seldom want the same bank. */
MEMORY { RAM (rwx) : ORIGIN = 0x10000000, LENGTH = 127K }
box = 0x1001FC00;
stack_top = 0x1001FC00;
ENTRY(_start)
SECTIONS
{
    .text 0x10000000 : { KEEP(*(.vectors)) KEEP(*(.head)) *(.text.hot*) *(.text*) *(.rodata*) *(.srodata*) . = ALIGN(4); } > RAM
    .data : { *(.data*) *(.sdata*) . = ALIGN(4); } > RAM
    image_end = .;
    .bss MAX(., 0x10010000) (NOLOAD) : { bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); bss_end = .; } > RAM
    /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) }
    ASSERT(bss_end + 4096 <= stack_top, "no room for the stack")
}
