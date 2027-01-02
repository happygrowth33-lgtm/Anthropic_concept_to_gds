/* shell_test: tries the way from the logic to the board's memory. Linux on the KV260, root.
 *
 *   cc -O2 -Wall -o shell_test shell_test.c
 *   ./shell_test                     the whole test; prints one last line PASS or FAIL
 *   ./shell_test --quiesce           only stops the masters and waits for "nothing under way"
 *   ./shell_test --keep FILE         fills the file FILE on a hugetlbfs with a pattern, through the logic, and ends
 *   ./shell_test --keep FILE --verify   looks whether the pattern is still there (after another image was loaded in between)
 *
 *   --mb N      megabytes of source, and as many of destination (default 128; both together at most 512)
 *   --rounds N  large copies (default 8: 1 GiB with the default size)
 *   --stops N   stops in the middle of a run (default 100)
 *   --mhz F     clock that the image was built for (default 50); the program measures it and refuses anything else
 *   --thp       do not ask for reserved huge pages, take transparent ones (see README: less safe if the program is killed)
 *   --uio DEV   registers over /dev/uioN in place of /dev/mem
 *
 * Exit code: 0 pass; 1 fail; 2 could not begin (nothing was started); 3 the masters are NOT quiet: do not unload the image, do not free memory,
 * restart the board.
 *
 * How memory is handed to the logic: huge pages of 2 MiB; a pin that the kernel respects (io_uring registers them as fixed buffers, which pins them
 * for a long time and first moves them out of regions that the kernel wants to keep movable); only then are their physical addresses read and written into the chunk
 * table. The memory port does not see the processor's caches: before the logic works on a buffer and after it, this program cleans and
 * invalidates the lines of that buffer itself. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <linux/io_uring.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>
#include "xs_regs.h"

#define CHUNK ((size_t)1 << XS_CHUNK_LG)
#define REGS_PHYS 0xA0000000ul
#define REGS_SIZE 0x10000ul
#ifndef MAP_HUGE_2MB
#define MAP_HUGE_2MB (21 << 26)
#endif

/* ------------------------------------------------------------------ registers and caches: the real ones, or a model (xs_model.c) */
#ifdef __aarch64__
/* dc civac: a changed line goes to memory, then the line leaves all caches. Linux lets programs do this (SCTLR_EL1.UCI). */
static void lines_out(void *p, size_t n)
{
    uint64_t ctr;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    uintptr_t line = (uintptr_t)4 << ((ctr >> 16) & 15), a = (uintptr_t)p & ~(line - 1), e = (uintptr_t)p + n;
    __asm__ volatile("dsb sy" ::: "memory");
    for (; a < e; a += line) __asm__ volatile("dc civac, %0" :: "r"(a) : "memory");
    __asm__ volatile("dsb sy" ::: "memory");
}
#elif defined(XS_MODEL)
static void lines_out(void *p, size_t n) { (void)p; (void)n; }
#else
#error "for the board this program is compiled on or for arm64; to try it elsewhere add -DXS_MODEL and xs_model.c"
#endif
#ifdef XS_MODEL
uint32_t xs_model_rd(unsigned a);
void xs_model_wr(unsigned a, uint32_t v);
void xs_model_map(uint64_t phys, void *virt);
void xs_model_sync(void *p, size_t n);
uint64_t xs_model_moved(void);
static uint32_t rd(unsigned a) { return xs_model_rd(a); }
static void wr(unsigned a, uint32_t v) { xs_model_wr(a, v); }
static void sync_lines(void *p, size_t n) { lines_out(p, n); xs_model_sync(p, n); }
#else
static volatile uint32_t *regs;
static uint32_t rd(unsigned a) { return regs[a / 4]; }
static void wr(unsigned a, uint32_t v) { regs[a / 4] = v; }
static void sync_lines(void *p, size_t n) { lines_out(p, n); }
#endif

/* ------------------------------------------------------------------ small things */
static volatile sig_atomic_t wanted_out;
static int touched;                                             /* the registers are ours: leave() has to quiet the masters */
static void on_signal(int s) { wanted_out = s; }
static void on_bus_error(int s)
{
    static const char m[] = "FAIL shell_test: bus error at the registers; is the image loaded and its clock on?\n";
    (void)s;
    if (write(1, m, sizeof m - 1) < 0) {}
    _exit(3);
}
static void leave_setup(const char *what) { printf("FAIL shell_test: %s: %s\n", what, strerror(errno)); _exit(2); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static void nap(double s) { struct timespec t = {(time_t)s, (long)((s - (time_t)s) * 1e9)}; nanosleep(&t, NULL); }

static uint32_t crc_tab[8][256];
static void crc_init(void)
{
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int k = 0; k < 8; k++) c = c & 1 ? c >> 1 ^ 0xEDB88320u : c >> 1;
        crc_tab[0][i] = c;
    }
    for (int t = 1; t < 8; t++) for (int i = 0; i < 256; i++) crc_tab[t][i] = crc_tab[t - 1][i] >> 8 ^ crc_tab[0][crc_tab[t - 1][i] & 255];
}
static uint32_t crc_add(uint32_t c, const uint8_t *p, size_t n)     /* as crc32() of zlib; begin with 0 */
{
    c = ~c;
    for (; n && ((uintptr_t)p & 7); n--) c = c >> 8 ^ crc_tab[0][(c ^ *p++) & 255];
    for (; n >= 8; n -= 8, p += 8) {
        uint64_t v;
        memcpy(&v, p, 8);
        v ^= c;
        c = crc_tab[7][v & 255] ^ crc_tab[6][v >> 8 & 255] ^ crc_tab[5][v >> 16 & 255] ^ crc_tab[4][v >> 24 & 255] ^ crc_tab[3][v >> 32 & 255] ^
            crc_tab[2][v >> 40 & 255] ^ crc_tab[1][v >> 48 & 255] ^ crc_tab[0][v >> 56];
    }
    while (n--) c = c >> 8 ^ crc_tab[0][(c ^ *p++) & 255];
    return ~c;
}
static uint32_t pat(uint32_t seed, uint32_t i) { uint32_t x = seed ^ i; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
static uint8_t pat_byte(uint32_t seed, uint32_t p) { return (uint8_t)(pat(seed, p / 4) >> 8 * (p % 4)); }
static uint32_t rnd_state = 12345;
static uint32_t rnd(uint32_t n) { rnd_state ^= rnd_state << 13; rnd_state ^= rnd_state >> 17; rnd_state ^= rnd_state << 5; return rnd_state % n; }

/* ------------------------------------------------------------------ the way out: always over here */
static int quiesce(double seconds)                                  /* 0 = nothing under way, and no run can start */
{
    wr(XS_STOP, 1);
    for (double t = now() + seconds;;) {
        uint32_t s = rd(XS_STATUS);
        if ((s & (XS_BUSY | XS_QUIET)) == XS_QUIET) return 0;
        if (now() > t) return -1;
        nap(0.0002);
    }
}
/* A second process, the guard, holds the pin (the io_uring descriptor) and the registers, nothing else. If this program is killed in the middle of a run, its memory would go
 * back to Linux while the logic still writes into it; the guard keeps the pages, stops the masters, waits until nothing is under way, and only then lets go. */
static int guard_pipe = -1;
static void start_guard(void)
{
    int p[2];
    if (pipe(p)) leave_setup("pipe");
    fflush(stdout);
    pid_t c = fork();
    if (c < 0) leave_setup("fork");
    if (c > 0) { close(p[0]); guard_pipe = p[1]; return; }
    setsid();
    signal(SIGINT, SIG_IGN); signal(SIGTERM, SIG_IGN); signal(SIGHUP, SIG_IGN);
    close(p[1]);
    int fd = open("/proc/self/oom_score_adj", O_WRONLY);
    if (fd >= 0) { if (write(fd, "-1000", 5) < 0) {} close(fd); }
    fd = open("/dev/null", O_RDWR);
    dup2(fd, 0); dup2(fd, 1); dup2(fd, 2);
    char b = 0;
    while (read(p[0], &b, 1) < 0 && errno == EINTR) ;
    if (b != 'q') while (quiesce(1) != 0) ;                         /* the program has gone without a word */
    _exit(0);
}
static void leave(int code, const char *fmt, ...) __attribute__((noreturn, format(printf, 2, 3)));
static void leave(int code, const char *fmt, ...)
{
    va_list v;
    if (touched) {
        if (quiesce(5) != 0) {
            printf("NOT QUIET: status %#x error %#x. Do not unload the image, restart the board. The guard process keeps the memory.\n",
                   rd(XS_STATUS), rd(XS_ERROR));
            code = 3;
        } else {
            if (code == 3) code = 1;                                /* late, but quiet now */
            wr(XS_CMD, XS_FORGET);                                  /* no way to memory is left behind */
            wr(XS_CMD, XS_CLEAR);
        }
    }
    printf("%s shell_test: ", code == 0 ? "PASS" : "FAIL");
    va_start(v, fmt);
    vprintf(fmt, v);
    va_end(v);
    printf("\n");
    fflush(stdout);
    if (code != 3 && guard_pipe >= 0 && write(guard_pipe, "q", 1) < 0) {}
    _exit(code);
}
#define DIE(...) leave(1, __VA_ARGS__)
static void check_signal(void) { if (wanted_out) leave(1, "ended by signal %d", (int)wanted_out); }

/* ------------------------------------------------------------------ memory */
static uint8_t *virt[XS_ENTRIES];                                   /* chunk i of the buffer, as this program sees it */
static uint64_t phys[XS_ENTRIES];
static unsigned n_chunks;
static const char *kind = "?", *pin_kind = "?";

static uint64_t phys_of(int fd, const void *p)                      /* 0 = not there */
{
    uint64_t e = 0;
    long ps = sysconf(_SC_PAGESIZE);
    if (pread(fd, &e, 8, (off_t)((uintptr_t)p / ps * 8)) != 8) return 0;
#ifdef XS_MODEL
    e += xs_model_moved() / ps;                                     /* as if the kernel had moved the page */
#endif
    return e >> 63 ? (e & ((1ull << 55) - 1)) * ps : 0;
}
static uint64_t chunk_phys(int fd, const uint8_t *p)                /* 0 unless the 2 MiB are one aligned piece of memory */
{
    long ps = sysconf(_SC_PAGESIZE);
    uint64_t a = phys_of(fd, p);
    if (!a || a % CHUNK) return 0;
    for (size_t o = ps; o < CHUNK; o += ps) if (phys_of(fd, p + o) != a + o) return 0;
    return a;
}
static int pin(uint8_t *base, size_t bytes)                         /* a pin for a long time, over the fixed buffers of io_uring; the descriptor stays open */
{
    struct io_uring_params p;
    memset(&p, 0, sizeof p);
    int fd = (int)syscall(__NR_io_uring_setup, 1, &p);
    if (fd < 0) return -1;
    unsigned n = bytes / CHUNK;
    struct iovec v[XS_ENTRIES];
    for (unsigned i = 0; i < n; i++) v[i] = (struct iovec){base + i * CHUNK, CHUNK};
    if (syscall(__NR_io_uring_register, fd, IORING_REGISTER_BUFFERS, v, n) != 0) { int e = errno; close(fd); errno = e; return -1; }
    return fd;
}
static void get_memory(unsigned chunks, int thp, const char *file)
{
    size_t bytes = chunks * CHUNK;
    uint8_t *m = MAP_FAILED;
    n_chunks = chunks;
    if (file) {
        int fd = open(file, O_RDWR | O_CREAT | O_CLOEXEC, 0600);
        struct stat st;
        if (fd < 0 || fstat(fd, &st) || st.st_blksize != (long)CHUNK) leave(2, "%s is not on a hugetlbfs with pages of 2 MiB", file);
        if (st.st_size < (off_t)bytes && ftruncate(fd, bytes)) leave(2, "%s: %s", file, strerror(errno));
        m = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_POPULATE, fd, 0);
        if (m == MAP_FAILED) leave(2, "huge pages for %s: %s; are enough of them in /proc/sys/vm/nr_hugepages?", file, strerror(errno));
        kind = "file of huge pages";
    } else if (!thp) {
        m = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB | MAP_HUGE_2MB | MAP_POPULATE, -1, 0);
        if (m == MAP_FAILED)
            leave(2, "no %u huge pages of 2 MiB (%s). Write the number into /proc/sys/vm/nr_hugepages right after a restart, or try --thp", chunks, strerror(errno));
        kind = "reserved huge pages";
    } else {
        uint8_t *r = mmap(NULL, bytes + CHUNK, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
        if (r == MAP_FAILED) leave(2, "mmap: %s", strerror(errno));
        m = (uint8_t *)(((uintptr_t)r + CHUNK - 1) & ~(uintptr_t)(CHUNK - 1));
        if (madvise(m, bytes, MADV_HUGEPAGE)) leave(2, "transparent huge pages: %s", strerror(errno));
        kind = "transparent huge pages";
    }
    madvise(m, bytes, MADV_DONTFORK);
    if (!file) memset(m, 0, bytes);                                 /* every page is there now */
    mlock(m, bytes);
    if (pin(m, bytes) < 0) leave(2, "the kernel does not pin the buffer (io_uring: %s); without a pin it could move the pages", strerror(errno));
    pin_kind = "io_uring fixed buffers";
    start_guard();

    /* After the pin: it may have moved pages. In the logic the chunks follow each other in a mixed order, so that no test passes by luck of neighbours. */
    int fd = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    if (fd < 0) leave(2, "/proc/self/pagemap: %s", strerror(errno));
    unsigned high = 0, next = 0;
    for (unsigned i = 0; i < chunks; i++) {
        virt[i] = m + i * CHUNK;
        phys[i] = chunk_phys(fd, virt[i]);
        if (!phys[i]) leave(2, "chunk %u of %u is not 2 MiB in one piece, or its address is hidden (root needed)", i, chunks);
    }
    close(fd);
    if (!file) for (unsigned i = chunks - 1; i > 0; i--) {
        unsigned j = rnd(i + 1);
        uint8_t *v = virt[i]; virt[i] = virt[j]; virt[j] = v;
        uint64_t p = phys[i]; phys[i] = phys[j]; phys[j] = p;
    }
    for (unsigned i = 0; i < chunks; i++) {
        high += phys[i] >> 31 != 0;
        next += i && phys[i] == phys[i - 1] + CHUNK;
#ifdef XS_MODEL
        xs_model_map(phys[i], virt[i]);
#endif
    }
    printf("memory: %u chunks of 2 MiB, %s, pinned by %s; %u above 2 GiB, %u next to the one before\n", chunks, kind, pin_kind, high, next);
}
static void still_there(void)
{
    int fd = open("/proc/self/pagemap", O_RDONLY | O_CLOEXEC);
    for (unsigned i = 0; i < n_chunks; i++)
        if (fd < 0 || phys_of(fd, virt[i]) != phys[i]) DIE("chunk %u has moved in memory in spite of the pin", i);
    close(fd);
}
/* A stretch of the buffer, piece by piece */
#define PIECES(off, n, p, m, at)                                                                                                                \
    for (size_t at = 0, m = 0; at < (size_t)(n) && (m = CHUNK - ((off) + at) % CHUNK, m = m < (n) - at ? m : (n) - at, 1); at += m)             \
        for (uint8_t *p = virt[((off) + at) / CHUNK] + ((off) + at) % CHUNK; p; p = NULL)
static void sync_range(uint32_t off, size_t n) { PIECES(off, n, p, m, at) sync_lines(p, m); }
static uint32_t crc_range(uint32_t off, size_t n) { uint32_t c = 0; PIECES(off, n, p, m, at) c = crc_add(c, p, m); return c; }
static uint8_t *byte_at(uint32_t off) { return virt[off / CHUNK] + off % CHUNK; }
static void fill_range(uint32_t off, size_t n, uint32_t seed)       /* off and n are multiples of 4 */
{
    PIECES(off, n, p, m, at) for (size_t k = 0; k < m; k += 4) { uint32_t v = pat(seed, (at + k) / 4); memcpy(p + k, &v, 4); }
}
static long wrong_range(uint32_t off, size_t n, uint32_t seed)      /* first byte that is not the pattern, -1 none */
{
    PIECES(off, n, p, m, at) for (size_t k = 0; k < m; k++) {
        if ((at + k) % 4 == 0 && m - k >= 4) { uint32_t v; memcpy(&v, p + k, 4); if (v == pat(seed, (at + k) / 4)) { k += 3; continue; } }
        if (p[k] != pat_byte(seed, at + k)) return at + k;
    }
    return -1;
}

/* ------------------------------------------------------------------ one run of the logic */
static double mhz = 50;
static void set_up(int mode, uint32_t src, uint32_t dst, uint32_t n, uint32_t seed)
{
    wr(XS_MODE, mode); wr(XS_SRC, src); wr(XS_DST, dst); wr(XS_LEN, n); wr(XS_SEED, seed);
}
static void finish(const char *what, uint32_t n)
{
    double limit = now() + 2 + n / 1e6;                             /* slower than 1 MB/s is a fault */
    uint32_t s;
    while ((s = rd(XS_STATUS)) & XS_BUSY) {
        check_signal();
        if (now() > limit) DIE("%s: does not end, status %#x error %#x", what, s, rd(XS_ERROR));
        if (n > 65536) nap(0.0005);
    }
    if (rd(XS_ERROR) || (s & ~XS_MISMATCH) != (XS_DONE | XS_QUIET)) DIE("%s: status %#x error %#x", what, s, rd(XS_ERROR));
}
static void run(const char *what, int mode, uint32_t src, uint32_t dst, uint32_t n, uint32_t seed)
{
    check_signal();
    set_up(mode, src, dst, n, seed);
    wr(XS_CMD, XS_START);
    finish(what, n);
}
static double rate(uint32_t n) { return n / (rd(XS_N_RUN) / (mhz * 1e6)) / 1e6; }

static void begin(const char *uio)
{
    (void)uio;
#ifndef XS_MODEL
    int fd = open(uio ? uio : "/dev/mem", O_RDWR | O_SYNC | O_CLOEXEC);
    if (fd < 0) leave(2, "%s: %s", uio ? uio : "/dev/mem", strerror(errno));
    void *m = mmap(NULL, REGS_SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, uio ? 0 : (off_t)REGS_PHYS);
    if (m == MAP_FAILED) leave(2, "registers: %s", strerror(errno));
    regs = m;
#endif
    uint32_t id = rd(XS_ID), shape = rd(XS_SHAPE);
    if (id != XS_ID_VALUE || shape != (40u << 24 | XS_CHUNK_LG << 16 | 8 << 8 | 1)) leave(2, "this is not our image: ID %#x, shape %#x", id, shape);
    touched = 1;
    if (quiesce(5)) leave(3, "not quiet at the start");
}
static void table(void)
{
    wr(XS_CMD, XS_FORGET);
    wr(XS_CMD, XS_CLEAR);
    wr(XS_STOP, 0);
    for (unsigned i = 0; i < n_chunks; i++) wr(XS_TABLE + 4 * i, XS_OK_ENTRY | (uint32_t)(phys[i] >> XS_CHUNK_LG));
    for (unsigned i = 0; i < n_chunks; i++)
        if (rd(XS_TABLE + 4 * i) != (XS_OK_ENTRY | (uint32_t)(phys[i] >> XS_CHUNK_LG))) DIE("entry %u of the chunk table reads back %#x", i, rd(XS_TABLE + 4 * i));
    if (rd(XS_ERROR)) DIE("error %#x after the chunk table", rd(XS_ERROR));
}
static void measure_clock(void)
{
    uint32_t c0 = rd(XS_N_CLK);
    double t0 = now();
    nap(0.2);
    uint32_t c1 = rd(XS_N_CLK);
    double f = (c1 - c0) / (now() - t0) / 1e6;
    printf("clock: %.2f MHz measured, %.2f expected\n", f, mhz);
    if (f < mhz * 0.97 || f > mhz * 1.03) leave(2, "the clock of the logic runs at %.2f MHz, the image was built for %.2f", f, mhz);
}

/* ------------------------------------------------------------------ the tests */
static void large(unsigned rounds, uint32_t size)
{
    uint32_t dst0 = size;
    double b_rd = 0, b_cp = 0, b_wr = 0;
    for (unsigned r = 0; r < rounds; r++) {
        uint32_t seed = 0xC0DE0000u + r, a = r ? rnd(64) : 0, b = r ? rnd(64) : 0, n = size - (r ? 64 + rnd(4096) : 0);
        /* the processor writes, the logic reads */
        fill_range(0, size, seed);
        sync_range(0, size);
        run("check", XS_CHECK, 0, 0, size, seed);
        if (rd(XS_BAD)) DIE("round %u: the logic reads %u wrong bytes, the first at %#x, where the processor wrote", r, rd(XS_BAD), rd(XS_BAD_AT));
        if (rd(XS_CRC_RD) != crc_range(0, size)) DIE("round %u: CRC of the bytes read", r);
        b_rd += rate(size);
        /* the logic copies, the processor reads; the bytes around the destination stay */
        for (uint32_t i = 0; i < 64; i++) *byte_at(dst0 + i) = *byte_at(dst0 + size - 1 - i) = 0x5A;
        sync_range(dst0, size);
        run("copy", XS_COPY, a, dst0 + b, n - 64, 0);
        b_cp += rate(n - 64);
        uint32_t want = crc_range(a, n - 64), cr = rd(XS_CRC_RD), cw = rd(XS_CRC_WR);
        sync_range(dst0, size);
        uint32_t got = crc_range(dst0 + b, n - 64);
        if (cr != want || cw != want || got != want) DIE("round %u: CRC of the source %08x, read %08x, written %08x, in the destination %08x", r, want, cr, cw, got);
        for (uint32_t i = 0; i < b; i++) if (*byte_at(dst0 + i) != 0x5A) DIE("round %u: byte %u before the destination changed", r, i);
        /* the logic writes, the processor reads */
        run("fill", XS_FILL, 0, dst0, size, ~seed);
        b_wr += rate(size);
        cw = rd(XS_CRC_WR);
        sync_range(dst0, size);
        long w = wrong_range(dst0, size, ~seed);
        if (w >= 0) DIE("round %u: byte %#lx of the filled buffer is wrong", r, w);
        if (cw != crc_range(dst0, size)) DIE("round %u: CRC of the bytes written", r);
        still_there();
    }
    printf("large: %u rounds of %u MiB right; read %.0f MB/s, copy %.0f MB/s, fill %.0f MB/s\n", rounds, size >> 20, b_rd / rounds, b_cp / rounds, b_wr / rounds);
}
static void small(unsigned times, uint32_t size)
{
    enum { MAX = 9000 };
    static uint8_t was[MAX + 64];
    fill_range(0, size, 77);
    fill_range(size, size, 78);
    sync_range(0, 2 * size);
    for (unsigned i = 0; i < times; i++) {
        uint32_t n = 1 + rnd(i % 2 ? MAX : 40), s = rnd(size - n), d = size + 32 + rnd(size - n - 64);
        if (i % 4 == 0) s = (1 + rnd(size / CHUNK - 1)) * CHUNK - rnd(n + 1);      /* over the border of two chunks */
        if (s + n > size) s = size - n;
        for (uint32_t k = 0; k < n + 64; k++) was[k] = *byte_at(d - 32 + k);
        sync_range(d - 32, n + 64);
        run("small copy", XS_COPY, s, d, n, 0);
        sync_range(d - 32, n + 64);
        for (uint32_t k = 0; k < n + 64; k++) {
            uint8_t want = k >= 32 && k < n + 32 ? *byte_at(s + k - 32) : was[k];
            if (*byte_at(d - 32 + k) != want) DIE("small copy %u, %#x -> %#x, %u bytes: byte %d is %02x, not %02x", i, s, d, n, (int)k - 32, *byte_at(d - 32 + k), want);
        }
    }
    printf("small: %u copies of 1 to %d bytes right, all alignments\n", times, MAX);
}
static void stops(unsigned times, uint32_t size)
{
    uint32_t n = size < 4u << 20 ? size : 4u << 20, cut = 0;
    double whole = n / 16 / (mhz * 1e6), worst = 0;
    for (unsigned i = 0; i < times; i++) {
        uint32_t old = 1000 + i, new = 5000 + i;
        fill_range(size, n, old);
        sync_range(size, n);
        set_up(XS_FILL, 0, size, n, new);
        wr(XS_CMD, XS_START);
        nap(whole * rnd(1000) / 900);
        double t = now();
        if (quiesce(2)) leave(3, "stop %u: not quiet after 2 s", i);
        if (now() - t > worst) worst = now() - t;
        uint32_t s = rd(XS_STATUS);
        if (rd(XS_ERROR) || (s != (XS_QUIET | XS_STOPPED) && s != (XS_QUIET | XS_DONE))) DIE("stop %u: status %#x error %#x", i, s, rd(XS_ERROR));
        cut += s == (XS_QUIET | XS_STOPPED);
        sync_range(size, n);
        uint32_t c = crc_range(size, n), k = 0;
        for (; k < n && *(uint32_t *)byte_at(size + k) == pat(new, k / 4); k += 4) ;
        if (k % 256 && k != n) DIE("stop %u: %u bytes were written, not a whole number of bursts", i, k);
        uint32_t edge = k;
        for (; k < n; k += 4) if (*(uint32_t *)byte_at(size + k) != pat(old, k / 4)) DIE("stop %u: after %u new bytes, byte %u is neither old nor new", i, edge, k);
        nap(0.001);
        sync_range(size, n);
        if (crc_range(size, n) != c) DIE("stop %u: the memory changed after \"nothing under way\"", i);
        wr(XS_STOP, 0);
        check_signal();
    }
    if (times) printf("stops: %u, %u of them in the middle of a run, quiet after at most %.2f ms, no half burst\n", times, cut, worst * 1e3);
    if (times >= 20 && cut < times / 4) DIE("only %u of %u stops hit a run", cut, times);
}
static void refusals(uint32_t size)
{
    uint32_t c = crc_range(size, size);
    set_up(XS_COPY, 2 * size - 64, 0, 128, 0);                      /* two times the last bytes that have an entry, then none */
    wr(XS_CMD, XS_START);
    while (rd(XS_STATUS) & XS_BUSY) ;
    if (rd(XS_ERROR) != XS_E_RD_MAP) DIE("an offset without an entry gives error %#x", rd(XS_ERROR));
    if (quiesce(2)) leave(3, "not quiet after a refusal");
    wr(XS_CMD, XS_CLEAR);
    wr(XS_STOP, 0);
    sync_range(size, size);
    if (crc_range(size, size) != c) DIE("a refused run changed memory");
    /* an error on purpose: the check must be able to fail */
    fill_range(size, size, 4711);
    uint32_t at = CHUNK + 12345 < size ? CHUNK + 12345 : 12345;
    *byte_at(size + at) ^= 0x10;
    sync_range(size, size);
    run("check", XS_CHECK, size, 0, size, 4711);
    if (rd(XS_BAD) != 1 || rd(XS_BAD_AT) != at) DIE("one wrong bit at %#x: the logic reports %u wrong bytes, the first at %#x", at, rd(XS_BAD), rd(XS_BAD_AT));
    printf("refusals: an offset without an entry is refused; one wrong bit is found at its place\n");
}

int main(int argc, char **argv)
{
    unsigned mb = 128, rounds = 8, n_stops = 100;
    int thp = 0, only_quiet = 0, verify = 0;
    const char *uio = NULL, *keep = NULL;
    for (int i = 1; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : NULL;
        if (!strcmp(a, "--quiesce")) only_quiet = 1;
        else if (!strcmp(a, "--thp")) thp = 1;
        else if (!strcmp(a, "--verify")) verify = 1;
        else if (!strcmp(a, "--keep") && v) keep = argv[++i];
        else if (!strcmp(a, "--uio") && v) uio = argv[++i];
        else if (!strcmp(a, "--mb") && v) mb = (unsigned)atoi(argv[++i]);
        else if (!strcmp(a, "--rounds") && v) rounds = (unsigned)atoi(argv[++i]);
        else if (!strcmp(a, "--stops") && v) n_stops = (unsigned)atoi(argv[++i]);
        else if (!strcmp(a, "--mhz") && v) mhz = atof(argv[++i]);
        else { fprintf(stderr, "unknown or incomplete option %s; the head of shell_test.c explains all\n", a); return 2; }
    }
    if (mb < 4 || mb > 256 || mb % 2 || mhz <= 0) { fprintf(stderr, "--mb: an even number from 4 to 256\n"); return 2; }
    setvbuf(stdout, NULL, _IOLBF, 0);
    struct sigaction sa = {.sa_handler = on_signal};
    sigaction(SIGINT, &sa, NULL); sigaction(SIGTERM, &sa, NULL); sigaction(SIGHUP, &sa, NULL);
    signal(SIGBUS, on_bus_error);
    signal(SIGPIPE, SIG_IGN);                                       /* nobody may read the output any more: the end and its exit code stay the same */
    crc_init();
    if (crc_add(0, (const uint8_t *)"123456789", 9) != 0xCBF43926u) leave(2, "the CRC of this program is wrong");

    begin(uio);
    if (only_quiet) leave(0, "nothing is under way, the masters are stopped");
    measure_clock();
    uint32_t size = mb << 20;
    get_memory(keep ? mb / 2 : mb, thp, keep);                      /* mb / 2 chunks for the source, as many for the destination */
    table();
    if (keep) {
        if (!verify) {
            run("fill", XS_FILL, 0, 0, size, 0x6B656570);
            sync_range(0, size);
        }
        sync_range(0, size);
        long w = wrong_range(0, size, 0x6B656570);
        if (w >= 0) DIE("byte %#lx of the kept buffer is wrong for the processor", w);
        run("check", XS_CHECK, 0, 0, size, 0x6B656570);
        if (rd(XS_BAD)) DIE("%u bytes of the kept buffer are wrong for the logic", rd(XS_BAD));
        leave(0, "%s %u MiB, CRC %08x", verify ? "still there:" : "filled and kept:", mb, crc_range(0, size));
    }
    large(rounds, size);
    small(400, size);
    stops(n_stops, size);
    refusals(size);
    still_there();
    leave(0, "%u rounds of %u MiB, 400 small copies, %u stops, %s", rounds, mb, n_stops, kind);
}
