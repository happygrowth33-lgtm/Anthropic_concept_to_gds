# Program of the bench: carries out a list in the RAM of the cluster. Word 8 of the record (bits 256 and up, inside args) is the byte address of the list, every entry has three words:
#   0  -        -        end
#   1  address  value    write a word
#   2  address  -        wait until the word is 0
#   3  address  place    copy a word to a place in the RAM
#   4  address  -        read the word again and again, for ever
#   5  address  value    write half a word
#   6  -        -        an instruction that does not exist
#   7  address  value    wait until the word is no longer smaller than value
# Position independent, nothing is linked.
    .text
    lui   t0, 0x100
    lw    a0, 0x120(t0)
1:  lw    a1, 0(a0)
    lw    a2, 4(a0)
    lw    a3, 8(a0)
    addi  a0, a0, 12
    beqz  a1, 9f
    addi  a1, a1, -1
    beqz  a1, 2f
    addi  a1, a1, -1
    beqz  a1, 3f
    addi  a1, a1, -1
    beqz  a1, 4f
    addi  a1, a1, -1
    beqz  a1, 5f
    addi  a1, a1, -1
    beqz  a1, 6f
    addi  a1, a1, -1
    beqz  a1, 7f
8:  lw    a4, 0(a2)
    bltu  a4, a3, 8b
    j     1b
2:  sw    a3, 0(a2)
    j     1b
3:  lw    a4, 0(a2)
    bnez  a4, 3b
    j     1b
4:  lw    a4, 0(a2)
    sw    a4, 0(a3)
    j     1b
5:  lw    a4, 0(a2)
    j     5b
6:  sh    a3, 0(a2)
    j     1b
7:  .word 0
9:  sw    zero, 0xCC(t0)
    j     .
