#include "Vattn_tile.h"
#include "stream.hpp"
#include <deque>

int main() {
    Vattn_tile t;
    t.job_valid = t.x_valid = t.blk_valid = t.p_valid = t.kd_valid = 0;
    t.kr_ready = t.y_ready = t.o_ready = 1;
    t.job_bank = t.x_bank = t.job_psum = t.job_addr = t.job_tag = 0;
    reset(t);
    uint32_t words[6];
    while (std::fread(words,sizeof words,1,stdin)) {
        const auto [att, rows, beats, outputs, c, k] = words;
        check(rows && rows<=8 && beats && beats<=128 && outputs && att<=1, "job size");
        auto x = receive<uint8_t>(rows*beats*64);
        auto lens = receive<uint8_t>(att ? outputs : 0);
        const unsigned blocks = att ? outputs : (outputs*beats+63)/64;
        auto w = receive<uint8_t>(blocks*4096);
        std::vector<int64_t> y(rows*(att ? 192 : outputs));
        std::deque<std::pair<unsigned,unsigned>> responses;
        unsigned beat=0, index=0, block=0, results=0;
        const unsigned total = rows*(att ? 48 : outputs);
        bool issued=false;
        t.cfg_c=c; t.cfg_k=k;
        t.job_att=att; t.job_tok=rows; t.job_beats=att ? 0 : beats; t.job_outs=att ? 0 : outputs;
        for (unsigned cycle=0; results<total; cycle++) {
            check(cycle < 5000+total*4+blocks*160, "attention timeout");
            t.x_valid=index<rows*beats && !t.x_busy;
            if (t.x_valid) {
                t.x_row=index/beats; t.x_addr=index%beats;
                std::memcpy(t.x_data.data(),x.data()+64*index,64);
            }
            t.job_valid = index==rows*beats && !issued;
            t.blk_valid = att && index==rows*beats && block<blocks;
            if (t.blk_valid) {
                t.blk_addr=block; t.blk_len=lens[block]; t.blk_last=block+1==blocks;
            }
            t.kd_valid=!responses.empty();
            if (t.kd_valid) {
                auto [addr,tag]=responses.front();
                t.kd_tag=tag;
                std::memcpy(t.kd_data.data(), w.data()+4096*addr+256*beat,256);
                if (++beat==16) { responses.pop_front(); beat=0; }
            }
            t.eval();
            if (t.kr_valid && t.kr_ready) {
                check(t.kr_addr < blocks,"out of range block");
                responses.push_back({t.kr_addr,t.kr_tag});
            }
            if (t.x_valid && t.x_ready) index++;
            if (t.job_valid && t.job_ready) issued=true;
            if (t.blk_valid && t.blk_ready) block++;
            if (t.o_valid) {
                check(att && t.o_row==results/48 && t.o_word==results%48 &&
                      t.o_last==(results+1==total), "attention order");
                for (unsigned j=0;j<4;j++) y[4*results+j]=(t.o_data>>(16*j)) & 65535;
                results++;
            }
            if (t.y_valid) {
                check(!att && t.y_row==results%rows && t.y_out==results/rows &&
                      t.y_last==(results+1==total), "matrix order");
                y[t.y_row*outputs+t.y_out]=int64_t(t.y_data<<12)>>12;
                results++;
            }
            tick(t);
        }
        check(issued && responses.empty(), "incomplete attention job");
        reply(y);
    }
    t.final();
}
