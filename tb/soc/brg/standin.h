// Stand-in for two bridges and the link between them: a few queues, no circuit. The bench runs against it before the RTL is there, and FAULT = 1 .. plants
// mistakes in it that a circuit could have: run.py self shows that the bench sees each of them.
#pragma once
#include "dut.h"
struct StandIn : Dut {
    int fault = 0;
    u64 up_at = 0, lat = 60000;                                         // ps: the link carries nothing before; time over the link
    Rnd r{7};
    u32 bmo[2][3][67] = {}, bso[2][20] = {}, bmi[2][3][67] = {}, bsi[2][20] = {};
    struct Fly { u64 t; Pkt p; };
    std::deque<Pkt> in[2][3], small[2], out[2][3], outs[2];             // from the mesh by row; small packets for the other die; towards the mesh
    std::deque<Fly> way_m[2], way_s[2];                                 // by the die that sends
    double gone[2] = {};
    int turn[2] = {}, taken[2] = {}, lost_credit[2] = {};
    struct Use { bool busy = false; int place0 = 0; } use[2][32][32];
    static constexpr size_t LINK_M = 128, LINK_S = 128;

    StandIn() {
        for (int d = 0; d < 2; d++) {
            for (int i = 0; i < 3; i++) { mo_d[d][i] = bmo[d][i]; mi_d[d][i] = bmi[d][i]; }
            so_d[d] = bso[d]; si_d[d] = bsi[d];
        }
        if (const char *e = getenv("FAULT")) fault = atoi(e);
    }
    void settle() override {}
    void clock(int d, bool level, u64 t) override {
        if (!level) return;
        const int e = 1 - d;
        const bool up = t >= up_at;
        this->up[d] = up ? 3 : 0;
        // handshakes of this edge
        for (int i = 0; i < 3; i++) {
            if (mo_v[d][i] && mo_r[d][i]) {
                Pkt p; p.load(MEM, mo_d[d][i]);
                if (!(fault == 16 && !up)) in[d][i].push_back(p);                                       // 16: taken before the link is up, and forgotten
            }
            if (mi_v[d][i] && mi_r[d][i]) out[d][i].pop_front();
        }
        if (si_v[d] && si_r[d]) outs[d].pop_front();
        if (so_v[d] && so_r[d]) {
            Pkt p; p.load(SEC, so_d[d]);
            if (!p.hdr(FD(HDR_FAR)) || (fault == 13 && p.hdr(FD(HDR_KIND)) == KIND_ACK && p.addr(FD(A_ACK_WHAT)) == 0 && p.addr(FD(A_ACK_PLACE)) >= 96)) ack(d, p);    // 13: an ACK for the other die taken for an own one
            else small[d].push_back(p);
        }
        if (!rst_n[d]) return;
        // over the link
        gone[d] = std::min(2.0, gone[d] + 125.0 / 133);
        const bool jam = fault == 12 && outs[d].size() + out[d][0].size() + out[d][2].size() > 40;    // 12: a full side stops the other direction
        for (int k = 0; k < 3 && gone[d] >= 1 && up && !jam && way_m[d].size() + size_t(lost_credit[d]) < LINK_M; k++) {
            const int i = (turn[d] + k) % 3;
            if (in[d][i].empty()) continue;
            Pkt p = in[d][i].front(); in[d][i].pop_front();
            gone[d] -= 1; turn[d] = i + 1; k = 0;
            if (fault == 9 && r.one_in(2000)) continue;                                                // 9: a word is lost
            if (fault == 15 && r.one_in(40)) lost_credit[d]++;                                        // 15: a credit does not come back
            if (fault == 8 && r.one_in(1000)) p.w[r.below(64)] ^= 1u << r.below(32);                    // 8: one wrong bit
            way_m[d].push_back({t + lat, p});
            if (fault == 10 && r.one_in(2000)) way_m[d].push_back({t + lat, p});                       // 10: a word comes twice
        }
        for (int k = 0; k < 3 && !small[d].empty() && up && !jam && way_s[d].size() < LINK_S; k++) {
            Pkt p = small[d].front(); small[d].pop_front();
            if (fault == 11 && !small[d].empty() && r.one_in(50)) std::swap(p, small[d].front());      // 11: two packets change places
            if (fault == 17 && r.one_in(3000)) continue;                                               // 17: a small packet is lost
            way_s[d].push_back({t + lat, p});
        }
        // from the link into the mesh
        for (int k = 0; k < 2 && !way_m[e].empty() && way_m[e].front().t <= t; k++) {
            Pkt p = way_m[e].front().p;
            int row = 1;
            if (p.hdr(FD(HDR_KIND)) == KIND_HWR) {
                const int x = one(p.hdr(FD(HDR_XM))), y = one(p.hdr(FD(HDR_YM))), port = port_of(x, y);
                row = y < 6 ? 0 : 2;
                if (fault == 2 && y == 7) row = 0;                                                     // 2: half 1 taken for half 0
                int pl = -1;
                for (int i = 0; i < 32 && pl < 0; i++) if (!use[d][port][i].busy || (fault == 3 && r.one_in(200))) pl = i;       // 3: a place that is in use
                if (pl < 0) break;
                if (out[d][row].size() >= 8) break;
                use[d][port][pl] = {fault != 4, int(p.hdr(FD(HDR_PLACE)))};                            // 4: the place is free again at once
                p.hdr(FD(HDR_PLACE), u64(96 + pl));
            } else if (out[d][row].size() >= 8) break;
            p.hdr(FD(HDR_FAR), 0);
            if (fault == 14) p.hdr(FD(HDR_BAD), 0);                                                    // 14: bad is not carried
            out[d][row].push_back(p); way_m[e].pop_front();
        }
        for (int k = 0; k < 3 && !way_s[e].empty() && way_s[e].front().t <= t && outs[d].size() < 64; k++) {
            Pkt p = way_s[e].front().p; way_s[e].pop_front();
            if (fault != 1) p.hdr(FD(HDR_FAR), 0);                                                     // 1: far is not cleared
            outs[d].push_back(p);
        }
        // pins until the next edge
        for (int i = 0; i < 3; i++) {
            mo_r[d][i] = in[d][i].size() < 8 && (up || fault == 16);
            if ((mi_v[d][i] = !out[d][i].empty())) memcpy(mi_d[d][i], out[d][i].front().w, 67 * 4);
        }
        so_r[d] = small[d].size() < 64 && up;
        if ((si_v[d] = !outs[d].empty())) memcpy(si_d[d], outs[d].front().w, 20 * 4);
    }
    // a port of die d gives a place of the bridge back: tell the tile in the other die
    void ack(int d, const Pkt &a) {
        const int port = port_of(int(a.addr(FD(A_ACK_X))), int(a.addr(FD(A_ACK_Y))));
        if (port < 0) return;
        Use &u = use[d][port][a.addr(FD(A_ACK_PLACE)) & 31];
        u.busy = false;
        const Owner o = owner(u.place0);
        Pkt p; p.plane = SEC;
        p.hdr(FD(HDR_XM), 1ull << o.x); p.hdr(FD(HDR_YM), 1ull << (fault == 7 && o.y >= 8 ? o.y - 7 : o.y));                    // 7: wrong half
        p.hdr(FD(HDR_FAR), 1); p.hdr(FD(HDR_KIND), KIND_ACK);
        p.addr(FD(A_ACK_PLACE), u64(fault == 5 && r.one_in(500) ? o.i ^ 1 : o.i));                                              // 5: wrong place
        p.addr(FD(A_ACK_WHAT), fault == 6 ? 0 : 1);                                                                            // 6: "stored here"
        p.addr(FD(A_ACK_X), a.addr(FD(A_ACK_X))); p.addr(FD(A_ACK_Y), a.addr(FD(A_ACK_Y)));
        if (fault == 18 && r.one_in(2000)) return;                                                                             // 18: an ACK is lost
        small[d].push_back(p);
    }
};
