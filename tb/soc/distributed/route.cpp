#include "Vrouter_top4.h"
#include "stream.hpp"

int main() {
    Vrouter_top4 t;
    t.cfg_exp_i=t.l_valid=t.l_last=0;
    t.cfg_bf16=t.r_ready=1;
    reset(t);
    uint32_t rows;
    while (std::fread(&rows,sizeof rows,1,stdin)) {
        check(rows && rows<=1024,"router size");
        auto x=receive<uint16_t>(40*rows);
        auto biases=receive<uint8_t>(40*3);
        std::vector<uint16_t> out(rows*8);
        unsigned index=0, got=0;
        for (unsigned cycle=0; got<rows*4; cycle++) {
            check(cycle<1000+rows*128,"router timeout");
            t.l_valid=index<rows*5;
            t.l_last=index/5+1==rows;
            if (t.l_valid) lanes(t.l_data,x.data()+8*index);
            t.eval();
            if (t.l_valid && t.l_ready) index++;
            auto re=t.b_re, addr=t.b_raddr;
            if (t.r_valid) {
                check(t.r_token==got/4 && t.r_slot==got%4 && t.r_last==(got+1==4*rows),"router order");
                out[2*got]=t.r_expert; out[2*got+1]=t.r_gate;
                got++;
            }
            tick(t);
            if (re) {
                check(addr<5,"router bias address");
                std::memcpy(t.b_rdata.data(), biases.data()+addr*24,24);
            }
        }
        reply(out);
    }
    t.final();
}
