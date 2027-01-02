// mem_conv alone: every scale with every code of both conversions, in every place of the word. The other 15 scales of the word are different ones, so a wrong wire shows.
#include "Vmem_conv.h"
#include "ref.h"
int main(int argc, char **argv) {
    const Opt o(argc, argv);
    const int plant = int(o.i("plant", 0));                             // 1: a mistake in the table that it is compared with
    VerilatedContext ctx;
    Vmem_conv d(&ctx);
    Conv want = CONV;
    if (plant) want.tab[2][137][7] ^= 1;
    Faults bad;
    bad.show = 8;
    std::vector<u8> met(3 * 256 * 16 * 256);
    u64 n = 0;
    Rnd r(u64(o.i("seed", 1)));
    for (int conv = 1; conv < 3; conv++) for (int s = 0; s < 256; s++) for (int turn = 0; turn < 16; turn++) {
        u8 sc[16], num[256];
        const int step = 1 + 2 * int(r.below(64));
        for (int i = 0; i < 16; i++) sc[i] = u8(s + i * step);
        for (int k = 0; k < 256; k++) num[k] = u8((k + turn + (k >> 4) * 5) & 15);
        if (conv == 2) for (int i = 8; i < 16; i++) sc[i] = u8(r.next());               // not used
        d.two = conv == 2;
        for (int i = 0; i < 4; i++) memcpy(&lane(d.s)[i], sc + 4 * i, 4);
        u8 c[128];
        for (int k = 0; k < 128; k++) c[k] = u8(num[2 * k] | num[2 * k + 1] << 4);
        memcpy(lane(d.c), c, 128);
        d.eval();
        const u8 *out = reinterpret_cast<const u8 *>(lane(d.d));
        for (int k = 0; k < 256; k++) {
            const int sv = sc[conv == 1 ? k / 16 : k / 32], w = want.tab[conv][sv][num[k]];
            met[size_t(((conv * 256 + sv) * 16 + num[k]) * 256 + k)] = 1;
            n++;
            if (out[k] != w) { char t[160]; snprintf(t, sizeof t, "conv %d scale %02X code %X at number %d: %02X, wanted %02X", conv, sv, num[k], k, out[k], w); bad.add(0, "conversion", t); }
        }
    }
    u64 pairs = 0, places = 0;
    for (int conv = 1; conv < 3; conv++) for (int i = 0; i < 4096; i++) { int m = 0; for (int k = 0; k < 256; k++) m += met[size_t((conv * 4096 + i) * 256 + k)]; pairs += m > 0; places += u64(m); }
    if (pairs != 8192) bad.add(0, "coverage", "not every pair was there");
    Json j;
    j.t("mode", "mem_conv").n("numbers", double(n)).n("pairs", double(pairs)).n("pairs_x_places", double(places)).n("faults", double(bad.sum())).t("first", bad.first).n("plant", plant).end();
    return bad.sum() != 0;
}
