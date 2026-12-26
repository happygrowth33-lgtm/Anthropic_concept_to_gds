// main.c: the image of a stack that works: one round per millisecond. It only reads what the channels say, keeps a log, and adds to the heat control:
// everything that must not fail is a circuit (docs/design/hbf_ctl.md).
#include "hbf.h"
#ifndef TICKS
#define TICKS 100000                            // cycles of a round: 1 ms at 100 MHz
#endif
#define PIECE (TICKS / 3200 + 1)                // words of the image that are added up in a round: 32, some 32 us at 100 MHz
#define ALARM 168                               // 84 C: light throttling begins (TTTEMP of a channel after a reset)
#define TRIP 210                                // 105 C: CATTRIP, whatever limits the host has given to the channels (severe throttling: 100 C)

enum { E_START = 1, E_TRAP, E_RUN, E_FATAL, E_IRQ, E_ACCESS, E_HEAT, E_TRIP, E_SILENT, E_IMAGE, E_TEST };    // kinds of the log
#define ENTRIES 64
static struct {                                 // stays through a restart, so what led to one can be read afterwards
    u32 magic, n;
    u32 e[ENTRIES][4];                          // {round, kind << 24 | channel or sensor << 16 | low half, word, word}
} box __attribute__((section(".log")));
static u32 rounds, turn, due[16], errors[16], lost[16], links[16], share[16], spare[16], last_run, last_fatal, last_silent, alarm = ALARM, trip = TRIP;
static u8 hot, tripped;

static void note(u32 kind, u32 who, u32 low, u32 a, u32 b)
{
    u32 *e = box.e[box.n++ % ENTRIES];
    e[0] = rounds;
    e[1] = kind << 24 | who << 16 | (low & 0xFFFF);
    e[2] = a;
    e[3] = b;
    HOST(H_TEL + W_LOG) = box.n;
}

void fault(u32 cause, u32 pc)                   // an exception, or the watchdog's first bite: write it down and start again
{
    HOST(H_TEL + W_TRAP) = cause;
    HOST(H_TEL + W_TRAP_PC) = pc;
    M_SAYS = SAY_TRAP;
    if (box.magic == IMAGE_MAGIC) note(E_TRAP, 0, 0, cause, pc);
    for (;;) M_IMAGE = AGAIN;
}

static u32 sum(const u32 *v) { u32 s = 0; for (int i = 0; i < 16; i++) s += v[i]; return s; }

static u32 more(u32 cmd, u32 arg, u32 *data)
{
    switch (cmd & 255) {
    case CMD_LOG:
        if (arg == ~0u) { *data = box.n; return ANS_OK; }
        if (arg >= ENTRIES * 4) return ANS_FAILED;
        *data = box.e[arg / 4][arg & 3];
        return ANS_OK;
    case CMD_LIMITS:
        trip  = cmd >> 8 & 255;
        alarm = cmd >> 16 & 255;
        M_LIMIT = alarm;
        return ANS_OK;
    }
    return ANS_UNKNOWN;
}

// Core dies: their temperatures come up over the vertical connections; the circuit has the hottest one in M_HEAT (specification, l. 815 to 818).
static void heat(void)
{
    u32 h = M_HEAT, top = h >> 8 & 255, own = h & 255, max = top > own ? top : own, silent = M_SILENT;
    if (max >= trip && !tripped) {
        tripped = 1;
        M_TRIP = HEAT(1);                             // stays until the host stops the processor or resets the stack
        note(E_TRIP, h >> 16 & 31, max, h, 0);
    }
    if ((max >= alarm) != hot) { hot = max >= alarm; note(E_HEAT, h >> 16 & 31, max, h, 0); }
    if (silent != last_silent) { note(E_SILENT, 0, silent, silent, last_silent); last_silent = silent; }
}

static void one_channel(u32 c)
{
    u32 v;
    if (!((M_RUN & M_ON) >> c & 1)) return;
    if (channel(c, A_BLOCKS, &v)) due[c] = v; else goto bad;
    if (channel(c, A_TEMP, &v))   share[c] = v; else goto bad;
    if (channel(c, A_NERR, &v))   errors[c] = v; else goto bad;
    if (channel(c, A_NLINK, &v))  links[c] = v; else goto bad;
    if (channel(c, A_NLOST, &v))  lost[c] = v; else goto bad;
    if (channel(c, A_SPARE, &v))  { spare[c] = v; return; }
bad:
    note(E_ACCESS, c, M_BAD, M_BAD_AT, M_ON);
}

static void changes(void)
{
    u32 m = M_MOVED, run = M_RUN, fatal = M_FATAL, r = M_ROSE;
    M_MOVED = m;                                // first the mark, then the look: nothing gets lost
    M_ROSE = r;
    for (u32 d = run ^ last_run, c = 0; d; c++, d >>= 1) if (d & 1) note(E_RUN, c, run >> c & 1, run, 0);
    for (u32 d = fatal ^ last_fatal, c = 0; d; c++, d >>= 1) if (d & 1) note(E_FATAL, c, fatal >> c & 1, fatal, 0);
    last_run = run;
    last_fatal = fatal;
    for (u32 c = 0; r; c++, r >>= 1) if (r & 1) { u32 v = 0; channel(c, A_ISTAT, &v); note(E_IRQ, c, 0, v, 0); }   // the host clears it
}

// The sum of the image again and again, a piece in every round, so that neither heat nor the host waits for it: 0 if a bit of the program has turned over.
static u32 still_good(void)
{
    static u32 at, crc, words;
    const u32 *w = (const u32 *)RAM_BASE;
    if (!words) words = w[1] / 4 - 1;           // looked at once: the self test has just found the image good
    u32 n = words - at < PIECE ? words - at : PIECE, ok = 1;
    crc = crc32(w + at, n, crc);
    at += n;
    if (at == words) { ok = crc == w[words]; at = crc = 0; }
    return ok;
}

int main(void)
{
    M_SAYS = SAY_IMAGE;
    u32 why = M_STS;
    if (box.magic != IMAGE_MAGIC) { box.n = 0; box.magic = IMAGE_MAGIC; }
    last_run = M_RUN;
    last_fatal = M_FATAL;
    note(E_START, why >> 2 & 3, last_run, why, M_FW);
    u32 bad = bus_test(T_ROM | T_IMAGE | T_CHANNELS | T_SENSORS);
    HOST(H_TEL + W_TEST) = bad;
    if (bad) note(E_TEST, 0, bad, 0, 0);
    M_LIMIT = alarm;
    M_MASK = 0xFFFF;
    M_ENABLE = C_HOST | C_CHAN | C_MOVED | C_HEAT;
    csr_write(mie, 0x000F0080);                 // these four lines and the timer wake the core; no handler, the loop looks at everything
    u32 next = TIME_LO;
    for (;;) {
        every_round(IMAGE_VERSION);
        rounds++;
        heat();
        changes();
        one_channel(turn);
        turn = (turn + 1) & 15;
        if (!turn) {
            HOST(H_TEL + W_DUE) = sum(due);
            HOST(H_TEL + W_ERRORS) = sum(errors);
            HOST(H_TEL + W_LOST) = sum(lost);
            HOST(H_TEL + W_LINKS) = sum(links);
            u32 s = 0;
            for (int c = 0; c < 16; c++) if ((share[c] >> 8 & 0xFFFF) > s) s = share[c] >> 8 & 0xFFFF;
            HOST(H_TEL + W_SHARE) = s;
        }
        HOST(H_TEL + W_BAD) = M_BAD >> 16;
        if (!still_good()) {                    // the ROM finds the same and takes the other image
            note(E_IMAGE, 0, 0, M_FW, 0);
            for (;;) M_IMAGE = AGAIN;
        }
        if (rounds == 8) { M_IMAGE = CONFIRM; M_SAYS = SAY_READY; }                 // it has worked for some rounds: from now on it is the good one
        next += TICKS;
        u32 hi = TIME_HI, now = TIME_LO;        // in this order: if the low word turns over between them, the alarm comes too early and not 43 s too late
        TIMECMP_HI = (int)(next - now) > 0 ? hi + (next < now) : 0;
        TIMECMP_LO = next;
        do {                                    // at least once: the host is served although a round has taken too long
            if (M_CAUSE & C_HOST) { command(IMAGE_VERSION, more); continue; }
            if (M_CAUSE & (C_CHAN | C_MOVED)) { changes(); continue; }
            if (M_CAUSE & M_ENABLE & C_HEAT) { heat(); M_ENABLE &= ~(u32)C_HEAT; }  // a level: looked at once, then again in the next round
            wfi();
        } while ((int)(TIME_LO - next) < 0);
        M_ENABLE = C_HOST | C_CHAN | C_MOVED | C_HEAT;
    }
}
