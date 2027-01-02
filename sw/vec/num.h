// num.h: numbers of 32 and of 16 bits, as the expert engine and the reference take them: nearest, ties to even; a number with exponent 0 is zero, a result below
// 2^-126 is +0, a result that is too large becomes the largest finite number.
#pragma once
#include "vec.h"
INLINE u32 clz(u32 v) { return (u32)__builtin_clz(v); }
INLINE u32 wide(u32 c) { return c & 0x7F80 ? c << 16 : 0; }                                                 // BF16 -> FP32
INLINE u32 narrow(u32 x) {                                                                                 // FP32 -> BF16
    const u32 c = (x + 0x7FFF + (x >> 16 & 1)) >> 16;
    return __builtin_expect((c & 0x7F80) == 0x7F80, 0) ? (c & 0x8000) | 0x7F7F : c;
}
INLINE u32 fadd(u32 a, u32 b) {                         // FP32 + FP32; neither is -0
    if (a << 1 < b << 1) { const u32 t = a; a = b; b = t; }
    if (!(b << 1)) return a;
    u32 ma = (a << 7 & 0x3FFFFFFF) | 0x40000000, mb = (b << 7 & 0x3FFFFFFF) | 0x40000000, m;
    i32 e = (i32)(a >> 23 & 255);
    const u32 d = (u32)e - (b >> 23 & 255);
    if (d) mb = d > 31 ? 1 : mb >> d | (mb << (32 - d) != 0);
    if ((i32)(a ^ b) >= 0) {
        m = ma + mb;
        if ((i32)m < 0) { m = m >> 1 | (m & 1); e++; }
    } else {
        m = ma - mb;
        if (!m) return 0;
        const u32 n = clz(m) - 1;
        m <<= n; e -= (i32)n;
        if (e <= 0) return 0;
    }
    const u32 r = ((u32)(e - 1) << 23) + ((m + 0x3F + (m >> 7 & 1)) >> 7);
    return (a & 0x80000000u) | (__builtin_expect(r >= 0x7F800000u, 0) ? 0x7F7FFFFFu : r);
}
