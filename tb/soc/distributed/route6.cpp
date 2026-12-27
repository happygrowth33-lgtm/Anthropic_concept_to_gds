#include "Vroute6.h"
#include "stream.hpp"

int main() {
    Vroute6 t;
    t.start=0;
    reset(t);
    uint32_t rows;
    while (std::fread(&rows,sizeof rows,1,stdin)) {
        check(rows && rows<=1024,"router size");
        auto x=receive<uint16_t>(24*rows);
        auto biases=receive<uint8_t>(24*3);
        std::memcpy(t.biases.data(),biases.data(),72);
        std::vector<uint32_t> out(rows*6);
        for (unsigned i=0;i<rows;i++) {
            std::memcpy(t.logits.data(),x.data()+24*i,48);
            t.start=1;
            tick(t);
            t.start=0;
            for (int k=0;!t.done;k++) {
                check(k<200,"top-six timeout");
                tick(t);
            }
            std::memcpy(out.data()+6*i,t.result.data(),24);
        }
        reply(out);
    }
    t.final();
}
