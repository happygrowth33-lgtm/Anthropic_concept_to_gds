"""Constants, codes, registers and bounds. Written by rules/gen.py from rules/*.toml. Changes belong there, not here."""

# ======================================== HBF base die
CHANNELS = 16                                 # table 2, l. 586
CHANNEL_RATE = 192                            # GB/s; table 2, l. 581-589: 32 GT/s x 64 bit x 75 %
STACK_RATE = 3.072                            # TB/s; tables 2 and 4, l. 589, l. 609
STACK_RATE_LOW = 0.384                        # TB/s; table 4, l. 607
STACK_RATE_MID = 1.536                        # TB/s; table 4, l. 608
STACK_BYTES = 549755813888                    # bytes; table 3, l. 596: 512 GiB
PAGE_BYTES = 4096                             # bytes; table 3, l. 595
ID_BITS = 14                                  # table 11, l. 2138
ADDRESS_BITS = 36                             # table 11, l. 2139
USER_BITS = 9                                 # table 11, l. 2148, l. 2174
RESP_BITS = 3                                 # table 11, l. 2113, l. 2126
PLANES = 128                                  # decision R1; plan, sizes
BLOCK_PAGES = 1024                            # decision R1; plan, sizes
PLANE_BLOCKS = 64                             # plan, sizes; decision, checked: 16 x 32 GiB
SPARE_BLOCKS = 4                              # plan, sizes; l. 2529-2531
ZONE_BLOCKS = 2                               # plan, zones; decision, checked: zones of 1 GiB
ZONES = 32                                    # l. 1584-1620: a bitmap of 32 zones
PAGE_ADDRESS_BITS = 23                        # 5.7, l. 2550-2566; decision, checked: page address
PENDING_UNITS = 64                            # 11.5.2.4, l. 5158; decision W2
NAND_READ_TIME = 2000                         # ns; plan, times; docs/npu_hbf_design.md, section 4
NAND_PROGRAM_TIME = 75000                     # ns; plan, times
NAND_ERASE_TIME = 3000000                     # ns; plan, times
NAND_START_TIME = 100000                      # ns; plan, core die pins: 100 us after power-up, 10 us later
NAND_RESET_TIME = 10000                       # ns; plan, core die pins: 100 us after power-up, 10 us later
READ_LIMIT = 500000                           # reads; decision, registers of this product (RDLIM); l. 2336-2339
RATED_CYCLES = 50000                          # cycles; decision R2; table 33, l. 4621-4626: product specific
READ_ENERGY = 8                               # pJ/bit; assumption: measured on another flash prototype (arXiv 2607.10186); other papers use 3 to 30
HEAT_RATE = 0.6                               # TB/s; model/heat.py: the middle of 400 draws, 0.47 to 0.79; nobody has measured it; decision d_heat
ECC_CORRECTS = 6                              # table 33, l. 4617: UBER 1e-16; plan, error correction
ECC_WORD_CELLS = 576                          # plan, error correction
ECC_FIELD = 1033                              # plan, error correction
ECC_ERASED_ZEROS = 8                          # l. 2387-2389; plan, error correction
READS_UNDER_WAY = 64                          # plan, link; l. 2954-2967
WRITES_UNDER_WAY = 128                        # decision 7; decision 12:51, point 2
READ_WAITS_FOR_WRITE = 256                    # cycles; decision 06:23, csr 1
ADMIN_ID = 0x3FFF                             # l. 1460-1462; decision 06:23, csr 3
RESET_KEY = 0x484246                          # l. 3111-3115
STOP_TIME_LIMIT = 5                           # ms; decision D13; decision R3
RESET_PULSE = 21                              # cycles; table 23, l. 3530: tRSTF 100 ns
ALWAYS_ON_CLOCK = 200                         # MHz; decision D13: 1,000,000 cycles at 200 MHz
SIDEBAND_CREDITS = 4                          # plan, sideband
READ_COUNTER_BITS = 20                        # decision, checked: widths of phy_t
WEAR_COUNTER_BITS = 16                        # decision, checked: widths of phy_t
PHYSICAL_BLOCK_BITS = 7                       # plan, tables
TABLE_MAGIC = 0x48424654                      # plan, saved tables
TABLE_VERSION = 1                             # plan, saved tables
TABLE_PLANES = 8                              # plan, saved tables; notes of hbf_boot: eight planes
LOOKUP_DELAY = 1                              # cycles; plan, core die pins: exactly 1 cycle later
LOOKUP_DELAY_AT_THE_PINS = 4                  # cycles; layout of the channel, decision of 25 December, 07:01: registers in the long ways
PLACE_DELAY = 2                               # cycles; plan, core die pins: exactly 2 cycles later

# AxUSER[1:0] says what a command is for; the answer repeats it in xUSER[1:0]. [table 8, l. 1378-1387, l. 1408-1416]
COMMAND_TYPE = {"flash": 0, "scratchpad": 1, "admin": 2, "reserved": 3}

# RUSER[5:2] tells how a read ended. [table 12, l. 2316-2421]
READ_STATUS = {"ok": 0, "address": 1, "restricted": 2, "field": 3, "lost": 4, "corrected": 5, "retry": 6, "erased": 7, "retired": 8, "blocked": 9, "pending": 10}
READ_STATUS_RESERVED = (11, 12)
READ_STATUS_VENDOR = (13, 14, 15)

# RUSER[8:6] says more: too many reads or poor health with 0x4 and 0x5, what is retired with 0x8, 1 with 0x9. [table 12, l. 2335-2411]
READ_INFO = {"count": 1, "health": 2, "block": 1, "severe": 1}

# Status 0x2 of a read and 0xD of a write say in the info why flash is closed. [l. 2328-2330: vendor-specific info; decision T5]
REFUSAL_INFO = {"off": 1, "starting": 2, "stopping": 3, "dead": 4}

# BUSER[8:2] tells how a write ended: status + 16 x info. [table 13, l. 2433-2547; decisions W1 to W3]
WRITE_STATUS = {"ok": 0, "address": 1, "overlap": 2, "field": 3, "too_many": 4, "too_late": 5, "page_skipped": 22, "page_before_failed": 38, "program_failed": 7, "block_retired": 24, "severe": 25, "stopped": 61}
WRITE_STATUS_RESERVED = (10, 11, 12)
WRITE_STATUS_VENDOR = (13, 14, 15)

# xRESP is 2 (SLVERR) with every status that brings no valid data, 0 with 0x0 and 0x5. [tables 10 and 11, l. 2113, l. 2126; AXI]
AXI_RESP = {"okay": 0, "slverr": 2}

# AxADDR[7:0] of an ADMIN command is its opcode; 256 is added here for the commands on the write channel. [table 9, l. 1465-1491]
ADMIN_OPCODE = {"set_feature": 257, "get_feature": 2, "secure_erase": 259, "get_log_page": 4, "bist": 263, "zone_remapping": 264, "ucie_errors": 9, "reduced_capacity": 10, "register_read": 32, "register_write": 288}

# What the ADMIN commands answer: status + 16 x info; 1 to 3 as the text of each command says, 0x4 with an info of ours. [l. 1517-1523, l. 1564-1567,
# l. 1621-1627, l. 1675-1681, l. 1746-1756, l. 1834-1842, l. 1898-1911, l. 1982-1989; decisions R5, R7, R8]
ADMIN_ANSWER = {"good": 0, "first": 1, "second": 2, "third": 3, "not_host_levelled": 5, "not_ready": 36, "no_answer": 52, "job_failed": 68, "wrong_length": 84, "other_job": 100, "exchange_beside_job": 102, "reads_do_not_end": 54}

# Status of a completion on the sideband. [5.8; UCIe, completions]
SIDEBAND_ANSWER = {"good": 0, "unsupported": 1, "abort": 4, "too_late": 6}

# The states that the adapter shows to the protocol layer. [5.1; UCIe, states of the FDI]
FDI_STATE = {"reset": 0, "active": 1, "pmnak": 3, "link_reset": 9, "link_error": 10, "retrain": 11, "disabled": 12}

# Commands to the core dies. [plan, core die pins]
FLASH_COMMAND = {"sense": 0, "program": 1, "erase": 2, "drop": 3, "reset": 4}

# What the write path asks the block table. [plan, write path and block table]
TABLE_REQUEST = {"ask": 0, "open": 1, "done": 2, "fail": 3, "erase_fail": 4}

# Jobs of the block table. [plan, jobs of ADMIN commands; decision K10]
TABLE_JOB = {"swap": 0, "erase": 1, "clear": 2, "free": 3}

# State of a physical block in the tables. [plan, tables]
BLOCK_STATE = {"free": 0, "used": 1, "bad": 2, "table": 3}

# Kinds of events in the error log; the same numbers are the causes 1 to 10 of the interrupt. [plan, events; 5.2.4.4]
EVENT_KIND = {"read": 1, "program": 2, "erase": 3, "rewrite": 4, "retired": 5, "spare": 6, "heat": 7, "link": 8, "tables": 9, "job": 10}

# Bits of ISTAT and IMASK. [plan, interrupt; table 11, l. 2137]
INTERRUPT_CAUSE = {"dropped": 0, "read": 1, "program": 2, "erase": 3, "rewrite": 4, "retired": 5, "spare": 6, "heat": 7, "link": 8, "tables": 9, "job": 10, "ready": 11, "stopped": 12, "dead": 13, "snapshot": 14}

# How the last start went (STAT.START). [decision R12; STAT.START; decision 08:50, point 7]
START_KIND = {"running": 0, "new_device": 1, "contents_lost": 2, "contents_kept": 3, "warm": 4, "from_marks": 5}

# Code of an event of kind 8 (link). [plan, events; decision of 25 December 15:30]
LINK_EVENT = {"up": 1, "retrain": 2, "phy": 3, "protocol": 4, "capabilities": 5, "time": 6, "retry": 7, "inside": 8, "packet": 9, "soft_00": 10, "soft_01": 11, "partner_reset": 12}

# Code of an event of kind 9 (tables). [plan, saved tables]
TABLE_EVENT = {"older_copy": 1, "rebuilt": 2, "foreign": 3, "table_block_failed": 4, "not_saved": 5, "dies_silent": 6, "contents_given_up": 7}

# Why a channel was last reset (always-on register 0x25C). [plan, resets; 5.9.2.5]
RESET_CAUSE = {"power": 0, "pin": 1, "adapter": 4, "link": 5, "channel": 6, "link_took_channel": 7}

# The four stages of the heat control. [table 34, l. 4642-4655]
HEAT_STAGE = {"normal": 0, "light": 1, "severe": 2, "shutdown": 3}

# ======================================== UCIe link
FLIT_BYTES = 256                              # bytes; 5.1.1.3, l. 1008-1031: 256-byte flits
FLIT_PAYLOAD = 250                            # bytes; 5.1.1.3, l. 1008-1031; rtl/ucie/ucie_adapter_pkg.sv, flit format 6
FIRST_NUMBER = 1                              # UCIe, retry; written from memory; review 3.1
LAST_NUMBER = 255                             # UCIe, retry; written from memory
FLITS_UNDER_WAY = 127                         # UCIe, retry; written from memory
CRC_POLYNOMIAL = 0x8005                       # UCIe, CRC of a flit; written from memory
RETRY_PLACES = 64                             # decision of the adapter
ACKNOWLEDGE_FLITS = 8                         # decision of the adapter
REPLAY_TIME = 375                             # cycles; decision of the adapter; review 3.7

# What the number in the header of a flit says. [UCIe, header of a flit; written from memory]
FLIT_KIND = {"number_of_the_flit": 0, "acknowledged": 1, "again": 2}

# Why the adapter has given up the link. [decision of the adapter]
LINK_GIVEN_UP = {"nothing": 0, "phy": 1, "protocol": 2, "capabilities": 3, "time": 4, "retry": 5, "partner_reset": 6}

# ======================================== NPU
M4_INPUTS = 7168                              # MiniMax M4, arXiv 2612.11484, 3.3.3
M4_INNER = 5120                               # MiniMax M4, arXiv 2612.11484, 3.3.3
EXPERTS_OF_A_LAYER = 384                      # MiniMax M4, arXiv 2612.11484; DeepSeek-V4.1-Flash, arXiv 2609.19969
TILE_ROWS = 32                                # decision: tokens per pass of a tile
TILE_INPUT = 256                              # bytes per cycle; decision: four lanes of 64 bytes per cycle
ROW_PRODUCTS = 128                            # rtl/pe_row_fp4.sv: 8 outputs x 16 inputs
PAGES_OF_A_LANE = 64                          # decision: 256 KiB of buffer per lane
READ_LEVELS_OF_THE_LANE = 7                   # 5.5, l. 2352-2358: the host repeats a read with the next level
PARTS_OF_THE_RING = 128                       # decision of 25 December: 64 slots hold a layer of 96 experts back
BYTES_OF_THE_RING = 268435456                 # bytes; decision: half a layer of M4 per channel
HBM_RATE = 2.4                                # TB/s; arXiv 2611.08299: 19.2 TB/s over 8 stacks
HBM_BYTES = 36                                # GB; HBM4, 12 dies high
COMPUTE_DIES = 2                              # decision: every stack stands at the edge of a compute die
DIE_AREA = 858                                # mm²; largest field of a mask, 26 x 33 mm, arXiv 2611.35524
ATTENTION_ROWS = 128                          # decision: rtl/attn/attn_tile.sv
ATTENTION_MULTIPLIERS = 64                    # decision: rtl/attn/attn_pkg.sv
ATTENTION_TILE_RATE = 16.384                  # TFLOPS per attention_tile; 128 rows x 64 products and sums x 1 GHz
ATTENTION_TILES = 128                         # floor plan of the compute die, version 1: 64 places of 2.15 x 1.27 mm between the channels of a die; second review, P1
ATTENTION_USE = 0.85                          # assumption of model/explore.py

# name: (offset, bytes, bits that can be written, value after a reset, bits of it that are known then, {field: (high bit, low bit, access)})
REGISTERS = {
    "BUCCAP": (0x000, 8, 0x0, 0x217010703C1, 0xFFFFFFFFFFFFFFFF, {"NCDU": (43, 40, "RO"), "NCBB": (39, 36, "RO"), "MOCS": (35, 32, "RO"), "TO": (31, 24, "RO"), "SSG": (23, 16, "RO"), "BCS": (9, 8, "RO"), "WLS": (7, 6, "RO"), "SECS": (5, 5, "RO"), "SMEMS": (4, 4, "RO"), "VER": (3, 0, "RO")}),
    "VS": (0x008, 4, 0x0, 0x7, 0xFFFFFFFF, {"MJR": (31, 16, "RO"), "MNR": (15, 0, "RO")}),
    "BUCC": (0x00C, 4, 0xFFF00C1, 0x7040040, 0xFFFFFFFF, {"MOCS": (27, 24, "RW"), "SSG": (23, 16, "RW"), "WLS": (7, 6, "RW"), "EN": (0, 0, "RW")}),
    "BUCSTS": (0x010, 4, 0x0, 0x0, 0xFFFFFFF0, {"SHST": (3, 2, "RO"), "BUCFS": (1, 1, "RO"), "RDY": (0, 0, "RO")}),
    "BUCR": (0x014, 4, 0x3, 0x0, 0xFFFFFFFF, {"BUCRC": (31, 8, "WO"), "UCRST": (1, 0, "RW")}),
    "TMON": (0x018, 4, 0x0, 0x0, 0xFFFFFFFC, {"LTMS": (1, 1, "RO"), "CES": (0, 0, "W0C")}),
    "SMEMSA": (0x01C, 8, 0x0, 0x0, 0xFFFFFFFFFFFFFFFF, {"SMEMSA": (63, 6, "RO")}),
    "SMEMSZ": (0x024, 16, 0x0, 0x0, 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF, {"SMEMSZA": (127, 0, "RO")}),
    "FIOSA": (0x034, 8, 0x0, 0x0, 0xFFFFFFFFFFFFFFFF, {"FIOSA": (63, 12, "RO")}),
    "FIOSZ": (0x03C, 16, 0x0, 0x200000002000000020000000200000, 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF, {"FIOSZA4": (127, 96, "RO"), "FIOSZA3": (95, 64, "RO"), "FIOSZA2": (63, 32, "RO"), "FIOSZA1": (31, 0, "RO")}),
    "SMSZ": (0x04C, 8, 0x0, 0x8000000001, 0xFFFFFFFFFFFFFFFF, {"SIZE": (63, 32, "RO"), "REV": (15, 0, "RO")}),
    "VSTSZ": (0x054, 8, 0xFFFF0000, 0x401000050001, 0xFFFFFFFFFFFFFFFF, {"SIZE": (63, 40, "RO"), "COUNT": (39, 32, "RO"), "VALUE": (31, 18, "RW"), "UNIT": (17, 16, "RW"), "REV": (15, 0, "RO")}),
    "ESZ": (0x05C, 8, 0x0, 0x10001000010001, 0xFFFFFFFFFFFFFFFF, {"UCIE_SIZE": (63, 48, "RO"), "HBF_SIZE": (47, 32, "RO"), "UCIE_REV": (31, 16, "RO"), "HBF_REV": (15, 0, "RO")}),
    "ENC": (0x064, 4, 0x0, 0x200040, 0xFFFFFFFF, {"UCIE": (31, 16, "RO"), "HBF": (15, 0, "RO")}),
    "TMR0": (0x100, 4, 0xFFFFFFFF, 0x3E801, 0xFFFFFFFF, {"VALUE": (31, 8, "RW"), "UNIT": (7, 0, "RW")}),
    "TMR1": (0x104, 4, 0xFFFFFFFF, 0x0, 0xFFFFFFFF, {"VALUE": (31, 8, "RW"), "UNIT": (7, 0, "RW")}),
    "TMRX": (0x108, 56, 0x0, 0x0, 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF, {}),
    "LOCKOUT": (0x140, 4, 0x0, 0x0, 0xFFFFFFFE, {"LOCK": (0, 0, "W1S")}),
    "MAXPEC": (0x144, 4, 0x0, 0xC350, 0xFFFFFFFF, {"PEC": (31, 0, "RO")}),
    "AVGPEC": (0x148, 4, 0x0, 0x0, 0x0, {"PEC": (31, 0, "RO")}),
    "REDCAP": (0x14C, 4, 0x0, 0x0, 0xFFFFFFFE, {"REDUCED": (0, 0, "RO")}),
    "TTTEMP": (0x150, 4, 0xFFFF7F, 0xD0B028, 0xFFFFFFFF, {"SEV_EN": (23, 23, "RW"), "STT": (22, 16, "RW"), "LIGHT_EN": (15, 15, "RW"), "LTT": (14, 8, "RW"), "RTT": (6, 0, "RW")}),
    "VID": (0x300, 4, 0x0, 0x42460001, 0xFFFFFFFF, {"MARK": (31, 16, "RO"), "REV": (15, 0, "RO")}),
    "GEO_R1": (0x304, 4, 0x0, 0x4, 0xFFFFFFFF, {"DIES": (31, 0, "RO")}),
    "GEO_R2": (0x308, 4, 0x0, 0x20, 0xFFFFFFFF, {"BANKS": (31, 0, "RO")}),
    "GEO_R3": (0x30C, 4, 0x0, 0x400, 0xFFFFFFFF, {"PAGES": (31, 0, "RO")}),
    "GEO_R4": (0x310, 4, 0x0, 0x40, 0xFFFFFFFF, {"PIECES": (31, 0, "RO")}),
    "GEO_R5": (0x314, 4, 0x0, 0x80, 0xFFFFFFFF, {"STRIPE": (31, 0, "RO")}),
    "MAXDLU": (0x318, 4, 0x0, 0x40, 0xFFFFFFFF, {"UNITS": (31, 0, "RO")}),
    "ZONES": (0x31C, 4, 0x0, 0x20, 0xFFFFFFFF, {"COUNT": (31, 0, "RO")}),
    "ZONESZ": (0x320, 4, 0x0, 0x40000, 0xFFFFFFFF, {"PAGES": (31, 0, "RO")}),
    "ADMID": (0x324, 4, 0x0, 0x3FFF, 0xFFFFFFFF, {"ID": (13, 0, "RO")}),
    "RDCFG": (0x330, 4, 0x771, 0x530, 0xFFFFFFFF, {"CECC_THR": (10, 8, "RW"), "MAX_LVL": (6, 4, "RW"), "RETRY_HOST": (0, 0, "RW")}),
    "BLKCFG": (0x334, 4, 0x31, 0x20, 0xFFFFFFFF, {"LOST_LIMIT": (5, 4, "RW"), "KEEP": (0, 0, "RW")}),
    "RDLIM": (0x338, 4, 0xFFFFF, 0x7A120, 0xFFFFFFFF, {"READS": (19, 0, "RW")}),
    "WRCFG": (0x33C, 4, 0xFFFFFF, 0x108040, 0xFFFFFFFF, {"MAX_ERASE": (23, 16, "RW"), "MAX_PROG": (15, 8, "RW"), "MAX_UNITS": (7, 0, "RW")}),
    "THCFG": (0x340, 4, 0xFFFFFF, 0xAD80D2, 0xFFFFFFFF, {"PROP": (23, 16, "RW"), "STEP": (15, 8, "RW"), "SHUT": (7, 0, "RW")}),
    "THPER": (0x344, 4, 0xFFFFFF, 0x186A0, 0xFFFFFFFF, {"PERIOD": (23, 0, "RW")}),
    "THGAP": (0x348, 4, 0xFFFFFFFF, 0x8000015, 0xFFFFFFFF, {"MAX": (31, 16, "RW"), "MIN": (15, 0, "RW")}),
    "STAT": (0x350, 4, 0x0, 0x0, 0xFFF0C000, {"DEAD_LOG": (19, 19, "RO"), "DEAD_BLK": (18, 18, "RO"), "DEAD_AON": (17, 17, "RO"), "RESET": (16, 16, "RO"), "SAFE": (13, 13, "RO"), "START": (12, 10, "RO"), "SHST": (9, 8, "RO"), "RDWAIT": (7, 7, "RO"), "STOP": (6, 6, "RO"), "SHUTDOWN": (5, 5, "RO"), "SEVERE": (4, 4, "RO"), "LIGHT": (3, 3, "RO"), "FATAL": (2, 2, "RO"), "EN": (1, 1, "RO"), "RUN": (0, 0, "RO")}),
    "TEMP": (0x354, 4, 0x0, 0x0, 0xFF00, {"SHARE": (31, 16, "RO"), "TJ": (7, 0, "RO")}),
    "COPY": (0x358, 4, 0x0, 0x0, 0x0, {"NUMBER": (31, 0, "RO")}),
    "JOB": (0x35C, 4, 0x0, 0x0, 0x3FF0000, {"ERASE": (31, 31, "RO"), "REMAP": (30, 30, "RO"), "SE": (29, 28, "RO"), "CJ": (27, 26, "RO"), "LEFT": (15, 0, "RO")}),
    "PECNOW": (0x360, 4, 0x0, 0x0, 0xFFFF0000, {"PEC": (15, 0, "RO")}),
    "BLOCKS": (0x364, 4, 0x0, 0x0, 0x0, {"BAD": (31, 16, "RO"), "RETIRED": (15, 0, "RO")}),
    "SPARE": (0x368, 4, 0x0, 0x0, 0xFFFFFFF8, {"MIN": (2, 0, "RO")}),
    "ISTAT": (0x370, 4, 0x0, 0x0, 0xFFFF8000, {"CAUSE": (14, 0, "W1C")}),
    "IMASK": (0x374, 4, 0x7FFF, 0x0, 0xFFFFFFFF, {"CAUSE": (14, 0, "RW")}),
    "LOGKIND": (0x378, 4, 0x7FF, 0x6EE, 0xFFFFFFFF, {"KIND": (10, 0, "RW")}),
    "CTRL": (0x37C, 4, 0x0, 0x0, 0xFFFFFFFF, {"RELEASE": (3, 3, "WO"), "CLEAR": (2, 2, "WO"), "FORGET": (1, 1, "WO"), "SNAP": (0, 0, "WO")}),
    "NERR": (0x380, 4, 0x0, 0x0, 0x0, {"NUMBER": (31, 0, "RO")}),
    "NLINK": (0x384, 4, 0x0, 0x0, 0x0, {"NUMBER": (31, 0, "RO")}),
    "NSNAP": (0x388, 4, 0x0, 0x0, 0x0, {"NUMBER": (31, 0, "RO")}),
    "NLOST": (0x38C, 4, 0x0, 0x0, 0x0, {"NUMBER": (31, 0, "RO")}),
    "TIME": (0x390, 4, 0x0, 0x0, 0x0, {"US": (31, 0, "RO")}),
    "JOBZ": (0x394, 4, 0xFFFFFFFF, 0x0, 0xFFFFFFFF, {"ZONES": (31, 0, "RW")}),
    "SCRATCH": (0x3F8, 4, 0xFFFFFFFF, 0x0, 0xFFFFFFFF, {"DATA": (31, 0, "RW")}),
}
REGISTERS_AON = {
    "ID": (0x000, 4, 0x0, 0x10000, 0xFFFFFFFF, {"DEVICE": (31, 16, "RO"), "VENDOR": (15, 0, "RO")}),
    "STS": (0x004, 4, 0x0, 0x61, 0xFFFFFFFF, {"SPR": (7, 7, "RO"), "CSR": (6, 6, "RO"), "ISR": (5, 5, "RO"), "CAPS": (4, 4, "RO"), "IMR": (0, 0, "RO")}),
    "RID": (0x008, 4, 0x0, 0x1, 0xFFFFFFFF, {"REV": (31, 0, "RO")}),
    "MADDR": (0x010, 8, 0xFFFFF000, 0x0, 0xFFFFFFFFFFFFFFFF, {"BASE": (31, 12, "RW")}),
    "PWR": (0x018, 8, 0xFFFFFFFF, 0xFFFFFFFF00000000, 0xFFFFFFFFFFFFFFFF, {"EXT": (63, 32, "RO"), "PMCSR": (31, 16, "RW"), "PMC": (15, 0, "RW")}),
    "UCONFIG": (0x058, 4, 0x0, 0x402, 0xFFFFFFFF, {"SPEED": (15, 8, "RO"), "PORTS": (1, 0, "RO")}),
    "CAP": (0x098, 4, 0x0, 0x700F0, 0xFFFFFFFF, {"POWER": (23, 20, "RO"), "RESETS": (19, 16, "RO"), "MAX_READ": (7, 6, "RO"), "MAX_WRITE": (5, 4, "RO"), "MIN_READ": (3, 2, "RO"), "MIN_WRITE": (1, 0, "RO")}),
    "VPR": (0x200, 4, 0x0, 0x2040005, 0xFFFFFFFF, {"OFFSET": (31, 16, "RO"), "COUNT": (15, 0, "RO")}),
    "VSTART": (0x204, 8, 0x0, 0x22000000210, 0xFFFFFFFFFFFFFFFF, {"LAST": (63, 32, "RO"), "FIRST": (31, 0, "RO")}),
    "VOLT": (0x210, 20, 0x0, 0x5000001020000000007050001020000020500, 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF, {"VPPL": (159, 128, "RO"), "VPPH": (127, 96, "RO"), "VCCT": (95, 64, "RO"), "VCCQ": (63, 32, "RO"), "VCCE": (31, 0, "RO")}),
    "VOLT_OK": (0x240, 4, 0x1, 0x0, 0xFFFFFFFF, {"OK": (0, 0, "RW")}),
    "DIE": (0x244, 4, 0x0, 0x0, 0xFFE00000, {"STATE": (20, 0, "RO")}),
    "CHANNELS": (0x248, 24, 0x0, 0x0, 0xFFFFFFF8FFFF0000FFFF0000FFFF0000FFFF0000FFFF0000, {"CAUSE": (162, 160, "RO"), "IN_RESET": (143, 128, "RO"), "KEPT": (111, 96, "RO"), "STOPPED": (79, 64, "RO"), "FATAL": (47, 32, "RO"), "RUNS": (15, 0, "RO")}),
}

# rule: (smallest, largest, unit) of a measured value
LIMITS = {
    "heat_rate_calculated": (0.55, 0.65, "TB/s"),
    "reads_at_full_rate": (190.08, None, "GB/s"),
    "reads_beside_registers": (190.08, None, "GB/s"),
    "reads_at_3us": (173.0, None, "GB/s"),
    "stack_rate_over_the_link": (3072, None, "GB/s"),
    "die_through_the_link": (190.08, None, "GB/s"),
    "lost_bits": (None, 1e-16, ""),
    "heat_control_holds": (None, 85, "C"),
    "heat_control_rate": (0.577, None, "TB/s"),
    "ready_in_time": (None, 500000, "us"),
    "scrambler_every_input": (None, 0, "cells"),
    "ready_with_silent_planes": (None, 500, "ms"),
    "crossings_with_a_method": (None, 0, ""),
    "results_are_exact": (None, 0, ""),
    "clock_typical": (1000, None, "MHz"),
    "clock_slow": (1000, None, "MHz"),
    "clock_always_on": (200, None, "MHz"),
    "hold_typical": (0, None, "ps"),
    "hold_slow": (0, None, "ps"),
    "hold_fast": (0, None, "ps"),
    "no_routing_violations": (None, 0, ""),
    "planted_faults_ecc": (1, None, ""),
    "planted_faults_boot": (1, None, ""),
    "planted_faults_heat": (1, None, ""),
    "levels_in_one_block": (None, None, ""),
    "link_starts_every_time": (None, None, ""),
    "steps_in_documents": (None, None, "tok/s"),
    "heat_in_documents": (None, None, "TB/s"),
    "heat_3d_in_documents": (None, None, "TB/s"),
    "lanes_end_after_a_lost_link": (None, None, ""),
}
