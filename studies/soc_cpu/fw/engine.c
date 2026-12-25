// Draft firmware of an expert-engine controller, compiled only: post the layer records of a step ahead of the stream.
#include "records.h"
void step(const layer_t *l, uint32_t layers, uint32_t count) {
    for (uint32_t i = 0; i < layers; i++, l++) {
        while (!ENGINE_ROOM) __asm__ volatile("wfi");
        ENGINE->w[0] = l->page | i << 22; ENGINE->w[1] = l->res; ENGINE->w[2] = 1 | (count + i) << 8; ENGINE->w[3] = 2 | 1u << 8;
    }
}
