/* A model of the trial image for a machine without a board: registers as in xs_copy.sv, and a memory of its own behind a model of the processor's cache.
 *
 * Every chunk exists twice: as the program sees it (its own memory = "through the cache") and as the logic sees it (`dram`). Only xs_model_sync() moves data between
 * the two, line by line, as "dc civac" does: a line that the program changed goes to memory, any other line is taken from memory. So a cache operation
 * that the program forgets gives a wrong result here, too.
 *
 * XS_FAULT in the environment plants a fault:
 *   flip   one wrong bit in the 3rd copy        hang   the memory never answers again after the 5th run (STATUS never quiet)
 *   error  an error answer in the 4th run       clock  the clock runs twice as fast
 *   image  another image is loaded              late   writes still arrive after "nothing under way"
 *   edge   a stop cuts a burst                  stray  the run after the 10th also changes a byte before its destination
 *   moved  from the 5th run on, pagemap shows other addresses than before      slow   not quiet for 1.5 s after a stop
 *   nocache  the program's cache operations do nothing (as if they were missing)
 *
 * XS_TRACE = a file: every process writes down there when it writes STOP and when it first reads "nothing under way" after that, so that a test sees what the guard does. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include "xs_regs.h"

#define CHUNK ((size_t)1 << XS_CHUNK_LG)
#define LINE 64
static struct { uint64_t phys; uint8_t *virt, *dram, *base; } ch[XS_ENTRIES];
static unsigned n_ch, n_runs;
static uint32_t r_stop, r_mode, r_src, r_dst, r_len, r_seed, r_limit = 1 << 20, r_err, r_bad, r_bad_at, crc_rd, crc_wr, n_run, tab[XS_ENTRIES];
static uint32_t at, late_at;                                    /* bytes of the run done so far */
static int busy, done, stopped, hung, late_left, said_quiet, stop_pid;
static const char *planted;
static int fault(const char *f) { if (!planted && !(planted = getenv("XS_FAULT"))) planted = ""; return *planted && !strcmp(planted, f); }

static double stop_time;
static double seconds(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static void trace(const char *what)
{
    const char *f = getenv("XS_TRACE");
    FILE *o = f ? fopen(f, "a") : NULL;
    if (o) { fprintf(o, "%d %s\n", (int)getpid(), what); fclose(o); }
}
uint64_t xs_model_moved(void) { return fault("moved") && n_runs >= 5 ? CHUNK : 0; }

void xs_model_map(uint64_t phys, void *virt)
{
    if (n_ch >= XS_ENTRIES) abort();
    ch[n_ch].phys = phys; ch[n_ch].virt = virt;
    ch[n_ch].dram = malloc(CHUNK); ch[n_ch].base = malloc(CHUNK);
    memcpy(ch[n_ch].dram, virt, CHUNK);
    memcpy(ch[n_ch].base, virt, CHUNK);
    n_ch++;
}
void xs_model_sync(void *p, size_t n)
{
    if (fault("nocache")) return;
    for (unsigned c = 0; c < n_ch; c++) {
        uintptr_t v = (uintptr_t)ch[c].virt, a = (uintptr_t)p & ~(uintptr_t)(LINE - 1), e = (uintptr_t)p + n;
        if (e <= v || a >= v + CHUNK) continue;
        if (a < v) a = v;
        for (; a < e && a < v + CHUNK; a += LINE) {
            size_t o = a - v;
            if (memcmp(ch[c].virt + o, ch[c].base + o, LINE)) memcpy(ch[c].dram + o, ch[c].virt + o, LINE);
            else memcpy(ch[c].virt + o, ch[c].dram + o, LINE);
            memcpy(ch[c].base + o, ch[c].virt + o, LINE);
        }
    }
}
static uint8_t *dram(uint32_t off)                                  /* NULL: no entry */
{
    static unsigned found[XS_ENTRIES];
    uint32_t e = off >> XS_CHUNK_LG;
    if (e >= XS_ENTRIES || !(tab[e] & XS_OK_ENTRY)) return NULL;
    uint64_t p = (uint64_t)(tab[e] & ~XS_OK_ENTRY) << XS_CHUNK_LG;
    unsigned last = found[e];
    if (ch[last].phys != p) for (last = 0; last < n_ch && ch[last].phys != p; last++) ;
    if (last == n_ch) { fprintf(stderr, "MODEL: the logic reaches memory at %#llx that nobody gave it\n", (unsigned long long)p); exit(99); }
    found[e] = last;
    return ch[last].dram + off % CHUNK;
}
static uint8_t pattern(uint32_t i) { uint32_t x = r_seed ^ i / 4; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return (uint8_t)(x >> 8 * (i % 4)); }
static uint32_t crc(uint32_t c, uint8_t b)
{
    static uint32_t t[256];
    if (!t[255]) for (uint32_t i = 0; i < 256; i++) { uint32_t x = i; for (int k = 0; k < 8; k++) x = x & 1 ? x >> 1 ^ 0xEDB88320u : x >> 1; t[i] = x; }
    return c >> 8 ^ t[(c ^ b) & 255];
}
static void go_on(uint32_t n)                                       /* n bytes more of the run, up to a border of 256 bytes of the destination */
{
    uint32_t end = at + n;
    if (end < r_len) end -= (r_dst + end) % 256;
    if (end > r_len || end < at) end = r_len;
    if (fault("edge") && r_stop && end < r_len) end += 64;
    for (; at < end; at++) {
        uint8_t b = 0, *s = NULL, *d = NULL;
        if (r_mode != XS_FILL && !(s = dram(r_src + at))) { r_err |= XS_E_RD_MAP; busy = 0; return; }
        if (r_mode <= XS_FILL && !(d = dram(r_dst + at))) { r_err |= XS_E_WR_MAP; busy = 0; return; }
        b = s ? *s : pattern(at);
        if (fault("error") && n_runs == 4 && at > r_len / 2) { r_err |= XS_E_RD_RESP; busy = 0; return; }
        if (s) crc_rd = crc(crc_rd, b);
        if (r_mode == XS_CHECK && b != pattern(at) && !r_bad++) r_bad_at = at;
        if (fault("flip") && r_mode == XS_COPY && n_runs > 6 && n_runs < 10 && at == r_len / 3) b ^= 4;
        if (d) { *d = b; crc_wr = crc(crc_wr, b); }
    }
    if (fault("stray") && n_runs > 50 && r_mode == XS_COPY && at == r_len && (r_dst % CHUNK)) *dram(r_dst - 1) ^= 1;
    if (at == r_len) { busy = 0; done = 1; }
}
static void pass_time(void)
{
    if (late_left) { uint8_t *d = dram(late_at); if (d) *d ^= 255; late_left = 0; }
    if (!busy || hung) return;
    if (r_stop) { if (fault("edge")) go_on(0); if (busy) { busy = 0; stopped = 1; if (fault("late")) { late_left = 1; late_at = r_dst + r_len - 1; } } return; }
    go_on(r_len > 1u << 20 ? 1u << 19 : 1u << 16);
    n_run = at / 16 * 9 / 8 + 50;                                   /* a made-up speed */
}
uint32_t xs_model_rd(unsigned a)
{
    struct timespec t;
    if (a >= XS_TABLE && a < XS_TABLE + 4 * XS_ENTRIES) return busy ? 0 : tab[(a - XS_TABLE) / 4];
    switch (a) {
    case XS_ID: return fault("image") ? 0x12345678 : XS_ID_VALUE;
    case XS_SHAPE: return 40u << 24 | XS_CHUNK_LG << 16 | 8 << 8 | 1;
    case XS_STOP: return r_stop;
    case XS_STATUS: pass_time();
        if (fault("slow") && r_stop && seconds() < stop_time + 1.5) return XS_BUSY;
        if (r_stop && !said_quiet && !busy && !hung) { said_quiet = 1; trace("quiet"); }
        return (uint32_t)(busy | (!busy && !hung) << 1 | done << 2 | stopped << 3 | (r_bad != 0) << 4);
    case XS_ERROR: return r_err;
    case XS_LIMIT: return r_limit;
    case XS_CRC_RD: return ~crc_rd;
    case XS_CRC_WR: return ~crc_wr;
    case XS_BAD: return r_bad;
    case XS_BAD_AT: return r_bad_at;
    case XS_N_RUN: return n_run;
    case XS_N_CLK: clock_gettime(CLOCK_MONOTONIC, &t); return (uint32_t)((t.tv_sec * 1000000000ull + (uint64_t)t.tv_nsec) / (fault("clock") ? 10 : 20));
    }
    return 0;
}
void xs_model_wr(unsigned a, uint32_t v)
{
    int can = !busy && !hung;
    if (a >= XS_TABLE && a < XS_TABLE + 4 * XS_ENTRIES) { if (can) tab[(a - XS_TABLE) / 4] = v; else r_err |= XS_E_TABLE; return; }
    switch (a) {
    case XS_STOP: if ((v & 1) && (!r_stop || stop_pid != getpid())) { stop_time = seconds(); stop_pid = getpid(); } r_stop = v & 1; said_quiet = 0; trace(r_stop ? "stop" : "go"); break;
    case XS_MODE: r_mode = v & 3; break;
    case XS_SRC: r_src = v; break;
    case XS_DST: r_dst = v; break;
    case XS_LEN: r_len = v; break;
    case XS_SEED: r_seed = v; break;
    case XS_LIMIT: r_limit = v; break;
    case XS_CMD:
        if ((v & (XS_CLEAR | XS_FORGET)) && !can) { r_err |= XS_E_REFUSED; break; }
        if (v & XS_CLEAR) r_err = 0;
        if (v & XS_FORGET) memset(tab, 0, sizeof tab);
        if (v & XS_START) {
            if (!can || r_stop || r_err || v != XS_START) { r_err |= XS_E_REFUSED; break; }
            if (!r_len) { r_err |= XS_E_ARG; break; }
            n_runs++;
            busy = 1; done = stopped = 0; at = 0; r_bad = 0; r_bad_at = ~0u; crc_rd = crc_wr = ~0u; n_run = 0;
            if (fault("hang") && n_runs > 5) { hung = 1; r_err |= XS_E_RD_TIME; busy = 0; }
        }
    }
}
