// play.c: plays the table of a step: takes record after record from HBM, moves the numbers that change from step to step, waits for places, sends.
//
// Number of a step n: every step that is played gets the next one, also a step that is played again after a fault, because the counters of all nodes have
// moved on. A table whose records patch `flip` (state blocks that are read from one side and written to the other) must read the same side again: then the
// list `skip` brings all counters forward by one step without any work, and the repeated step has the number n + 2.
#include "ctl.h"
#define PLACE_LIMIT 250000000u                  // 0.5 s without a place, or without the end of a step: a node is dead
#define TRIES 3                                 // a bad step is played again so often, then the program stops

volatile u32 step_bad;
enum { OVER, TO_END, TO_QUIET };
static volatile u32 phase;                      // what WATCH waits for: the flash is quiet, then the end of the step
static table_t t;                               // head of the running table
static u32 at, n_end, n_quiet, with_care;
static volatile u32 t_over;                     // when the last step ended
static u32 token[2048];                         // events of the vector tiles, place T: {right 31, T 20+11, number 0+20}
static volatile u32 n_token;
typedef struct { u32 base, len, fbase, cap; } request_t;
static request_t req[2][64];

static u32 sleep_until(u32 last) {              // until phase <= last;  -> 0: it took too long
    u32 t0 = now();
    for (;;) {
        u32 was = irq_off(), more = phase > last;
        if (more) wfi();
        irq_back(was);
        if (!more) return 1;
        feed();
        if (now() - t0 > PLACE_LIMIT) return 0;
    }
}

static u32 wait_room(u32 q) {                   // -> 0: nothing came back for PLACE_LIMIT
    u32 t0 = now();
    box.waits++;
    while (!(TX_STATE >> q & 1)) {
        u32 was = irq_off();
        PKT_ROOMQ = q;
        csr_set(mie, 1u << 16);
        if (!(TX_STATE >> q & 1)) wfi();        // F0 only wakes, it has no handler
        csr_clear(mie, 1u << 16);
        irq_back(was);
        feed();
        if (now() - t0 > PLACE_LIMIT) return 0;
    }
    return 1;
}

// One record. Everything is in the 128 bytes at `a`; the first 64 go into the packet at once.
__attribute__((section(".text.hot"), noinline)) static u32 records(u32 a, u32 count, u32 n) {
    for (; count; count--, a += 128) {
        TX_TAKE = a;
        u32 w16 = R32(a + 64), w17 = R32(a + 68), q = w16 & 7;
        TX_XM = w17 & 0x3FF;
        TX_YM = w17 >> 10 & 0x1FFFF;
        for (u32 b = a + 72; b < a + 88; b += 4) {
            u32 p = R32(b);
            if (p >> 16) {
                u32 bit = p >> 4 & 31, mask = 0xFFFFu << bit;
                volatile u32 *w = &TX(p & 15);
                u32 v = *w;
                *w = (v & ~mask) | ((v + ((p >> 16) * n << bit)) & mask);
            }
        }
        if (!(TX_STATE >> q & 1) && !wait_room(q)) break;
        TX_SEND = K_REC << 28 | q;
        feed();
        if (w16 & 0x100) return count - 1;
    }
    return count;
}

u32 play_raw(u32 a, u32 n) {
    for (; n; n--, a += 128) {
        TX_TAKE = a;
        u32 w17 = RAW(a, 17);
        TX_XM = w17 & 0x800003FFu;
        TX_YM = w17 >> 10 & 0x1FFFF;
        TX_EXTRA(0) = RAW(a, 18);
        TX_EXTRA(1) = RAW(a, 19);
        TX_SEND = RAW(a, 16);
        feed();
    }
    return E_NONE;
}

static inline void watch(u32 per, u32 target) { PKT_WATCH = 1u << 31 | (target & 0xFFFF) << 6 | (per & 63); }

// The counter has reached its value. First the flash has nothing left to read: its window opens. Then the step is over.
__attribute__((section(".text.hot"))) void play_count_irq(void) {
    if (phase == TO_QUIET) {
        if (!(care_hot & 1)) DMA(DMA_WINDOW) = t.window;
        if (!(care_hot & 2)) DMA(DMA_WINDOW + 4) = t.window;
        phase = TO_END;
        watch(t.end, n_end);
        box.windows++;
    } else {
        PKT_WATCH = 0;
        t_over = now();
        phase = OVER;
    }
    (void)PKT_WATCH;                            // the line has fallen before the handler ends
}

// Events of the nodes, soc.md section 8; the event stands in RX until the handler drops it.
void play_event(u32 w0) {
    u32 w1 = RX(1), from = w0 >> 4 & 0x3FF;
    switch (w0 & 15) {
    case 1:                                     // the engine has met a page that could not be read
        step_bad |= 1;
        flash_miss((w1 >> 24 & 15) + ((from >> 4 & 31) == 8 ? 16 : 0), w1 & 0xFFFFFFu, w1 >> 28);
        break;
    case 2:
        if ((RX(2) >> 10 & 0xFFFF) != (box.step & 0xFFFF)) break;       // of a bad step that has been given up
        for (u32 i = 3; i < 16; i++) {
            u32 v = RX(i);
            if (v != ~0u) {
                token[v >> 20 & 0x7FF] = v;
                n_token++;
            }
        }
        break;
    case 5:                                     // the engine has seen a page whose block wants to be written again
        care_want((w1 >> 24 & 15) + ((from >> 4 & 31) == 8 ? 16 : 0), w1 >> 15 & 63, 0);
        break;
    default:
        step_bad |= 8;
        fail(E_TILE, from, w1);
    }
}

// Lengths, tokens and request tables after a good step. A half has its requests in places u = rho q + tau; on the chip T = {u[8:5], die, u[4:2], half, u[1:0]}.
static u32 place(u32 u, u32 half) {
    u32 s = t.shape, low = s & 7, tile = s >> 4 & 7, at_tile = low + (s >> 3 & 1), at_die = at_tile + tile;
    return (u & ~(~0u << low)) | half << low | (u >> low & ~(~0u << tile)) << at_tile | (s >> 7 & SYS_CONF >> 20 & 1) << at_die | u >> (low + tile) << (at_die + (s >> 7 & 1));
}
static void node_write(u32 half, u32 offset, u32 value) {       // to the attention tiles of a half and all vector tiles of this die
    TX(0) = value;
    TX_XM = t.holders[half] & 0x3FF;
    TX_YM = t.holders[half] >> 10;
    TX_SEND = K_REG << 28 | 1u << 18 | offset >> 2;
}
static void requests(u32 start) {
    u32 q = t.tokens >> 16 & 31;
    TX_EXTRA(0) = 15u << 10 | 6u << 4;
    TX_EXTRA(1) = 0;
    for (u32 h = 0; h <= (t.shape >> 15 & 1); h++)
        for (u32 rho = 0; rho < (t.shape >> 8 & 127); rho++) {
            request_t *r = &req[h][rho];
            u32 o = 0x400 + 0x400 * h + 16 * rho;
            if (start) {
                volatile u32 *from = (volatile u32 *)(t.requests + 1024 * h + 16 * rho);
                r->base = from[0], r->len = from[1], r->fbase = from[2], r->cap = from[3];
                node_write(h, o, r->base);
                node_write(h, o + 8, r->fbase);
            } else {
                if (!(r->len >> 31)) continue;
                u32 a = 1, u = rho * q, T = place(u, h);        // a: the draft in place a was right if place a - 1 says so
                while (a < q && token[place(u + a - 1, h)] >> 31) a++;
                token[T] = token[place(u + a - 1, h)];          // goes on from here
                box.tokens += a;
                u32 len = (r->len & 0x1FFFFF) + a;
                r->len = len | (len + q <= (r->cap & 0x7FF) << 10 ? 1u << 31 : 0);     // full: it stops, the host is asked
                r->cap = (r->cap & 0x7FF) | a << 16;
            }
            node_write(h, o + 4, r->len);
            node_write(h, o + 12, r->cap);
        }
    if (!start && t.numbers) {                  // whole lines: nothing has to be read before
        volatile u32 *to = (volatile u32 *)t.numbers;
        for (u32 i = 0; i < t.n_numbers; i++) to[i] = token[i] & 0xFFFFF;
        WIN_SYNC = 1;
    }
}

// The windows at the end of the steps may be too few for what the flash wants, or too short: page 0 of a block needs an erase and a program in one piece, 3.1 ms.
// Then the next step waits, the only way in which this program costs speed.
static void pause(void) {
    if (!t.pause || care_behind() <= t.may_wait) return;
    for (u32 s = 0; s < 2; s++) if (!(care_hot >> s & 1)) DMA(DMA_WINDOW + 4 * s) = t.pause;
    care_poll(0);
    while ((DMA(DMA_WINDOW) > t.lead || DMA(DMA_WINDOW + 4) > t.lead) && care_behind() > t.may_wait && !box.stop) feed();         // the work is done by the interrupts of the DMA
}

static u32 one_step(u32 n) {
    u32 t0 = now();
    step_bad = 0;
    n_token = 0;
    n_end = (n + 1) * (t.end >> 16);
    n_quiet = (n + 1) * (t.quiet >> 16);
    u32 r = flash_look();                       // a page that is ordered over a dead link never comes, and the step would never end
    if (r) return r;
    if (with_care) {                            // the step may have come sooner than the table thought
        for (u32 s = 0; s < 2; s++) if (DMA(DMA_WINDOW + 4 * s) > t.lead) DMA(DMA_WINDOW + 4 * s) = t.lead;
        care_poll(1);
    }
    phase = with_care && t.quiet >> 16 ? TO_QUIET : TO_END;
    watch(phase == TO_QUIET ? t.quiet : t.end, phase == TO_QUIET ? n_quiet : n_end);
    csr_set(mie, 1u << (16 + F_COUNT));
    TX_EXTRA(0) = 0;                            // of a packet sent before
    TX_EXTRA(1) = 0;
    if (n) box.late = now() - t_over;
    box.orders = OPEN;
    u32 left = records(at + 128, t.entries, n), sent = t.entries - left;
    box.records += sent;
    if (left || !(R32(at + 128 * sent + 64) & 0x100)) {         // it must end with the record that says "last"
        fail(left ? E_PLACES : E_TABLE, sent, TX_STATE);
        return left ? E_PLACES : E_TABLE;
    }
    u32 good = sleep_until(TO_END);
    if (good && with_care) flash_poll();        // nothing is read any more, so the links have counted everything
    if (good) good = sleep_until(OVER);
    csr_clear(mie, 1u << (16 + F_COUNT));
    if (!good) {
        PKT_WATCH = 0;
        fail(E_STEP, phase, COUNTER(phase == TO_QUIET ? t.quiet & 63 : t.end & 63));
        flash_look();                           // names a link that is the reason; it is not brought back, because its readers wait
        return E_STEP;
    }
    box.orders = 0;                             // all nodes have finished, so no reader waits any more
    if (t.tokens) {
        u32 w = now();
        while (n_token < (t.tokens & 0xFFF) && !step_bad) {
            u32 was = irq_off();
            if (n_token < (t.tokens & 0xFFF)) wfi();
            irq_back(was);
            feed();
            if (now() - w > PLACE_LIMIT) {
                fail(E_TOKENS, n_token, t.tokens);
                return E_TOKENS;
            }
        }
    }
    u32 e = t.errors ? COUNTER(t.errors) : 0;
    if (e) {
        COUNTER(t.errors) = 0;
        fail(E_TILE, ~0u, e);
        step_bad |= 8;
    }
    u32 c = now() - t0;
    box.step_cycles = c;
    if (c > box.step_worst) box.step_worst = c;
    return E_NONE;
}

u32 play(u32 table, u32 steps, u32 care) {
    u32 r = E_NONE, bad = 0;
    at = table;
    for (u32 i = 0; i < sizeof t / 4; i++) ((u32 *)&t)[i] = R32(table + 4 * i);
    if (t.magic != TABLE_MAGIC || !t.entries) {
        fail(E_TABLE, table, t.magic);
        return E_TABLE;
    }
    if (!t.shape) {
        t.shape = SHAPE_CHIP;
        t.holders[0] = 0x05Eu << 10 | 0x1FE;    // rows 1 to 4 and 6
        t.holders[1] = 0xF40u << 10 | 0x1FE;    // rows 8 to 11 and 6
        t.n_numbers = 2048;
    } else if (t.n_numbers > 2048 || (t.shape >> 8 & 127) > 64) {
        fail(E_TABLE, table, t.shape);
        return E_TABLE;
    }
    if ((r = flash_ready(~0u))) return r;       // before the list `setup`: it gives the engine its layers
    box.state = B_PLAYS;
    box.stop = 0;
    box.step = 0;
    with_care = care & 1;
    if (with_care) {
        care_start(t.care, t.share);
        flash_poll();                           // what the links have counted before this play is not the fault of its first step
    }
    PKT_WATCH = 0;
    box.orders = OPEN;                          // the layers for the engine are orders, too
    COUNTER(t.end & 63) = 0;                    // the steps begin at 0; the counters of the other nodes are set by the list `setup`
    if (t.quiet) COUNTER(t.quiet & 63) = 0;
    if (t.errors) COUNTER(t.errors & 63) = 0;
    play_raw(at + 128 * t.setup, t.setup_n);
    if (t.tokens) requests(1);
    for (u32 done = 0; !r && !box.stop && (!steps || done < steps);) {
        if (with_care && done) pause();
        r = one_step(box.step);
        box.step++;
        if (r) break;
        if (step_bad) {                         // nothing that a step writes is lost by doing it again
            fail(E_BAD_STEP, step_bad, bad);
            box.repeated++;
            if (++bad > TRIES) r = E_BAD_STEP;
            else if (t.skip_n) {
                play_raw(at + 128 * t.skip, t.skip_n);
                COUNTER(t.end & 63) += t.end >> 16;                             // this node's own, not in the list
                COUNTER(t.quiet & 63) += t.quiet >> 16;
                box.step++;
            }
            if (!r) r = flash_ready(~0u);       // what was wrong may have been a link
            continue;
        }
        bad = 0;
        done++;
        box.good++;
        flash_good();
        if (t.tokens) requests(0);
    }
    if (with_care) care_stop();
    return r;
}
