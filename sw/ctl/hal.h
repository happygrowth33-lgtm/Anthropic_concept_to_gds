// hal.h: the controller as the program sees it; the same numbers stand in docs/design/ctl.md. No library is used anywhere in this folder.
// The core is Ibex with RV32MFast, BranchTargetALU = 0 and WritebackStage = 0, set in rtl/soc/ctl_core.sv for both dies: a product takes 3 cycles, a load, a store and a taken
// branch one more than with the longer pipeline. BranchTargetALU = 0 never together with WritebackStage = 1: a branch behind an open load or store would jump too early.
#pragma once
typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long long u64;
typedef int i32;

#define R32(a) (*(volatile u32 *)(a))
#define ROM_BASE 0x02000000u
#define TIMER 0x02040000u
#define SYS 0x03000000u
#define UART 0x03001000u
#define RAM_BASE 0x10000000u
#define PKT 0x20000000u
#define COUNTERS 0x23000000u
#define BUS 0x30000000u                         // register bus: slot << 20
#define WINDOW 0x80000000u                      // 2 GiB of HBM, which ones says PKT_WINDOW

// timer
#define SOFT_IRQ R32(TIMER)
#define TIMECMP_LO R32(TIMER + 0x4000)
#define TIMECMP_HI R32(TIMER + 0x4004)
#define TIME_LO R32(TIMER + 0xBFF8)
#define TIME_HI R32(TIMER + 0xBFFC)

// system
#define SYS_ID R32(SYS + 0x00)
#define SYS_CONF R32(SYS + 0x04)
#define SYS_SCRATCH R32(SYS + 0x08)
#define SYS_RESTART R32(SYS + 0x0C)
#define WD_LIMIT R32(SYS + 0x10)
#define WD_FEED R32(SYS + 0x14)
#define WD_STATE R32(SYS + 0x18)
#define SYS_IRQ R32(SYS + 0x1C)
#define PIN_OUT(s) R32(SYS + 0x40 + 0x10 * (s))
#define PIN_IN(s) R32(SYS + 0x44 + 0x10 * (s))
#define PIN_HEAT(s) R32(SYS + 0x48 + 0x10 * (s))
#define WD_KEY 0x600Du

// serial line
#define UART_DATA R32(UART + 0x0)
#define UART_STATE R32(UART + 0x4)
#define UART_DIV R32(UART + 0x8)
#define UART_IRQ R32(UART + 0xC)

// packet interface
#define TX(i) R32(PKT + 4 * (i))
#define TX_EXTRA(i) R32(PKT + 0x40 + 4 * (i))
#define TX_XM R32(PKT + 0x48)
#define TX_YM R32(PKT + 0x4C)
#define TX_SEND R32(PKT + 0x50)
#define TX_STATE R32(PKT + 0x54)
#define RX(i) R32(PKT + 0x80 + 4 * (i))
#define RX_EXTRA(i) R32(PKT + 0xC0 + 4 * (i))
#define RX_HEAD R32(PKT + 0xC8)
#define RX_COUNT R32(PKT + 0xCC)
#define PKT_WINDOW R32(PKT + 0xD0)
#define WIN_AHEAD R32(PKT + 0xD4)
#define WIN_SYNC R32(PKT + 0xD8)
#define TX_TAKE R32(PKT + 0xDC)
#define PKT_WATCH R32(PKT + 0xE0)
#define PKT_ERR R32(PKT + 0xE4)
#define PKT_ROOMQ R32(PKT + 0xE8)
#define PLACES(x, y) R32(PKT + 0x800 + 4 * (x) + 0x40 * (y))
#define COUNTER(k) R32(COUNTERS + 4 * (k))
#define NODE(die, x, y) (0x40000000u | (u32)(die) << 29 | (u32)(x) << 25 | (u32)(y) << 20)
enum { K_REQ, K_ADD, K_ACK, K_REC, K_REG, K_HWQ, K_HRD, K_ACT, K_CHO };

// interrupt lines
enum { IRQ_SOFT = 3, IRQ_TIMER = 7, IRQ_UART = 11, IRQ_FAST = 16 };
enum { F_ROOM = 0, F_LINK = 2, F_DROP = 4, F_HEAT = 5, F_DMA = 6, F_EVENT = 7, F_COUNT = 8, F_PKT_ERR = 9 };

// registers of the DMA, slot 0 of the register bus
#define DMA(o) R32(BUS + (o))
enum { DMA_ID = 0, DMA_SIZE = 4, DMA_IRQ = 8, DMA_STATE = 0xC, DMA_SHARE = 0x10, DMA_PAGE = 0x14, DMA_WORD = 0x18, DMA_TAG = 0x1C, DMA_GO = 0x20, DMA_REFUSED = 0x24,
       DMA_BUSY = 0x28, DMA_DONE = 0x2C, DMA_ERR_PAGE = 0x30, DMA_ERR_CODE = 0x34, DMA_LOST = 0x38, DMA_WINDOW = 0x40, DMA_T_PROG = 0x50, DMA_T_ERASE = 0x54, DMA_T_READ = 0x58,
       DMA_OPEN = 0x5C, DMA_LO = 0x60, DMA_HI = 0x64, DMA_ERASES = 0x68 };
#define DMA_WRITE (1u << 24)                    // in DMA_PAGE: HBM -> flash
#define DMA_LIST (1u << 25)
#define DMA_IN_WINDOW (1u << 26)
#define DMA_CUT 14u                             // code of an error: the link went away before the page had its answer; the page and its block are not bad
// register chain of the flash link of channel c (0 to 31), offset o
#define LINK(c, o) R32(BUS + 0x100000u + ((u32)(c) << 16) + (o))

#define csr_read(n) ({ u32 v_; __asm__ volatile("csrr %0, " #n : "=r"(v_)); v_; })
#define csr_write(n, v) __asm__ volatile("csrw " #n ", %0" :: "rK"((u32)(v)))
#define csr_set(n, v) __asm__ volatile("csrs " #n ", %0" :: "rK"((u32)(v)))
#define csr_clear(n, v) __asm__ volatile("csrc " #n ", %0" :: "rK"((u32)(v)))
static inline void wfi(void) { __asm__ volatile("wfi"); }
static inline u32 irq_off(void) { u32 v; __asm__ volatile("csrrci %0, mstatus, 8" : "=r"(v)); return v & 8; }
static inline void irq_back(u32 v) { __asm__ volatile("csrs mstatus, %0" :: "r"(v)); }
static inline u32 cycles(void) { return csr_read(mcycle); }
static inline u32 rol(u32 v, u32 n) { return v << n | v >> (32 - n); }

// Head of a program image, 128 bytes behind its start (the vectors stand before it).
typedef struct {
    u32 magic;                                  // IMAGE_MAGIC
    u32 bytes;                                  // length of the image, a multiple of 4
    u32 sum;                                    // image_sum over all words of the image with this one as 0
    u32 entry;                                  // first instruction
    u32 version;
    u32 rest[3];
} image_t;
#define IMAGE_MAGIC 0x4C54434Fu
#define IMAGE_HEAD 0x80u
// Every step can be undone, so one wrong word always changes the result; several wrong words are missed once in 2**32.
static inline u32 sum_step(u32 s, u32 w) { return rol(s ^ w, 5) * 0x9E3779B1u; }
