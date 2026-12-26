// ctl.h: what the parts of the program know of each other.
#pragma once
#include "box.h"
#define NCH 32

// table of a step, soc.md section 8. Head of 128 bytes, then `entries` records of 128 bytes; lists of raw packets stand behind them.
#define TABLE_MAGIC 0x314C4254u                 // "TBL1"
typedef struct {
    u32 magic, entries;
    u32 end;                                    // {adds per step 16+16, counter 0+6}: when the counter of this node has grown by this, the step is over
    u32 quiet;                                  // the same for "the flash has nothing left to read": the window opens; 0: never
    u32 window;                                 // cycles of the strips from there until the next step reads the flash, at least; the window stays open so long
    u32 lead;                                   // cycles from the first record of a step to its first read of the flash, at least
    u32 setup, setup_n;                         // raw packets before the first step: index of the first in units of 128 bytes, number
    u32 skip, skip_n;                           // raw packets that bring all counters forward by one step; needed if `flip` is patched, see play.c
    u32 share;                                  // DMA: part of the read places beside the stream
    u32 care;                                   // first word of the buffers of the flash care in every port, CARE_WORDS long, inside WINDOW's 2 GiB
    u32 errors;                                 // counter to which the nodes add when they meet an error (soc.md, +0x10C); 0: none
    u32 tokens;                                 // {tokens per request 16+5, words of events of type 2 per step 0+12}; 0: the program does not follow lengths
    u32 numbers;                                // address in the window: token numbers of the next step, 32 bits each, place T
    u32 requests;                               // address in the window: request tables of both halves at the start, 2 x 64 x 16 bytes
    u32 rest[16];
} table_t;
#define RAW(a, i) R32((a) + 4 * (i))            // raw packet: w0 to w15 data, w16 {kind 28+4, addr 0+25}, w17 {far 31, ym 10+17, xm 0+10}, w18, w19 extra

// main.c
void fail(u32 what, u32 where, u32 value);      // remembers a fault in the box
void feed(void);
u32 now(void);                                  // cycles, 32 bits
// text.c
void say(const char *s);
void say_hex(const char *s, u32 v);
// play.c
u32 play(u32 table, u32 steps, u32 care);
u32 play_raw(u32 at, u32 n);
void play_count_irq(void);
void play_event(u32 w0);                        // an event stands in RX
extern volatile u32 step_bad;                   // what was wrong with the running step; it is played again
// dma.c
extern volatile u32 dma_ok;
void dma_init(void);
u32 dma_give(u32 channels, u32 page, u32 word, u32 count, u32 flags, u32 tag);          // -> channels that had no room
static inline u32 page_word(u32 linear) { return linear >> 2 | (linear & 3) << 22; }    // linear number of a page -> form of DMA_PAGE and of a list
u32 hbm_at(u32 port, u32 word);                 // address in the window of a word of a port
// care.c
#ifndef BLOCK_PAGES
#define BLOCK_PAGES 1024                        // pages of a block of one plane; a bench may take less
#endif
#define CHUNK 8                                 // pages of a block that move together
#define CHUNK_WORDS (CHUNK * 128 * 16)          // in every port: two buffers of these, then 32 words for a list to read and 32 for one to write
#define CARE_WORDS (2 * CHUNK_WORDS + 64)
extern volatile u32 care_hot;
void care_start(u32 word, u32 share);
void care_stop(void);
void care_want(u32 channel, u32 block);
void care_done(u32 channel, u32 tag, u32 err);
void care_error(u32 channel, u32 page, u32 code);
void care_blind(u32 channel);
u32 care_moves(u32 channel, u32 block);
u32 care_zones(u32 channel);
void care_poll(void);                           // at the start of every step
// load.c
u32 load(u32 at, u32 n);
void load_done(u32 channel, u32 tag, u32 err);
void load_error(u32 channel, u32 page, u32 code);
// flash.c
u32 flash_up(u32 stacks);
void flash_poll(void);                          // wishes and lost pages that the links have counted
void flash_lost(u32 channel, u32 page, u32 code);
void flash_miss(u32 channel, u32 page, u32 code);       // a page of the stream came without its data
void flash_good(void);                          // a step went well: what was in doubt is not lost
u32 flash_reg(u32 channel, u32 write, u32 addr, u32 value, u32 *out);
// console.c
void console(void);
