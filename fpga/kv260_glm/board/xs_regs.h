/* Registers of the shell's trial image (rtl/shell/xs_copy.sv). Byte offsets, 32-bit accesses only. */
#ifndef XS_REGS_H
#define XS_REGS_H
#define XS_ID_VALUE 0x58533031u /* "XS01" */
#define XS_CHUNK_LG 21          /* 2 MiB */
#define XS_ENTRIES 256u
enum {
    XS_ID = 0x00, XS_SHAPE = 0x04, XS_CMD = 0x08, XS_STOP = 0x0C, XS_STATUS = 0x10, XS_ERROR = 0x14, XS_MODE = 0x18, XS_SRC = 0x1C, XS_DST = 0x20,
    XS_LEN = 0x24, XS_SEED = 0x28, XS_LIMIT = 0x2C, XS_CRC_RD = 0x30, XS_CRC_WR = 0x34, XS_BAD = 0x38, XS_BAD_AT = 0x3C, XS_N_RBURST = 0x40,
    XS_N_RBEAT = 0x44, XS_N_WBURST = 0x48, XS_N_WBEAT = 0x4C, XS_N_RUN = 0x50, XS_N_CLK = 0x54, XS_TABLE = 0x400
};
enum { XS_START = 1, XS_CLEAR = 2, XS_FORGET = 4 };                                    /* CMD: start a run, clear ERROR, clear the chunk table */
enum { XS_BUSY = 1, XS_QUIET = 2, XS_DONE = 4, XS_STOPPED = 8, XS_MISMATCH = 16 };      /* STATUS */
enum { XS_COPY = 0, XS_FILL = 1, XS_CHECK = 2, XS_READ = 3 };                           /* MODE */
enum {                                                                                  /* ERROR */
    XS_E_RD_RESP = 1, XS_E_WR_RESP = 2, XS_E_RD_TIME = 4, XS_E_WR_TIME = 8, XS_E_RD_MAP = 16, XS_E_WR_MAP = 32, XS_E_RD_PROTO = 64, XS_E_WR_PROTO = 128,
    XS_E_REFUSED = 256, XS_E_ARG = 512, XS_E_LATE = 1024, XS_E_TABLE = 2048
};
#define XS_OK_ENTRY 0x80000000u /* bit 31 of a table entry; below it physical address >> 21 */
#endif
