// hbf.h: the processor of the base die as its programs see it. The registers stand in the headers of rtl/hbf/hbf_mcu_mid.sv and hbf_mcu_pkg.sv, those of
// the core (timer, watchdog) in docs/design/ctl.md, those of a channel in rtl/hbf/hbf_csr_pkg.sv. No library is used in this folder.
#pragma once
typedef unsigned char u8;
typedef unsigned int u32;

#define R32(a) (*(volatile u32 *)(a))
#define ROM_BASE   0x02000000u
#define RAM_BASE   0x10000000u                  // image in use, like a ROM; the data begin behind it
#define TIMECMP_LO R32(0x02044000u)
#define TIMECMP_HI R32(0x02044004u)
#define TIME_LO    R32(0x0204BFF8u)
#define TIME_HI    R32(0x0204BFFCu)
#define SYS_CONF   R32(0x03000004u)             // [12:8] log2 of the bytes of RAM: image and data
#define WD_LIMIT   R32(0x03000010u)
#define WD_FEED    R32(0x03000014u)
#define WD_KEY     0x600Du

#define MCU 0x30000000u
#define M_ID       R32(MCU + 0x000)
#define M_PINS     R32(MCU + 0x004)
#define M_CAUSE    R32(MCU + 0x008)
#define M_ENABLE   R32(MCU + 0x00C)
#define M_RUN      R32(MCU + 0x010)
#define M_FATAL    R32(MCU + 0x014)
#define M_ON       R32(MCU + 0x020)
#define M_IRQ      R32(MCU + 0x030)
#define M_ROSE     R32(MCU + 0x034)
#define M_MASK     R32(MCU + 0x038)
#define M_MOVED    R32(MCU + 0x03C)
#define M_OWES     R32(MCU + 0x040)
#define M_BAD      R32(MCU + 0x044)
#define M_BAD_AT   R32(MCU + 0x048)
#define M_HEAT     R32(MCU + 0x050)
#define M_LIFT     R32(MCU + 0x054)
#define M_TRIP     R32(MCU + 0x058)
#define M_LIMIT    R32(MCU + 0x05C)
#define M_SILENT   R32(MCU + 0x060)
#define M_STS      R32(MCU + 0x064)
#define M_SAYS     R32(MCU + 0x068)
#define M_IMAGE    R32(MCU + 0x06C)
#define M_FW       R32(MCU + 0x070)
#define M_CTL      R32(MCU + 0x074)
#define M_SENSOR(k) R32(MCU + 0x080 + 4 * (k))
#define HOST(n)    R32(MCU + 0x100 + 4 * (n))
#define CHAN(c, a) R32(MCU + 0x400000u + ((u32)(c) << 18) + (a))
enum { CONFIRM = 0x600D, DROP = 0x0BAD, AGAIN = 0x5E7A };                       // M_IMAGE
#define HEAT(v) (0x48450000u | (v))                                             // M_LIFT, M_TRIP
enum { C_HOST = 1, C_CHAN = 2, C_MOVED = 4, C_HEAT = 8, C_FW = 16, C_BAD = 32 };     // M_CAUSE; line k of the core = bit k
enum { H_CTL, H_STS, H_CMD, H_ARG, H_ANS, H_DATA, H_FWS, H_FWD, H_FWC, H_FWR, H_TEL = 16 };

// registers of a channel (hbf_csr_pkg)
enum { A_VID = 0x300, A_GEO = 0x304, A_STAT = 0x350, A_TEMP = 0x354, A_BLOCKS = 0x364, A_SPARE = 0x368, A_ISTAT = 0x370, A_NERR = 0x380, A_NLINK = 0x384,
       A_NLOST = 0x38C, A_SCRATCH = 0x3F8 };

// what a program says about itself (M_SAYS, H_STS[23:16])
enum { SAY_ROM = 0x01, SAY_SUM = 0x02, SAY_IMAGE = 0x10, SAY_READY = 0x11, SAY_RAM_BAD = 0xE1, SAY_TRAP = 0xE2 };

// commands of the host (H_CMD[7:0]); the answer goes to H_ANS, a word of data to H_DATA
enum { CMD_PING = 1,                            // -> version of the program
       CMD_PEEK = 2,                            // H_ARG = address in the register bus -> the word
       CMD_POKE = 3,                            // H_CMD[31:8] = address, H_ARG = word. A channel needs H_CTL[3]
       CMD_TEST = 4,                            // H_ARG = tests (T_*), 0: all that change nothing -> those that failed
       CMD_LOG = 5,                             // H_ARG = word of the log, 4 per entry -> the word; H_ARG = ~0: number of entries written so far
       CMD_LIMITS = 6 };                        // H_CMD[15:8] = CATTRIP from, [23:16] = alarm from, 0.5 C per step
enum { ANS_OK = 0x0001, ANS_UNKNOWN = 0x8001, ANS_FAILED = 0x8002 };
enum { T_ROM = 1, T_IMAGE = 2, T_CHANNELS = 4, T_SENSORS = 8, T_SCRATCH = 16 };

// words for the host, H_TEL + n
enum { W_VERSION, W_BEATS, W_RUN, W_HEAT, W_IRQ, W_DUE, W_BAD, W_LOG, W_SHARE, W_TEST, W_ERRORS, W_LOST, W_TRAP, W_TRAP_PC, W_LINKS, W_SPARE };

typedef struct { u32 magic, bytes, version, entry; } image_t;                   // the last word of an image is the CRC-32 of all before it
#define IMAGE_MAGIC 0x57464248u

#define csr_read(n) ({ u32 v_; __asm__ volatile("csrr %0, " #n : "=r"(v_)); v_; })
#define csr_write(n, v) __asm__ volatile("csrw " #n ", %0" :: "rK"((u32)(v)))
#define csr_set(n, v) __asm__ volatile("csrs " #n ", %0" :: "rK"((u32)(v)))
#define csr_clear(n, v) __asm__ volatile("csrc " #n ", %0" :: "rK"((u32)(v)))
static inline void wfi(void) { __asm__ volatile("wfi"); }

// common.c, in the ROM and in the image
u32 crc32(const u32 *p, u32 words, u32 crc);
u32 channel(u32 c, u32 a, u32 *v);              // 1: read, 0: no answer or an error
u32 bus_test(u32 which);
u32 image_good(void);
void command(u32 version, u32 (*more)(u32 cmd, u32 arg, u32 *data));
void every_round(u32 version);
