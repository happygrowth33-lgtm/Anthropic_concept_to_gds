#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include "verilated.h"

// Simple blocking interface for issuing one ordered job at a time to RTL.
// All integer arrays on the wire are little endian.
inline void check(bool good, const char* msg) {
    if (!good) { std::fprintf(stderr, "RTL job failed: %s\n", msg); std::exit(2); }
}

template<class T>
std::vector<T> receive(size_t n) {
    std::vector<T> data(n);
    check(std::fread(data.data(), sizeof(T), n, stdin) == n, "short input");
    return data;
}

template<class T>
void reply(const std::vector<T>& data) {
    check(std::fwrite(data.data(), sizeof(T), data.size(), stdout) == data.size(), "short reply");
    std::fflush(stdout);
}

template<class T>
void tick(T& top) {
    top.clk = 1;
    top.eval();
    top.clk = 0;
    top.eval();
}

template<class T>
void reset(T& top) {
    top.rst_n = 0;
    top.clk = 0;
    top.eval();
    for (int i=0; i<32; i++) tick(top);
    top.rst_n = 1;
    for (int i=0; i<32; i++) tick(top);
}

// Eight BF16 words in the low bits of the corresponding 52-bit lanes.
template<class Port>
void lanes(Port& p, const uint16_t* x) {
    std::memset(p.data(),0,52);
    for (int i=0; i<8; i++) {
        const int b=52*i%32, n=52*i/32;
        p[n] |= uint32_t(x[i])<<b;
        if (b>16) p[n+1] |= x[i]>>(32-b);
    }
}
