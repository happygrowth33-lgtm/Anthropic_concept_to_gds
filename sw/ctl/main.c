// main.c: start, commands of the box, what happens after a fault.
#include "ctl.h"
u32 now(void) { return cycles(); }
void feed(void) { WD_FEED = WD_KEY; }

void fail(u32 what, u32 where, u32 value) {
    u32 was = irq_off();
    volatile fault_t *f = &box.fault[box.n_faults & 15];
    f->what = what;
    f->where = where;
    f->value = value;
    f->step = box.step;
    box.n_faults++;
    irq_back(was);
}

// The answer of a node may stay away for good, because it is dead, or come too late, because the network is full: so the question is asked twice. After that the fault names
// node and register (`where`) and the step; who has asked ends what it does with this result.
extern u64 node_load(u32 address);              // crt0.S
u32 node_read(u32 address, u32 *value) {
    u64 r = node_load(address);
    *value = (u32)r;
    if (r >> 32) box.asked_again++;
    if (r >> 32 < 2) return E_NONE;
    fail(E_PKT, address, 1u << 5);              // as PKT_ERR says it
    return E_PKT;
}

static volatile u32 busy;                       // a command is running

// Exceptions, interrupts without a handler and the watchdog end here. The box keeps the reason; start code calls main(1) next.
void trap(u32 cause, u32 pc, u32 value) {
    if (value >> 20 == BUS >> 20) dma_ok = 0;   // nobody answers there: the way back must not go there again
    if (cause == 0x8000001Fu) {
        box.barks++;
        WD_STATE = 1;
        fail(E_WATCHDOG, pc, 0);
    } else fail(E_TRAP, pc, cause);
    u32 err = SYS_CONF & 1 ? PKT_ERR : 0;
    if (err) {
        PKT_ERR = err;
        fail(E_PKT, value, err);
    }
    say_hex("ctl: stopped by cause ", cause);
    say_hex(" at ", pc);
    say_hex(" value ", value);
    say("\n");
}

void irq_soft(void) __attribute__((interrupt("machine")));
void irq_soft(void) { SOFT_IRQ = 0; }           // the host rings: only the waking up counts

static void command(void) {
    u32 c = box.cmd, a[4], r = E_CMD;
    for (int i = 0; i < 4; i++) a[i] = box.arg[i];
    busy = 1;
    box.cmd = CMD_NONE;
    if (SYS_CONF & 1) {
        if (c == CMD_PLAY || c == CMD_LOAD || c == CMD_RAW) PKT_WINDOW = a[1];
        WIN_SYNC = 3;                           // what was read before may be old
    }
    switch (c) {
    case CMD_PLAY: r = play(a[0], a[2], a[3]); break;
    case CMD_LOAD: box.state = B_LOADS; r = load(a[0], a[2]); break;
    case CMD_FLASH_UP: r = flash_up(a[0]); break;
    case CMD_WANT: care_want(a[0], a[1], 1); r = E_NONE; break;
    case CMD_RAW:                               // the list may hold orders for pages
        if ((r = flash_ready(~0u))) break;
        box.orders = OPEN;
        r = play_raw(a[0], a[2]);
        break;
    case CMD_RESET: SYS_RESTART = 1; for (;;) { }
    default: break;
    }
    box.result = r;
    box.state = r ? B_FAILED : B_IDLE;
    busy = 0;
    box.done++;                                 // last: the host looks at this one
}

__attribute__((noreturn)) void main(u32 again) {
    u32 why = box.n_faults ? box.fault[(box.n_faults - 1) & 15].what : E_TRAP;
    if (!again) {
        u32 job = box.autorun == BOX_AUTO ? box.cmd : CMD_NONE, a[4];
        u32 open = SYS_RESTART >> 8 & 3 && box.magic == BOX_MAGIC ? box.orders : 0;     // the processor has started again, but not the readers of the flash
        for (int i = 0; i < 4; i++) a[i] = box.arg[i];
        for (volatile u32 *p = (volatile u32 *)&box; p < (volatile u32 *)(&box + 1); p++) *p = 0;
        for (int i = 0; i < 4; i++) box.arg[i] = a[i];
        box.cmd = job;
        box.orders = open;
        box.version = VERSION;
        box.magic = BOX_MAGIC;
        box.state = B_IDLE;
        say("ctl: ready\n");
    }
    WD_STATE = 3;
    TIMECMP_HI = 0xFFFFFFFFu;
    TIMECMP_LO = TIME_LO;
    TIMECMP_HI = TIME_HI;
    if (SYS_CONF & 1) {
        PKT_WATCH = 0;
        PKT_ERR = ~0u;
        WIN_AHEAD = 4;
        for (int i = 0; i < 18; i++) TX(i) = 0; // 16 words and the two of the extra field: random after power-up
        csr_set(mie, 1u << (16 + F_EVENT) | 1u << (16 + F_PKT_ERR));
    }
    for (u32 s = 0; s < (SYS_CONF >> 4 & 15); s++) PIN_HEAT(s) = 0xE;       // severe heat, CATTRIP, READY fallen
    UART_IRQ = 1;
    csr_set(mie, 1u << IRQ_SOFT | 1u << IRQ_TIMER | 1u << IRQ_UART | 1u << (16 + F_HEAT) | 1u << (16 + F_DROP));
    csr_set(mstatus, 8);
    if (again) {
        if (dma_ok) csr_set(mie, 1u << (16 + F_DMA));
        care_stop();                            // needs the interrupts
        box.state = B_FAILED;
        if (busy) {
            busy = 0;
            box.result = why;
            box.done++;
        }
    }
    for (;;) {
        feed();
        console();
        if (box.cmd) command();
        u32 was = irq_off();
        if (!box.cmd) wfi();                    // the timer looks in every millisecond
        irq_back(was);
    }
}
