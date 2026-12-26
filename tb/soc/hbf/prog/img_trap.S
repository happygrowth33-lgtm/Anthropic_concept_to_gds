// img_trap: a whole image whose first instruction does not exist; its trap handler neither
#include "head.inc"
    .globl _start
_start:
    .word 0
    j _start
