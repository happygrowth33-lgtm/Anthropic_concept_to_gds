// The two bridges as the bench sees them, whatever stands behind: the RTL with adapters and PHY models (vdut.h) or a stand-in in C++ (standin.h).
#pragma once
#include "ref.h"
struct Dut {
    // sockets of die d, rows 5, 6, 7 = index 0, 1, 2.   mo, so: out of the mesh into the bridge;   mi, si: out of the bridge into the mesh
    bool rst_n[2] = {}, mo_v[2][3] = {}, so_v[2] = {}, mi_r[2][3] = {}, si_r[2] = {};           // the bench writes
    bool mo_r[2][3] = {}, so_r[2] = {}, mi_v[2][3] = {}, si_v[2] = {};                          // the bridge writes
    u32 *mo_d[2][3] = {}, *so_d[2] = {}, *mi_d[2][3] = {}, *si_d[2] = {};
    bool lost_v[2] = {}, err[2] = {};                                   // report of a loss; an error bit is set
    u32 *lost_d[2] = {};                                                // {plane, header}
    int up[2] = {};                                                     // [0] upper, [1] lower module: words and packets may run
    // the way between the dies: pair 0 = upper module of die 0 and lower one of die 1, pair 1 = the other two
    bool linkerror[2] = {}, retrain[2] = {};
    int clocks = 2;                                                     // 0, 1: the dies; more: clocks of the modules
    virtual void clock(int k, bool level, u64 t) = 0;                   // an edge and all that follows from it, with the inputs as they were before
    virtual void settle() = 0;                                          // the inputs have changed
    virtual void note(Json &) {}                                        // numbers of its own
    virtual ~Dut() {}
};
