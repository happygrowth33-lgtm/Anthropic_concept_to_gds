// box.h: how the host, a debugger or a bench talks to the program: the last KiB of the RAM, 0x1001_FC00. The program never clears it.
// Command: write arg[], then cmd. The program sets cmd to 0 when it takes the command, and `result` and `done` when it has finished.
// If `autorun` holds BOX_AUTO when the program starts, it takes the command that stands in cmd at once.
#pragma once
#include "hal.h"
#define BOX_MAGIC 0x31584F42u                   // "BOX1"
#define BOX_AUTO 0x4F545541u                    // "AUTO"
enum { B_START, B_IDLE, B_PLAYS, B_LOADS, B_FAILED };
enum { CMD_NONE, CMD_PLAY, CMD_LOAD, CMD_FLASH_UP, CMD_WANT, CMD_RAW, CMD_RESET };
//  CMD_PLAY      arg 0 address of the table (window), 1 WINDOW for it, 2 steps (0: until `stop`), 3 [0] flash care on
//  CMD_LOAD      arg 0 address of the list of copies (window), 1 WINDOW for it, 2 how many
//  CMD_FLASH_UP  arg 0 mask of stacks: start the base dies and their links. PLAY, LOAD and RAW are refused (E_FLASH, channel, state of its link) before that.
//                Refused itself (E_FLASH, ~0, OPEN) after a step that did not end: readers wait for words of the old links, and only the reset of the whole die ends that
//  CMD_WANT      arg 0 channel, 1 block of the plane: rewrite it, as if the flash had asked for it
//  CMD_RAW       arg 0 address, 1 WINDOW, 2 how many: send packets as they stand there (format of the lists of a table)
enum { E_NONE, E_TABLE, E_PLACES, E_STEP, E_BAD_STEP, E_DMA, E_FLASH, E_TRAP, E_WATCHDOG, E_PKT, E_TILE, E_CMD, E_TOKENS };
typedef struct {
    u32 what;                                   // E_*
    u32 where;                                  // node (address of its register), channel or program counter; LINK_FAULT(channel): a lost link. Then value is, with E_FLASH, how many
                                                // tries it took to bring it back, with E_DMA the first page of a superblock that was given up because the link went away too often
    u32 value;
    u32 step;
} fault_t;
typedef struct {
    u32 magic, version;
    u32 autorun;
    u32 cmd, arg[4];
    u32 state;                                  // B_*
    u32 done;                                   // commands finished
    u32 result;                                 // of the last one: 0 good, else E_*
    u32 stop;                                   // the host writes 1: stop at the end of this step
    // play
    u32 step;                                   // number of the step for the patches: every step that was played counts, repeated ones too
    u32 good, repeated;                         // steps finished; played again
    u32 records, waits;                         // records sent; times a record had to wait for places
    u32 step_cycles, step_worst;                // last step, longest step, in cycles of the controller
    u32 late;                                   // cycles from the end of the last step until the first record of this one was begun
    u32 tokens;                                 // tokens confirmed
    // flash
    u32 lost;                                   // pages that could not be read, all sources
    u32 wishes, blocks, pages, redone, windows; // wishes for a rewrite, superblocks done, pages written, planes done again, windows opened
    u32 behind;                                 // superblocks that wait
    u32 hot, drops;                             // heat interrupts, READY has fallen
    u32 barks;                                  // the watchdog had to call the program
    u32 n_faults;
    fault_t fault[16];                          // the last 16, number n at n mod 16
    u32 lost_page[16];                          // {channel 27+5, page and lane 0+24} of the last 16 pages lost: the host writes their blocks again
    u32 doubts;                                 // pages that did not come while their block was written again: no loss if the repeated step has them
    u32 links, link_tries;                      // lost links that were brought back; tries for it, also those in vain
    u32 asked_again;                            // registers of nodes that did not answer at the first time
    u32 orders;                                 // OPEN: a step runs or was broken off, so readers of the flash may wait for words. Kept over a restart of the program
} box_t;
extern volatile box_t box;
