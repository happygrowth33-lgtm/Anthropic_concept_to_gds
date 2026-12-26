// head.inc: head of an image (image_t in sw/hbf/hbf.h): magic, bytes and CRC are filled in by the build script, version, first instruction; vectors at 0x100
    .section .head, "a"
    .word 0x57464248
    .word 0
    .word IMAGE_VERSION
    .word _start
    .section .text.start, "ax"
    .balign 256
    .option norvc
