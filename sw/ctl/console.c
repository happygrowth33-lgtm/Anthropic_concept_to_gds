// console.c: a few commands over the serial line, for the first days of a chip. A line ends with return. All numbers are hexadecimal.
//   s  state      f  the last faults      x  stop after this step      r address  read a word      w address value  write a word      k channel block  rewrite a block
#include "ctl.h"
static volatile char line[40];
static volatile u32 fill, ready;

void irq_uart(void) __attribute__((interrupt("machine")));
void irq_uart(void) {
    u32 d;
    while ((d = UART_DATA) >> 31) {
        char c = (char)d;
        if (ready) continue;
        if (c == '\r' || c == '\n') {
            line[fill] = 0;
            ready = 1;
            fill = 0;
            if (line[0] == 'x') box.stop = 1;               // counts at once, also while a table is played
        } else if (fill < sizeof line - 1) line[fill++] = c;
    }
}

static u32 number(u32 *i) {
    u32 v = 0;
    while (line[*i] == ' ') ++*i;
    for (;; ++*i) {
        u32 c = (u32)line[*i] | 32, d = c >= 'a' && c <= 'f' ? c - 'a' + 10 : c - '0';
        if (line[*i] == 0 || d > 15) return v;
        v = v << 4 | d;
    }
}

void console(void) {
    if (!ready) return;
    u32 i = 1, a, b;
    switch (line[0]) {
    case 's':
        say_hex("state ", box.state);
        say_hex(" step ", box.step);
        say_hex(" good ", box.good);
        say_hex(" repeated ", box.repeated);
        say_hex(" faults ", box.n_faults);
        say_hex(" lost ", box.lost);
        say_hex(" blocks ", box.blocks);
        say_hex(" behind ", box.behind);
        break;
    case 'f':
        for (u32 k = box.n_faults > 16 ? box.n_faults - 16 : 0; k < box.n_faults; k++) {
            say_hex("fault ", box.fault[k & 15].what);
            say_hex(" at ", box.fault[k & 15].where);
            say_hex(" value ", box.fault[k & 15].value);
            say_hex(" step ", box.fault[k & 15].step);
            say("\n");
        }
        break;
    case 'r':
        a = number(&i) & ~3u;
        say_hex("", a);
        if (a >> 30 != 1) b = R32(a);
        else if (node_read(a, &b)) {
            say(": no answer");
            break;
        }
        say_hex(": ", b);
        break;
    case 'w':
        a = number(&i) & ~3u;
        b = number(&i);
        R32(a) = b;
        say("ok");
        break;
    case 'k':
        a = number(&i);
        b = number(&i);
        care_want(a, b, 1);
        say("ok");
        break;
    case 'x': say("stops"); break;
    case 0: break;
    default: say("s f x r w k");
    }
    say("\n");
    ready = 0;
}
