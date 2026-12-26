// common.c: what the ROM and the image share: check sums, tests that change nothing, the commands of the host. No variables, so that it fits into the ROM.
#include "hbf.h"

// The usual CRC-32, four bits at a time: some 100 cycles for a word, 4 ms for a full image at 200 MHz.
u32 crc32(const u32 *p, u32 words, u32 crc)
{
    static const u32 t[16] = { 0x00000000, 0x1DB71064, 0x3B6E20C8, 0x26D930AC, 0x76DC4190, 0x6B6B51F4, 0x4DB26158, 0x5005713C,
                               0xEDB88320, 0xF00F9344, 0xD6D6A3E8, 0xCB61B38C, 0x9B64C2B0, 0x86D3D2D4, 0xA00AE278, 0xBDBDF21C };
    crc = ~crc;
    while (words--) {
        crc ^= *p++;
        for (int i = 0; i < 8; i++) crc = crc >> 4 ^ t[crc & 15];
        if (!(words & 1023)) WD_FEED = WD_KEY;
    }
    return ~crc;
}

u32 channel(u32 c, u32 a, u32 *v)
{
    M_BAD = 7;
    *v = CHAN(c, a);
    return !(M_BAD & 7);
}

u32 image_good(void)
{
    const u32 *w = (const u32 *)RAM_BASE;
    u32 fw = M_FW, most = 1u << ((SYS_CONF >> 8 & 31) - 1), active = fw >> 6 & 1;
    if (!(fw >> (4 + active) & 1) || w[0] != IMAGE_MAGIC || w[1] < 32 || w[1] > most || (w[1] & 3)) return 0;
    return crc32(w, w[1] / 4 - 1, 0) == w[w[1] / 4 - 1];
}

// Returns the tests that failed.
u32 bus_test(u32 which)
{
    u32 bad = 0, v, first[2] = { 0, 0 }, any = 0;
    if ((which & T_ROM) && crc32((const u32 *)ROM_BASE, 1023, 0) != ((const u32 *)ROM_BASE)[1023]) bad |= T_ROM;
    if ((which & T_IMAGE) && (M_FW >> 4 & 3) && !image_good()) bad |= T_IMAGE;
    if ((which & T_SENSORS) && M_SILENT) bad |= T_SENSORS;
    for (u32 c = 0, on = M_RUN & M_ON; on; c++, on >>= 1) {
        if (!(on & 1)) continue;
        if (which & T_CHANNELS)                                 // all channels are the same circuit: the same number, the same geometry
            for (u32 i = 0; i < 2; i++) {
                if (!channel(c, i ? A_GEO : A_VID, &v)) bad |= T_CHANNELS;
                if (!(any >> i & 1)) { any |= 1u << i; first[i] = v; }
                if (v != first[i] || !v) bad |= T_CHANNELS;
            }
        if ((which & T_SCRATCH) && (M_CTL & 8)) {               // every wire of the way both ways; the word of the host comes back at the end
            u32 old, ok = channel(c, A_SCRATCH, &old);
            for (u32 i = 0; i < 4 && ok; i++) {
                u32 x = (i & 2 ? 0x0F0F00FFu : 0x55555555u) ^ -(i & 1);
                CHAN(c, A_SCRATCH) = x;
                ok = channel(c, A_SCRATCH, &v) && v == x;
            }
            CHAN(c, A_SCRATCH) = old;
            if (!ok) bad |= T_SCRATCH;
        }
        WD_FEED = WD_KEY;
    }
    return bad;
}

void command(u32 version, u32 (*more)(u32 cmd, u32 arg, u32 *data))
{
    u32 cmd = HOST(H_CMD), arg = HOST(H_ARG), data = 0, ans = ANS_OK;
    M_BAD = 7;
    switch (cmd & 255) {
    case CMD_PING: data = version; break;
    case CMD_PEEK: data = R32(MCU + (arg & 0xFFFFFC)); break;
    case CMD_POKE: R32(MCU + (cmd >> 8 & 0xFFFFFC)) = arg; break;
    case CMD_TEST: data = bus_test(arg ? arg : T_ROM | T_IMAGE | T_CHANNELS | T_SENSORS); HOST(H_TEL + W_TEST) = data; break;
    default:       ans = more ? more(cmd, arg, &data) : (u32)ANS_UNKNOWN;
    }
    if ((cmd & 255) != CMD_TEST && (M_BAD & 7)) ans = ANS_FAILED;
    HOST(H_DATA) = data;
    HOST(H_ANS) = ans;                          // last: the host waits for it
}

void every_round(u32 version)
{
    WD_FEED = WD_KEY;
    HOST(H_TEL + W_VERSION) = version;
    HOST(H_TEL + W_BEATS)++;
    HOST(H_TEL + W_RUN) = M_FATAL << 16 | M_RUN;
    HOST(H_TEL + W_HEAT) = M_HEAT;
    HOST(H_TEL + W_IRQ) = M_IRQ;
}
