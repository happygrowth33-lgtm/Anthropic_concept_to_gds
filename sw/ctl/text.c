// text.c: a few words over the serial line. Nobody waits long for it: with the line busy for LINE_LIMIT cycles the rest is dropped.
#include "ctl.h"
#define LINE_LIMIT 2000000u
static void put(char c) {
    u32 t = now();
    while (!(UART_STATE & 2)) if (now() - t > LINE_LIMIT) return;
    UART_DATA = (u8)c;
}
void say(const char *s) {
    while (*s) put(*s++);
}
void say_hex(const char *s, u32 v) {
    say(s);
    for (int i = 28; i >= 0; i -= 4) put("0123456789abcdef"[v >> i & 15]);
}
