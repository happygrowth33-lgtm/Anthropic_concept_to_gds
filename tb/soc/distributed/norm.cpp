#include "Vnorm_rope_unit.h"
#include "stream.hpp"

int main() {
    Vnorm_rope_unit t;
    t.cmd_valid=t.x_valid=t.gw_en=t.fw_en=t.cfg_exp_i=t.cmd_gain=t.cmd_tag=0;
    t.cmd_bf16=t.cmd_gain_same=t.cmd_e4m3=t.y8_ready=t.y4_ready=1;
    reset(t);
    uint32_t words[6];
    while (std::fread(words,sizeof words,1,stdin)) {
        const auto [rows, length, deps, plain, rope, pos]=words;
        check(rows && rows<=256 && length && length%8==0 && length<=7168, "vector size");
        const unsigned n=rows*length;
        auto x=receive<uint16_t>(n);
        auto gain=receive<uint16_t>(plain ? 0 : length);
        auto freq=receive<uint64_t>(rope ? 32 : 0);
        std::vector<uint8_t> codes(n);
        std::vector<uint8_t> fp4(length%16 ? 0 : n/16*9);
        t.cmd_beats=length/8-1; t.cmd_vecs=rows-1; t.cmd_deps=deps; t.cmd_plain=plain;
        t.cmd_rope=rope; t.cmd_pos=pos; t.cmd_fp4=!fp4.empty();
        if (!plain) for(unsigned i=0;i<length/8;i++){
            t.gw_en=1; t.gw_addr=i;
            std::memcpy(t.gw_data.data(),gain.data()+8*i,16);
            tick(t);
        }
        t.gw_en=0;
        if (rope) for (int i=0;i<16;i++) {
            t.fw_en=1; t.fw_addr=i;
            const uint64_t a=freq[2*i], b=freq[2*i+1];
            t.fw_data[0]=a; t.fw_data[1]=(a>>32)|(b<<4); t.fw_data[2]=b>>28;
            tick(t);
        }
        t.fw_en=0;
        unsigned at=0, e=0, f=0;
        bool issued=false;
        for (unsigned cycle=0; e<n || f<fp4.size(); cycle++) {
            check(cycle<2000+2*n,"normalization timeout");
            t.cmd_valid=!issued;
            t.x_valid=issued && at<n;
            if (t.x_valid) lanes(t.x_data, x.data()+at);
            t.eval();
            if (t.cmd_valid && t.cmd_ready) issued=true;
            if (t.x_valid && t.x_ready) at+=8;
            if (t.y8_valid) {
                check(e<n && t.y8_last==((e+8)%length==0),"vector FP8 order");
                std::memcpy(codes.data()+e, &t.y8_data, 8);
                e+=8;
            }
            if (t.y4_valid) {
                check(f<fp4.size() && t.y4_last==((f+9)%(length/16*9)==0),"vector FP4 order");
                std::memcpy(fp4.data()+f, t.y4_data.data(), 9);
                f+=9;
            }
            tick(t);
        }
        check(at==n,"normalization incomplete");
        reply(codes);
        reply(fp4);
    }
    t.final();
}
