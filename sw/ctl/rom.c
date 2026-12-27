// rom.c: boot ROM, 4 KiB, no variables. It says a line, brings the program into RAM, checks it and starts it. Where the program comes from say the straps [3:0]:
//   0  somebody else puts it into RAM (debugger, or a loader over the serial line) and says so with GO in SYS_SCRATCH; the ROM waits for ever and feeds the watchdog
//   1  it stands in RAM already
//   2  HBM: compute die, own die, half 0, first bytes of the memory
//   3  register bus, slot 15: a store of the base die
// A program that is not whole is not started: the ROM says why, stops feeding the watchdog, so that `hang` goes up, and waits for a loader as in 0.
#include "hal.h"
#define GO 0x600DB007u

static void put(char c) {
    while (!(UART_STATE & 2)) { }
    UART_DATA = (u8)c;
}
static void say(const char *s) {
    while (*s) put(*s++);
}
static void hex(u32 v) {
    for (int i = 28; i >= 0; i -= 4) {
        u32 d = v >> i & 15;
        put((char)(d < 10 ? '0' + d : 'a' + d - 10));
    }
}

void rom_jump(u32 entry) __attribute__((noreturn));
static void start(void) __attribute__((noreturn));
static void start(void) {
    WD_FEED = WD_KEY;
    WD_STATE = 3;
    rom_jump(((volatile image_t *)(RAM_BASE + IMAGE_HEAD))->entry);
}

static u32 copy(volatile u32 *to, volatile const u32 *from, u32 ram) {     // -> 0: nothing that looks like a program
    volatile const image_t *h = (volatile const image_t *)((u32)from + IMAGE_HEAD);
    u32 n = h->bytes;
    if (h->magic != IMAGE_MAGIC || n > ram - 1024 || n < IMAGE_HEAD + sizeof(image_t) || (n & 3)) return 0;
    if (to != from) for (u32 i = 0; i < n / 4; i++) to[i] = from[i];
    return 1;
}
static u32 whole(volatile const u32 *p) {
    volatile const image_t *h = (volatile const image_t *)((u32)p + IMAGE_HEAD);
    u32 s = 0, n = h->bytes / 4, at = (IMAGE_HEAD + 8) / 4;
    for (u32 i = 0; i < n; i++) s = sum_step(s, i == at ? 0 : p[i]);
    return s == h->sum;
}

static void wait_for_loader(u32 feed) __attribute__((noreturn));
static void wait_for_loader(u32 feed) {
    SYS_SCRATCH = 0;
    say("ctl: waiting for a program\n");
    for (;;) {
        if (feed) WD_FEED = WD_KEY;
        if (SYS_SCRATCH != GO) continue;
        SYS_SCRATCH = 0;
        if (copy((volatile u32 *)RAM_BASE, (volatile u32 *)RAM_BASE, 1u << (SYS_CONF >> 8 & 31)) && whole((volatile u32 *)RAM_BASE)) start();
        say("ctl: bad program\n");
    }
}

void rom_fault(u32 cause, u32 pc, u32 value) {
    say("ctl: fault in the ROM, cause ");
    hex(cause);
    say(" at ");
    hex(pc);
    say(" value ");
    hex(value);
    put('\n');
    wait_for_loader(0);                            // the second limit of the watchdog calls the world outside
}

void rom_main(void) {
    u32 conf = SYS_CONF, ram = 1u << (conf >> 8 & 31), mode = conf >> 16 & 15;
    volatile u32 *to = (volatile u32 *)RAM_BASE, *from = to;
    say("ctl: boot, die ");
    put((char)('0' + (conf >> 20 & 1)));
    say(", way ");
    hex(mode);
    put('\n');
    if (mode == 0) wait_for_loader(1);
    if (mode == 2) {
        if (!(conf & 1)) mode = 15;
        else PKT_WINDOW = (conf >> 20 & 1) << 7;
        WIN_AHEAD = 4;
        from = (volatile u32 *)WINDOW;
    }
    if (mode == 3) from = (volatile u32 *)(BUS + 0xF00000u);
    if (mode > 3 || !copy(to, from, ram)) say("ctl: no program\n");
    else if (!whole(to)) say("ctl: bad program\n");
    else {
        say("ctl: ok\n");
        start();
    }
    wait_for_loader(0);
}
