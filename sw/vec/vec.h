// vec.h: what a program of the vector tile sees (docs/design/soc.md section 10, docs/design/vec_tile.md), and the small library of the programs.
#pragma once
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef int i32;
#define INLINE static inline __attribute__((always_inline))
#define APART __attribute__((noinline))

// ---------------------------------------------------------------- registers of the cluster, 32-bit accesses only
#define R(a) (*(volatile u32 *)(0x100000u + (a)))
#define MOVE(i) R(0x00 + 4 * (i))                       // the write of word 7 starts a move
#define NORM(i) R(0x40 + 4 * (i))                       // the write of word 8 starts a norm
#define EVENT(i) R(0x80 + 4 * (i))                      // the write of word 15 sends an event
#define MOVES R(0xC0)                                   // how many are not finished; a start with four open ones waits by itself
#define NORMS R(0xC4)
#define EVENTS R(0xC8)
#define END R(0xCC)
#define SHAPE R(0xD0)
#define CYCLES R(0xD4)
#define FAIL R(0xD8)
#define RECORD(i) R(0x100 + 4 * (i))
#define ROUTE(i) R(0x140 + 4 * (i))                     // the write of word 1 starts the router
#define ROUTES R(0x148)
#define SUM(i) R(0x150 + 4 * (i))                       // the write of word 2 starts the sum unit; a start waits until the one before is done
#define SUMS R(0x15C)
#define TABLE(half, i) R(((half) ? 0x800 : 0x400) + 4 * (i))

enum { LOAD, STORE, ACT, CHO };                         // directions of a move
enum { OWN, OTHER, BOTH };                              // dies

typedef struct { u32 x, y, die, unit, half_lg, vt_lg, die_lg, req_lg, both, adder; } shape_t;
typedef struct { u32 half, v; } group_t;                // four lines v .. v+3 of a half
typedef struct { u32 live, tau, pos, base, cap; } req_t;

typedef struct {                                        // everything about the running record; written at the start of every program
    shape_t z;
    u32 set, sets, part, parts, flags;                  // which tokens
    u32 i, n;                                           // walk over the groups
    const u32 *par;                                     // parameter block in the RAM
    u32 at[6];                                          // places of the record
    u32 heap;                                           // next free byte of the RAM
    u32 num_at, num_buf;                                // word of the token numbers that lies in the RAM
} run_t;
extern run_t g;

void start(void);                                       // reads the record, loads the parameter block
u32 next_group(group_t *q);                             // 0: no more
u32 groups_left(void);
u32 take(u32 bytes);                                    // room in the RAM, begins at a multiple of 256 bytes
void fail(void) __attribute__((noreturn));
void request(u32 half, u32 v, u32 q, req_t *r);
u32 number_of(u32 numbers, u32 T);                      // number of token T

INLINE u32 token(u32 half, u32 v) { return (v >> 2 << g.z.half_lg | half) << 2 | (v & 3); }
INLINE u32 up(u32 v, u32 to) { return (v + to - 1) & -to; }

// a move: addresses in units of 64 bytes, sizes in words of 256 bytes. Steps in units.
INLINE void move(u32 dir, u32 where, u32 half, u32 addr, u32 words, u32 lines, u32 stride, u32 ram, u32 rstep) {
    MOVE(0) = 2 | dir << 4 | where << 6;
    MOVE(4) = addr | half << 31;
    MOVE(5) = (words - 1) | (lines - 1) << 16;
    MOVE(6) = stride;
    MOVE(7) = ram >> 6 | rstep >> 6 << 16;
}
INLINE void moves_done(void) { while (MOVES) ; }
INLINE void norms_done(void) { while (NORMS) ; }

// a norm of one or more vectors of BF16 numbers. ram places in bytes
enum { F_E4M3 = 1u << 30, F_FP4 = 1u << 29, F_SAME = 1u << 16 };
INLINE void norm(u32 fmt, u32 deps, u32 gain, u32 src, u32 numbers, u32 vecs, u32 dst8, u32 dst4, u32 plain, u32 rope, u32 pos, i32 exp) {
    const u32 b = (numbers >> 3) - 1;
    NORM(0) = 1;
    NORM(4) = deps | fmt | (gain >> 4 & 0xFFF) << 17 | pos << 31;
    NORM(5) = pos >> 1 | rope << 19 | plain << 20 | 1u << 21 | (vecs - 1) << 22 | b << 30;
    NORM(6) = b >> 2 | (gain >> 16 & 1) << 19 | ((u32)exp & 63) << 20;
    NORM(7) = src >> 6 | dst8 >> 6 << 16;
    NORM(8) = dst4 >> 6;
}

// lines of a region as tiles have made them: line v, piece i at base + v tstep + i lstep, outs numbers of 16 bits each
typedef struct { u32 pieces, outs, tstep, lstep; } lay_t;
typedef struct { u32 buf, raw, pitch; } fetch_t;        // the numbers of token k lie side by side from buf + k pitch on
void fetch_room(fetch_t *f, const lay_t *l);
void fetch(const fetch_t *f, const lay_t *l, u32 half, u32 base, u32 v, u32 live);      // starts and finishes; live: bit k = token k counts
u32 line_room(u32 bytes, u32 step);                     // bytes of a line in the RAM so that four of them go out in one move
void store_lines(u32 half, u32 base, u32 v, u32 step, u32 buf, u32 room, u32 n);
void clear(u32 a, u32 bytes);
void copy(u32 to, u32 from, u32 bytes);
void load(u32 half, u32 addr, u32 ram, u32 bytes);      // whole words from addr on
