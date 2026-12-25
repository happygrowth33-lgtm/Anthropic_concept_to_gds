// Records between the host, the controllers and the circuits (draft, see brief/notes_soc_cpu.md section 3). Sizes are checked by the compiler.
#pragma once
#include <stdint.h>
typedef struct { uint8_t op, flags; uint16_t tag; uint32_t request; uint64_t host_addr; uint32_t length, token_limit;
                 uint16_t model; uint8_t priority, sampling; uint16_t temperature, top_p; uint32_t rest[8]; } host_cmd_t;          // level A
typedef struct { uint32_t step, batch_lo; uint16_t batch_hi, tokens; uint8_t first, last; uint16_t flags;                          // level B
                 uint32_t model_lo; uint16_t model_hi, counter_base; uint32_t rest[10]; } step_t;
typedef struct { uint32_t request_pos; uint16_t blocks, flags; } token_t;                      // request 12, position 20
typedef struct { uint8_t program, set; uint16_t flags, layer, tokens; uint32_t page, res, w_base, kv_place, index_base;             // model table
                 uint8_t index_mode, choose; uint16_t window, gains; int8_t exp_i, exp_o; uint32_t rest[7]; } layer_t;
typedef struct { uint8_t op, group, wait, add; uint16_t wait_value, add_value; uint32_t block; uint16_t beats, outs;
                 uint32_t tag, dst, arg0, arg1; } op_t;                                          // one step of a layer program
typedef struct { uint32_t w[4]; } eng_layer_t;  // w0 page 22 | layer 10;  w1 res 24 | irq 1 | set 2;  w2 wait 6 | - 2 | value 16;  w3 add 6 | - 2 | value 8 | step tag 16
typedef struct { uint32_t w[4]; } tile_job_t;   // w0 tok 8 | tag 8 | beats 8 | bank 1 | psum 1 | att 1 | list in memory 1 | format 4;  w1 block 27;  w2 outs 16 | add 6 | - 2 | dst 8;  w3 wait 6 | - 2 | value 16
typedef struct { uint32_t w[4]; } vec_job_t;    // w0..w2[15:0] command of the unit, 80 bits;  w2[31:16] unit 8 | - 2 | add 6;  w3 wait 6 | - 2 | value 16
typedef struct { uint32_t w[8]; } dma_t;        // source 48, target 48, bytes 24, strides 24 24, repeats 16, listeners 16, wait 6 16, add 6 8 = 236 bits
_Static_assert(sizeof(host_cmd_t) == 64 && sizeof(step_t) == 64 && sizeof(token_t) == 8 && sizeof(layer_t) == 64 && sizeof(op_t) == 32, "sizes of the tables");
_Static_assert(sizeof(eng_layer_t) == 16 && sizeof(tile_job_t) == 16 && sizeof(vec_job_t) == 16 && sizeof(dma_t) == 32, "sizes of the jobs");
#define TILE(t)     ((volatile tile_job_t *)(0x21000000u + ((uint32_t)(t) << 12)))
#define TILE_ROOM(t) (*(volatile uint32_t *)(0x21000010u + ((uint32_t)(t) << 12)))
#define ENGINE      ((volatile eng_layer_t *)0x20000000u)
#define ENGINE_ROOM (*(volatile uint32_t *)0x20000010u)
#define COUNTER     ((volatile uint32_t *)0x23000000u)
