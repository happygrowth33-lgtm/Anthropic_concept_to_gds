// A stand-in for mem_node + mem_end + HBM: does what soc.md asks for in the simplest way, on one clock, with invented delays. The bench is tried on it before there is RTL,
// and the faults planted here (fault = 1 ..) show what the bench sees: `python tb/soc/mem/run.py stand fault=3`.
#pragma once
#include "ref.h"
#include "world.h"

struct Stand {
    Pins &p;
    Rnd r;
    Shape z;
    int fault = 0, lat_lo = 100, lat_hi = 300, way = 40;
    explicit Stand(Pins &pins, u64 seed, Shape s) : p(pins), r(seed ^ 0x57A4D), z(s) {}
    typedef std::array<u8, WB> Word;
    std::unordered_map<u32, Word> hbm;
    Word &cell(u32 a) { auto [i, fresh] = hbm.try_emplace(a); if (fresh) blank(a, i->second.data()); return i->second; }
    u64 c = 0;
    // writes on their way to the memory
    struct W { u64 due; u32 word; Word d; int mask; u32 ack[2]; bool acked; };
    std::deque<W> wq;
    struct Coll { Word d; int have = 0; } coll[8][16];
    std::deque<std::array<u32, 2>> acks;
    // fields
    struct F { u32 word, words, place, xm, ym; int kind, conv; bool far; u64 came; };
    std::deque<F> fq;
    int count[32768] = {};
    std::unordered_map<u32, u32> regs;
    struct B { u64 due; std::vector<F> f; bool have = false; Word w[16]; };
    std::deque<B> bq;                                                   // blocks that are being read
    struct O { std::array<u32, MWW> mem; std::array<u32, SWW> sec; bool second; };
    std::deque<std::array<u32, MWW>> mo;
    std::deque<std::array<u32, SWW>> so;
    int reads = 0;
    u32 half = 0;

    static void head(u32 *d, int lsb, int kind, u32 xm, u32 ym, bool far, u32 addr) {
        u32 h[4] = {};
        put(h, HDR_XM_LSB, HDR_XM_W, xm); put(h, HDR_YM_LSB, HDR_YM_W, ym); put(h, HDR_FAR_LSB, 1, far); put(h, HDR_ADDR_LSB, HDR_ADDR_W, addr); put(h, HDR_KIND_LSB, HDR_KIND_W, u32(kind));
        put(d, lsb, 32, h[0]); put(d, lsb + 32, HS - 32, h[1]);
    }
    void push_ack(u32 x, u32 y, bool far, u32 place) {                  // place: bit 8 says that it is the host's
        std::array<u32, SWW> d{};
        head(d.data(), SDATA + SX, KIND_ACK, 1u << x, 1u << y, far, (place & 255) | u32(z.px) << A_ACK_X_LSB | u32(z.py) << A_ACK_Y_LSB | u32(far && fault != 22) << A_ACK_QUEUE_LSB | u32(place >> 8 && fault != 27) << (A_ACK_QUEUE_LSB + 1));
        so.push_back(d);
        if (fault == 1 && r.one_in(500)) so.push_back(d);                                                                       // an ACK twice
    }
    void take_write(u32 word, const u8 *d, int mask, u32 x, u32 y, bool far, u32 place) {
        W w{c + u64(way) + u64(wq.size()), word, {}, mask, {x | y << 8 | u32(far) << 16, place}, false};
        memcpy(w.d.data(), d, WB);
        if (fault == 2 && r.one_in(20)) { push_ack(x, y, far, place); w.acked = true; }                                         // the ACK leaves before the word is stored
        if (fault == 3 && r.one_in(2000)) return;                                                                               // a write is lost
        if (fault == 25 && mask != 15) { Word o = cell(word); for (int q = 0; q < 4; q++) if (mask >> q & 1) memcpy(o.data() + q * QB, d + q * QB, QB); w.d = o; w.mask = 15; }      // a quarter goes into a copy of the word that others may write meanwhile
        W late{};
        if (fault == 26 && mask == 15) for (size_t i = 0; i < wq.size(); i++) if (wq[i].word == word && wq[i].mask != 15) {     // the same, but only a whole word gets lost
            late = wq[i];
            Word o = cell(word);
            for (int q = 0; q < 4; q++) if (late.mask >> q & 1) memcpy(o.data() + q * QB, late.d.data() + q * QB, QB);
            late.d = o; late.mask = 15;
            wq.erase(wq.begin() + long(i));
            break;
        }
        wq.push_back(w);
        if (late.mask) { late.due = w.due; wq.push_back(late); }
    }
    void rise() {
        c++;
        // ---- in
        if (p.mo_v) {
            const u32 word = u32(get(p.mo_d, MD + HDR_ADDR_LSB, HDR_ADDR_W)), pl = u32(get(p.mo_d, MD + HDR_PLACE_LSB, HDR_PLACE_W));
            u32 x, y;
            const u32 n = u32(z.rows * z.cols), nc = u32(z.cols);
            if (pl < 2 * n) { x = pl % nc + 1; y = u32(z.y0[pl / n]) + pl % n / nc; }
            else if (pl < 2 * n + 4 * nc) { x = (pl - 2 * n) / 4 + 1; y = u32(z.vec_y); }
            else { x = 9; y = u32(z.vec_y); }
            u8 d[WB];
            memcpy(d, p.mo_d, WB);
            if (fault == 4 && pl == 77) x = 1;                                                                                  // one place has the wrong node
            take_write(word, d, 15, x, y, false, pl);
        }
        if (p.so_v) {
            const int kind = int(get(p.so_d, SDATA + SX + HDR_KIND_LSB, HDR_KIND_W));
            if (kind == KIND_HWQ) {
                u32 e[2] = {u32(get(p.so_d, SDATA, 32)), u32(get(p.so_d, SDATA + 32, 32))};
                const u32 q = u32(get(e, X_HWQ_QUARTER_LSB, 2)), k = u32(get(e, X_HWQ_COLL_LSB, 3)), pl = u32(get(e, X_HWQ_CPLACE_LSB, 4));
                const bool single = get(e, X_HWQ_SINGLE_LSB, 1);
                Coll &w = coll[k][fault == 5 ? pl & 7 : pl];                                                                    // words 8 apart share a place of the collector
                memcpy(w.d.data() + q * QB, p.so_d, QB);
                w.have |= 1 << q;
                if (single || w.have == 15) {
                    take_write(u32(get(p.so_d, SDATA + SX + HDR_ADDR_LSB, HDR_ADDR_W)), w.d.data(), single && fault != 6 ? 1 << q : 15,         // 6: a single quarter overwrites the word
                               u32(get(e, X_HWQ_X_LSB, 4)), u32(get(e, X_HWQ_Y_LSB, 5)), get(e, X_HWQ_FAR_LSB, 1), pl | u32(k == 6) << 8);
                    w.have = 0;
                }
            }
            if (kind == KIND_REG) {
                const u32 ad = u32(get(p.so_d, SDATA + SX + HDR_ADDR_LSB, HDR_ADDR_W)), off = ad & 0x3FFFF, x = u32(get(p.so_d, SDATA, 4)), y = u32(get(p.so_d, SDATA + 4, 5)), st = u32(get(p.so_d, SDATA + 10, 4));
                if (ad >> A_REG_OP_LSB & 1) { for (int b = 0; b < 4; b++) if (st >> b & 1) regs[off] = (regs[off] & ~(255u << 8 * b)) | (u32(get(p.so_d, 0, 32)) & 255u << 8 * b); }
                else {
                    std::array<u32, SWW> d{};
                    d[0] = regs[off];
                    head(d.data(), SDATA + SX, KIND_REG, 1u << x, 1u << y, false, (ad & ~(3u << A_REG_OP_LSB)) | 2u << A_REG_OP_LSB);
                    so.push_back(d);
                }
            }
            if (kind == KIND_REQ) {
                u32 f[2] = {u32(get(p.so_d, 64 * (z.px - 1), 32)), u32(get(p.so_d, 64 * (z.px - 1) + 32, 32))}, e[2] = {u32(get(p.so_d, SDATA, 32)), u32(get(p.so_d, SDATA + 32, 32))};
                if (get(f, F_REQ_FIELD_VALID_LSB, 1) || (fault == 7 && r.one_in(50))) {                                         // the valid bit is not looked at
                    F q{u32(get(f, F_REQ_FIELD_WORD_LSB, 25)), u32(get(f, F_REQ_FIELD_WORDS_LSB, 4)) + 1, u32(get(f, F_REQ_FIELD_PLACE_LSB, 17)), u32(get(e, X_REQ_RXM_LSB, 10)), u32(get(e, X_REQ_RYM_LSB, 17)),
                        int(get(e, X_REQ_RKIND_LSB, 2)), int(get(e, X_REQ_CONV_LSB, 2)), bool(get(e, X_REQ_RFAR_LSB, 1)), c};
                    const int m = int(get(e, X_REQ_MEMBERS_LSB, 7)), g = int(get(f, F_REQ_FIELD_GIDX_LSB, 15));
                    if (!m) fq.push_back(q);
                    else if (++count[fault == 8 ? g & 0x3FF : g] >= (fault == 9 && m > 40 ? m - 1 : m)) { count[fault == 8 ? g & 0x3FF : g] = 0; fq.push_back(q); }       // 8: counters shared; 9: one too early
                }
            }
        }
        // ---- the ring link: stored and read at once
        p.hw_r = r.chance(.8); p.hr_r = p.hw_r && r.chance(.9);
        // ---- the memory
        while (!wq.empty() && wq.front().due <= c) {
            W &w = wq.front();
            Word &m = cell(w.word);
            for (int q = 0; q < 4; q++) if (w.mask >> q & 1) memcpy(m.data() + q * QB, w.d.data() + q * QB, QB);
            if (!w.acked) push_ack(w.ack[0] & 255, w.ack[0] >> 8 & 255, w.ack[0] >> 16 & 1, w.ack[1]);
            wq.pop_front();
        }
        if (!fq.empty() && bq.size() < 32) {
            F f = fq.front();
            fq.pop_front();
            B *same = nullptr;
            for (auto &b : bq) if (b.f[0].word >> 4 == f.word >> 4 && (fault == 10 || !b.have)) same = &b;                      // 10: joins a block that has been read already
            if (same && int(same->f.size()) < 8) same->f.push_back(f);
            else { bq.push_back({}); bq.back().due = c + u64(r.range(lat_lo, lat_hi)); bq.back().f.push_back(f); reads++; }
        }
        for (auto &b : bq) if (!b.have && b.due <= c) { b.have = true; for (u32 i = 0; i < 16; i++) b.w[i] = cell((b.f[0].word & ~15u) + i); }
        if (mo.size() < 20) for (size_t i = 0; i < bq.size(); i++) if (bq[i].have && bq[i].due + u64(way) <= c) {
            for (auto &f : bq[i].f) out(f, bq[i].w);
            bq.erase(bq.begin() + long(i));
            break;
        }
        // ---- out: a word that waits stays
        if (p.mi_v && p.mi_r) p.mi_v = false;
        if (p.si_v && p.si_r) p.si_v = false;
        if (!p.mi_v && !mo.empty()) {
            size_t k = 0;
            if (fault == 11 && mo.size() > 1 && r.one_in(300)) k = 1;                                                           // two words change places
            memcpy(p.mi_d, mo[k].data(), sizeof p.mi_d); mo.erase(mo.begin() + long(k)); p.mi_v = true;
        } else if (fault == 12 && p.mi_v && r.one_in(200)) p.mi_d[3] ^= 1;                                                      // a waiting word changes
        if (!p.si_v && !so.empty()) { memcpy(p.si_d, so.front().data(), sizeof p.si_d); so.pop_front(); p.si_v = true; }
    }
    void out(const F &f, const Word *w) {
        Field g;                                                        // only for the addresses of the answers
        g.rkind = f.kind; g.place = f.place;
        const u32 base = f.word & ~15u;
        const int n = int(f.words) * (f.kind == R_HRD ? 4 : f.conv ? 2 : 1);
        for (int i = 0; i < n; i++) {
            u32 addr = g.addr(i);
            if (fault == 13 && f.kind == R_OPR && (f.place >> A_OPR_LAY_LSB & 3) == 1) addr = f.place + (u32(4 * i) << A_OPR_ROW_LSB);      // rows of layout 1 count by 4
            if (fault == 14 && f.kind == R_VEC) addr = (f.place & ~511u) | ((f.place + u32(i)) & 511);                          // the word counts in 9 bits only
            u32 xm = f.xm, ym = f.ym;
            if (fault == 15 && (ym & (ym - 1)) && r.one_in(50)) ym &= ym - 1;                                                   // one row of a group is missing
            if (f.kind == R_HRD) {
                std::array<u32, SWW> d{};
                memcpy(d.data(), w[(f.word & 15) + u32(i) / 4].data() + (i % 4) * QB, QB);
                head(d.data(), SDATA + SX, KIND_HRD, xm, ym, f.far && fault != 16, addr);                                       // 16: the answer for the other die stays here
                so.push_back(d);
                continue;
            }
            std::array<u32, MWW> d{};
            u8 *o = reinterpret_cast<u8 *>(d.data());
            if (!f.conv) memcpy(o, w[(f.word & 15) + u32(i)].data(), WB);
            else for (u32 k = 0; k < 256; k++) {                        // written another way than in ref.h: number by number of the block
                const u32 code = f.word + u32(i / 2), first = f.conv == 1 ? 2 : 1, num = (code - base - first) * 512 + u32(i % 2) * 256 + k;
                const u32 sb = num / (f.conv == 1 ? 16u : 32u), byte = first * 256 + num / 2;
                const u8 s = w[sb / 256][sb % 256], b = w[byte / 256][byte % 256], nib = num % 2 ? b >> 4 : b & 15;
                o[k] = CONV.tab[f.conv][s][nib];
                if (fault == 17 && f.conv == 2 && s < 118 && nib) o[k] = 0;                                                     // small results of conv 2 are cut to zero
                if (fault == 18 && f.conv == 1 && (s & 127) == 0x7F && nib % 8 == 2) o[k] = 0x7F;                               // NaN comes through
                if (fault == 19 && num % 512 > 504 && first == 2 && code - base == 15) o[k] ^= 1;                               // the end of the block is wrong
            }
            head(d.data(), MD, f.kind == R_BLK ? KIND_BLK : f.kind == R_OPR ? KIND_OPR : KIND_VEC, xm, ym, false, addr);
            put(d.data(), MD + HDR_PLACE_LSB, HDR_PLACE_W, u32(fault == 24 ? f.conv && i < 2 ? 1 : i == 0 : i == 0) << 9 | u32(z.py) << 4 | u32(z.px));     // 24: both words of the first code word say `first`
            mo.push_back(d);
            if (fault == 20 && r.one_in(3000)) mo.push_back(d);                                                                 // a word twice
            if (fault == 21 && r.one_in(3000)) mo.pop_back();                                                                   // a word is lost
        }
    }
    // as rtl.h: one cycle of the node with everything that belongs to it
    u64 t = 1000;
    void start() {}
    struct H { u64 due; Word d; };
    std::deque<H> hq;
    void cycle(World &w) {
        t += 1000;
        if (p.hd_v) {}
        const bool wr = p.hw_v && p.hw_r, rd = p.hr_v && p.hr_r;
        const u32 wa = p.hw_a, ra = p.hr_a;
        Word d; memcpy(d.data(), p.hw_d, WB);
        w.sample_ring(t); w.sample(t);
        if (wr && !(fault == 23 && r.one_in(400))) cell(wa) = d;                                                                // 23: a word of the ring is lost
        if (rd) hq.push_back({c + 50, cell(ra)});
        rise();
        p.hd_v = !hq.empty() && hq.front().due <= c;
        if (p.hd_v) { memcpy(p.hd_d, hq.front().d.data(), WB); hq.pop_front(); }
        w.drive(); w.drive_ring();
    }
    void end(World &) {}
    void report(Json &j) { j.n("blocks_read", reads).n("fault", fault); }
};
static constexpr int STAND_FAULTS = 27;
