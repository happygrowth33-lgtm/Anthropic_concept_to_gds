// Written by rules/gen.py from rules/*.toml. Changes belong there, not here.
`default_nettype none
package hbf_rules_pkg;

    // ======================================== HBF base die
    // A stack has 16 host channels, each with a UCIe module of its own. [table 2, l. 586]
    localparam int CHANNELS = 16;
    // One channel carries 192 GB/s of data in speed grade 3. [table 2, l. 581-589: 32 GT/s x 64 bit x 75 %]
    localparam int CHANNEL_RATE = 192;
    // STACK_RATE = 3.072 TB/s: not a whole number, only in hbf_rules.py. A stack in speed grade 3 carries 3.072 TB/s. [tables 2 and 4, l. 589, l.
    // 609]
    // STACK_RATE_LOW = 0.384 TB/s: not a whole number, only in hbf_rules.py. A stack in speed grade 1 (8 GT/s) carries 0.384 TB/s. [table 4, l. 607]
    // STACK_RATE_MID = 1.536 TB/s: not a whole number, only in hbf_rules.py. A stack in speed grade 2 (16 GT/s) carries 1.536 TB/s. [table 4, l. 608]
    // A stack holds 512 GiB. [table 3, l. 596: 512 GiB]
    localparam logic [63:0] STACK_BYTES = 64'd549755813888;
    // A page, the unit of every write and of the longest burst, has 4,096 bytes. [table 3, l. 595]
    localparam int PAGE_BYTES = 4096;
    // AXI IDs have 14 bits at the host's side of the base die. [table 11, l. 2138]
    localparam int ID_BITS = 14;
    // AXI addresses have 36 bits. [table 11, l. 2139]
    localparam int ADDRESS_BITS = 36;
    // All AXI user signals have 9 bits. [table 11, l. 2148, l. 2174]
    localparam int USER_BITS = 9;
    // RRESP and BRESP have 3 bits. [table 11, l. 2113, l. 2126]
    localparam int RESP_BITS = 3;
    // A channel has 128 planes: at a read time of 2 us this fills the link. [decision R1; plan, sizes]
    localparam int PLANES = 128;
    // A block has 1,024 pages (4 MiB). [decision R1; plan, sizes]
    localparam int BLOCK_PAGES = 1024;
    // The host sees 64 blocks of each plane. [plan, sizes; decision, checked: 16 x 32 GiB]
    localparam int PLANE_BLOCKS = 64;
    // Every plane has 4 spare blocks. [plan, sizes; l. 2529-2531]
    localparam int SPARE_BLOCKS = 4;
    // A zone has two blocks of every plane, 1 GiB. [plan, zones; decision, checked: zones of 1 GiB]
    localparam int ZONE_BLOCKS = 2;
    // A channel has 32 zones, one for each bit of the bitmap of a Secure Erase. [l. 1584-1620: a bitmap of 32 zones]
    localparam int ZONES = 32;
    // A page of a channel has a number of 23 bits: page of the block, block, plane. [5.7, l. 2550-2566; decision, checked: page address]
    localparam int PAGE_ADDRESS_BITS = 23;
    // A channel takes 64 writes of 4 KiB at a time; the 65th gets status 0x4. [11.5.2.4, l. 5158; decision W2]
    localparam int PENDING_UNITS = 64;
    // The base configuration reads a page of the array in 2 us (assumption). [plan, times; docs/npu_hbf_design.md, section 4]
    localparam int NAND_READ_TIME = 2000;
    // A page is programmed in 75 us (assumption). [plan, times]
    localparam int NAND_PROGRAM_TIME = 75000;
    // A block is erased in 3 ms (assumption). [plan, times]
    localparam int NAND_ERASE_TIME = 3000000;
    // The core dies are ready 100 us after power-up (assumption). [plan, core die pins: 100 us after power-up, 10 us later]
    localparam int NAND_START_TIME = 100000;
    // The core dies are ready 10 us after a RESET command (assumption). [plan, core die pins: 100 us after power-up, 10 us later]
    localparam int NAND_RESET_TIME = 10000;
    // After 500,000 reads a block should be written again. [decision, registers of this product (RDLIM); l. 2336-2339]
    localparam int READ_LIMIT = 500000;
    // A block stands 50,000 programs and erases. [decision R2; table 33, l. 4621-4626: product specific]
    localparam int RATED_CYCLES = 50000;
    // Reading takes 8 pJ per bit. [assumption: measured on another flash prototype (arXiv 2607.10186); other papers use 3 to 30]
    localparam int READ_ENERGY = 8;
    // HEAT_RATE = 0.6 TB/s: not a whole number, only in hbf_rules.py. For hours a stack of 16 dies may be read at 0.6 TB/s: the hottest place of its
    // flash then has 85 C, with liquid of 35 C and 8 pJ per bit. [model/heat.py: the middle of 400 draws, 0.47 to 0.79; nobody has measured it;
    // decision d_heat]
    // The code corrects up to 6 wrong cells in the code word of 64 bytes. [table 33, l. 4617: UBER 1e-16; plan, error correction]
    localparam int ECC_CORRECTS = 6;
    // A code word takes 576 cells: 512 of data, 60 of the code, 1 parity, 3 that are 0. [plan, error correction]
    localparam int ECC_WORD_CELLS = 576;
    // The code works in the field of 2^10 elements with the polynomial x^10 + x^3 + 1. [plan, error correction]
    localparam int ECC_FIELD = 1033;
    // A word with at most 8 cells that are 0 counts as erased. [l. 2387-2389; plan, error correction]
    localparam int ECC_ERASED_ZEROS = 8;
    // The link hands on 64 reads of each port at a time. [plan, link; l. 2954-2967]
    localparam int READS_UNDER_WAY = 64;
    // The base die builds its link for 128 writes of a port that are under way; a page in 64 single writes needs 64 of them. [decision 7; decision
    // 12:51, point 2]
    localparam int WRITES_UNDER_WAY = 128;
    // A read waits 256 cycles for an older write to its page at the same port, then it is answered with 0xA. [decision 06:23, csr 1]
    localparam int READ_WAITS_FOR_WRITE = 256;
    // The AXI ID kept for ADMIN commands has all bits set. [l. 1460-1462; decision 06:23, csr 3]
    localparam int ADMIN_ID = 16383;
    // Only a write of 0x484246 ("HBF") to BUCR[31:8] starts a reset. [l. 3111-3115]
    localparam int RESET_KEY = 4735558;
    // A reset or a loss of power waits at most 5 ms for the tables to be saved. [decision D13; decision R3]
    localparam int STOP_TIME_LIMIT = 5;
    // A pulse at RESETBD_n counts from 21 cycles of the reference clock on (105 ns at 200 MHz). [table 23, l. 3530: tRSTF 100 ns]
    localparam int RESET_PULSE = 21;
    // The always-on part counts its times at 200 MHz; at a slower reference clock they get longer, never shorter. [decision D13: 1,000,000 cycles at
    // 200 MHz]
    localparam int ALWAYS_ON_CLOCK = 200;
    // Each side of the sideband may have 4 requests under way. [plan, sideband]
    localparam int SIDEBAND_CREDITS = 4;
    // The reads of a physical block are counted in 20 bits. [decision, checked: widths of phy_t]
    localparam int READ_COUNTER_BITS = 20;
    // The erase cycles of a physical block are counted in 16 bits. [decision, checked: widths of phy_t]
    localparam int WEAR_COUNTER_BITS = 16;
    // A physical block of a plane has a number of 7 bits. [plan, tables]
    localparam int PHYSICAL_BLOCK_BITS = 7;
    // A saved copy of the tables begins with "HBFT". [plan, saved tables]
    localparam int TABLE_MAGIC = 1212302932;
    // The form of the saved tables has version 1. [plan, saved tables]
    localparam int TABLE_VERSION = 1;
    // The saved tables lie in 8 planes, each with a block of its own for them. [plan, saved tables; notes of hbf_boot: eight planes]
    localparam int TABLE_PLANES = 8;
    // The block table answers a read exactly 1 cycle after the question. [plan, core die pins: exactly 1 cycle later]
    localparam int LOOKUP_DELAY = 1;
    // At the pins of the read path and of the write path the answers of the look-ups stand exactly 4 cycles after the question. [layout of the
    // channel, decision of 25 December, 07:01: registers in the long ways]
    localparam int LOOKUP_DELAY_AT_THE_PINS = 4;
    // The block table tells the physical block of a page exactly 2 cycles after the question of the command bus. [plan, core die pins: exactly 2
    // cycles later]
    localparam int PLACE_DELAY = 2;

    // AxUSER[1:0] says what a command is for; the answer repeats it in xUSER[1:0]. [table 8, l. 1378-1387, l. 1408-1416]
    localparam logic [1:0] COMMAND_TYPE_FLASH = 2'h0;
    localparam logic [1:0] COMMAND_TYPE_SCRATCHPAD = 2'h1;
    localparam logic [1:0] COMMAND_TYPE_ADMIN = 2'h2;
    localparam logic [1:0] COMMAND_TYPE_RESERVED = 2'h3;

    // RUSER[5:2] tells how a read ended. [table 12, l. 2316-2421]
    localparam logic [3:0] READ_STATUS_OK = 4'h0;
    localparam logic [3:0] READ_STATUS_ADDRESS = 4'h1;
    localparam logic [3:0] READ_STATUS_RESTRICTED = 4'h2;
    localparam logic [3:0] READ_STATUS_FIELD = 4'h3;
    localparam logic [3:0] READ_STATUS_LOST = 4'h4;
    localparam logic [3:0] READ_STATUS_CORRECTED = 4'h5;
    localparam logic [3:0] READ_STATUS_RETRY = 4'h6;
    localparam logic [3:0] READ_STATUS_ERASED = 4'h7;
    localparam logic [3:0] READ_STATUS_RETIRED = 4'h8;
    localparam logic [3:0] READ_STATUS_BLOCKED = 4'h9;
    localparam logic [3:0] READ_STATUS_PENDING = 4'hA;

    // RUSER[8:6] says more: too many reads or poor health with 0x4 and 0x5, what is retired with 0x8, 1 with 0x9. [table 12, l. 2335-2411]
    localparam logic [1:0] READ_INFO_COUNT = 2'h1;
    localparam logic [1:0] READ_INFO_HEALTH = 2'h2;
    localparam logic [1:0] READ_INFO_BLOCK = 2'h1;
    localparam logic [1:0] READ_INFO_SEVERE = 2'h1;

    // Status 0x2 of a read and 0xD of a write say in the info why flash is closed. [l. 2328-2330: vendor-specific info; decision T5]
    localparam logic [2:0] REFUSAL_INFO_OFF = 3'h1;
    localparam logic [2:0] REFUSAL_INFO_STARTING = 3'h2;
    localparam logic [2:0] REFUSAL_INFO_STOPPING = 3'h3;
    localparam logic [2:0] REFUSAL_INFO_DEAD = 3'h4;

    // BUSER[8:2] tells how a write ended: status + 16 x info. [table 13, l. 2433-2547; decisions W1 to W3]
    localparam logic [5:0] WRITE_STATUS_OK = 6'h0;
    localparam logic [5:0] WRITE_STATUS_ADDRESS = 6'h1;
    localparam logic [5:0] WRITE_STATUS_OVERLAP = 6'h2;
    localparam logic [5:0] WRITE_STATUS_FIELD = 6'h3;
    localparam logic [5:0] WRITE_STATUS_TOO_MANY = 6'h4;
    localparam logic [5:0] WRITE_STATUS_TOO_LATE = 6'h5;
    localparam logic [5:0] WRITE_STATUS_PAGE_SKIPPED = 6'h16;
    localparam logic [5:0] WRITE_STATUS_PAGE_BEFORE_FAILED = 6'h26;
    localparam logic [5:0] WRITE_STATUS_PROGRAM_FAILED = 6'h7;
    localparam logic [5:0] WRITE_STATUS_BLOCK_RETIRED = 6'h18;
    localparam logic [5:0] WRITE_STATUS_SEVERE = 6'h19;
    localparam logic [5:0] WRITE_STATUS_STOPPED = 6'h3D;

    // xRESP is 2 (SLVERR) with every status that brings no valid data, 0 with 0x0 and 0x5. [tables 10 and 11, l. 2113, l. 2126; AXI]
    localparam logic [1:0] AXI_RESP_OKAY = 2'h0;
    localparam logic [1:0] AXI_RESP_SLVERR = 2'h2;

    // AxADDR[7:0] of an ADMIN command is its opcode; 256 is added here for the commands on the write channel. [table 9, l. 1465-1491]
    localparam logic [8:0] ADMIN_OPCODE_SET_FEATURE = 9'h101;
    localparam logic [8:0] ADMIN_OPCODE_GET_FEATURE = 9'h2;
    localparam logic [8:0] ADMIN_OPCODE_SECURE_ERASE = 9'h103;
    localparam logic [8:0] ADMIN_OPCODE_GET_LOG_PAGE = 9'h4;
    localparam logic [8:0] ADMIN_OPCODE_BIST = 9'h107;
    localparam logic [8:0] ADMIN_OPCODE_ZONE_REMAPPING = 9'h108;
    localparam logic [8:0] ADMIN_OPCODE_UCIE_ERRORS = 9'h9;
    localparam logic [8:0] ADMIN_OPCODE_REDUCED_CAPACITY = 9'hA;
    localparam logic [8:0] ADMIN_OPCODE_REGISTER_READ = 9'h20;
    localparam logic [8:0] ADMIN_OPCODE_REGISTER_WRITE = 9'h120;

    // What the ADMIN commands answer: status + 16 x info; 1 to 3 as the text of each command says, 0x4 with an info of ours. [l. 1517-1523, l.
    // 1564-1567, l. 1621-1627, l. 1675-1681, l. 1746-1756, l. 1834-1842, l. 1898-1911, l. 1982-1989; decisions R5, R7, R8]
    localparam logic [6:0] ADMIN_ANSWER_GOOD = 7'h0;
    localparam logic [6:0] ADMIN_ANSWER_FIRST = 7'h1;
    localparam logic [6:0] ADMIN_ANSWER_SECOND = 7'h2;
    localparam logic [6:0] ADMIN_ANSWER_THIRD = 7'h3;
    localparam logic [6:0] ADMIN_ANSWER_NOT_HOST_LEVELLED = 7'h5;
    localparam logic [6:0] ADMIN_ANSWER_NOT_READY = 7'h24;
    localparam logic [6:0] ADMIN_ANSWER_NO_ANSWER = 7'h34;
    localparam logic [6:0] ADMIN_ANSWER_JOB_FAILED = 7'h44;
    localparam logic [6:0] ADMIN_ANSWER_WRONG_LENGTH = 7'h54;
    localparam logic [6:0] ADMIN_ANSWER_OTHER_JOB = 7'h64;
    localparam logic [6:0] ADMIN_ANSWER_EXCHANGE_BESIDE_JOB = 7'h66;
    localparam logic [6:0] ADMIN_ANSWER_READS_DO_NOT_END = 7'h36;

    // Status of a completion on the sideband. [5.8; UCIe, completions]
    localparam logic [2:0] SIDEBAND_ANSWER_GOOD = 3'h0;
    localparam logic [2:0] SIDEBAND_ANSWER_UNSUPPORTED = 3'h1;
    localparam logic [2:0] SIDEBAND_ANSWER_ABORT = 3'h4;
    localparam logic [2:0] SIDEBAND_ANSWER_TOO_LATE = 3'h6;

    // The states that the adapter shows to the protocol layer. [5.1; UCIe, states of the FDI]
    localparam logic [3:0] FDI_STATE_RESET = 4'h0;
    localparam logic [3:0] FDI_STATE_ACTIVE = 4'h1;
    localparam logic [3:0] FDI_STATE_PMNAK = 4'h3;
    localparam logic [3:0] FDI_STATE_LINK_RESET = 4'h9;
    localparam logic [3:0] FDI_STATE_LINK_ERROR = 4'hA;
    localparam logic [3:0] FDI_STATE_RETRAIN = 4'hB;
    localparam logic [3:0] FDI_STATE_DISABLED = 4'hC;

    // Commands to the core dies. [plan, core die pins]
    localparam logic [2:0] FLASH_COMMAND_SENSE = 3'h0;
    localparam logic [2:0] FLASH_COMMAND_PROGRAM = 3'h1;
    localparam logic [2:0] FLASH_COMMAND_ERASE = 3'h2;
    localparam logic [2:0] FLASH_COMMAND_DROP = 3'h3;
    localparam logic [2:0] FLASH_COMMAND_RESET = 3'h4;

    // What the write path asks the block table. [plan, write path and block table]
    localparam logic [2:0] TABLE_REQUEST_ASK = 3'h0;
    localparam logic [2:0] TABLE_REQUEST_OPEN = 3'h1;
    localparam logic [2:0] TABLE_REQUEST_DONE = 3'h2;
    localparam logic [2:0] TABLE_REQUEST_FAIL = 3'h3;
    localparam logic [2:0] TABLE_REQUEST_ERASE_FAIL = 3'h4;

    // Jobs of the block table. [plan, jobs of ADMIN commands; decision K10]
    localparam logic [1:0] TABLE_JOB_SWAP = 2'h0;
    localparam logic [1:0] TABLE_JOB_ERASE = 2'h1;
    localparam logic [1:0] TABLE_JOB_CLEAR = 2'h2;
    localparam logic [1:0] TABLE_JOB_FREE = 2'h3;

    // State of a physical block in the tables. [plan, tables]
    localparam logic [1:0] BLOCK_STATE_FREE = 2'h0;
    localparam logic [1:0] BLOCK_STATE_USED = 2'h1;
    localparam logic [1:0] BLOCK_STATE_BAD = 2'h2;
    localparam logic [1:0] BLOCK_STATE_TABLE = 2'h3;

    // Kinds of events in the error log; the same numbers are the causes 1 to 10 of the interrupt. [plan, events; 5.2.4.4]
    localparam logic [3:0] EVENT_KIND_READ = 4'h1;
    localparam logic [3:0] EVENT_KIND_PROGRAM = 4'h2;
    localparam logic [3:0] EVENT_KIND_ERASE = 4'h3;
    localparam logic [3:0] EVENT_KIND_REWRITE = 4'h4;
    localparam logic [3:0] EVENT_KIND_RETIRED = 4'h5;
    localparam logic [3:0] EVENT_KIND_SPARE = 4'h6;
    localparam logic [3:0] EVENT_KIND_HEAT = 4'h7;
    localparam logic [3:0] EVENT_KIND_LINK = 4'h8;
    localparam logic [3:0] EVENT_KIND_TABLES = 4'h9;
    localparam logic [3:0] EVENT_KIND_JOB = 4'hA;

    // Bits of ISTAT and IMASK. [plan, interrupt; table 11, l. 2137]
    localparam logic [3:0] INTERRUPT_CAUSE_DROPPED = 4'h0;
    localparam logic [3:0] INTERRUPT_CAUSE_READ = 4'h1;
    localparam logic [3:0] INTERRUPT_CAUSE_PROGRAM = 4'h2;
    localparam logic [3:0] INTERRUPT_CAUSE_ERASE = 4'h3;
    localparam logic [3:0] INTERRUPT_CAUSE_REWRITE = 4'h4;
    localparam logic [3:0] INTERRUPT_CAUSE_RETIRED = 4'h5;
    localparam logic [3:0] INTERRUPT_CAUSE_SPARE = 4'h6;
    localparam logic [3:0] INTERRUPT_CAUSE_HEAT = 4'h7;
    localparam logic [3:0] INTERRUPT_CAUSE_LINK = 4'h8;
    localparam logic [3:0] INTERRUPT_CAUSE_TABLES = 4'h9;
    localparam logic [3:0] INTERRUPT_CAUSE_JOB = 4'hA;
    localparam logic [3:0] INTERRUPT_CAUSE_READY = 4'hB;
    localparam logic [3:0] INTERRUPT_CAUSE_STOPPED = 4'hC;
    localparam logic [3:0] INTERRUPT_CAUSE_DEAD = 4'hD;
    localparam logic [3:0] INTERRUPT_CAUSE_SNAPSHOT = 4'hE;

    // How the last start went (STAT.START). [decision R12; STAT.START; decision 08:50, point 7]
    localparam logic [2:0] START_KIND_RUNNING = 3'h0;
    localparam logic [2:0] START_KIND_NEW_DEVICE = 3'h1;
    localparam logic [2:0] START_KIND_CONTENTS_LOST = 3'h2;
    localparam logic [2:0] START_KIND_CONTENTS_KEPT = 3'h3;
    localparam logic [2:0] START_KIND_WARM = 3'h4;
    localparam logic [2:0] START_KIND_FROM_MARKS = 3'h5;

    // Code of an event of kind 8 (link). [plan, events; decision of 25 December 15:30]
    localparam logic [3:0] LINK_EVENT_UP = 4'h1;
    localparam logic [3:0] LINK_EVENT_RETRAIN = 4'h2;
    localparam logic [3:0] LINK_EVENT_PHY = 4'h3;
    localparam logic [3:0] LINK_EVENT_PROTOCOL = 4'h4;
    localparam logic [3:0] LINK_EVENT_CAPABILITIES = 4'h5;
    localparam logic [3:0] LINK_EVENT_TIME = 4'h6;
    localparam logic [3:0] LINK_EVENT_RETRY = 4'h7;
    localparam logic [3:0] LINK_EVENT_INSIDE = 4'h8;
    localparam logic [3:0] LINK_EVENT_PACKET = 4'h9;
    localparam logic [3:0] LINK_EVENT_SOFT_00 = 4'hA;
    localparam logic [3:0] LINK_EVENT_SOFT_01 = 4'hB;
    localparam logic [3:0] LINK_EVENT_PARTNER_RESET = 4'hC;

    // Code of an event of kind 9 (tables). [plan, saved tables]
    localparam logic [2:0] TABLE_EVENT_OLDER_COPY = 3'h1;
    localparam logic [2:0] TABLE_EVENT_REBUILT = 3'h2;
    localparam logic [2:0] TABLE_EVENT_FOREIGN = 3'h3;
    localparam logic [2:0] TABLE_EVENT_TABLE_BLOCK_FAILED = 3'h4;
    localparam logic [2:0] TABLE_EVENT_NOT_SAVED = 3'h5;
    localparam logic [2:0] TABLE_EVENT_DIES_SILENT = 3'h6;
    localparam logic [2:0] TABLE_EVENT_CONTENTS_GIVEN_UP = 3'h7;

    // Why a channel was last reset (always-on register 0x25C). [plan, resets; 5.9.2.5]
    localparam logic [2:0] RESET_CAUSE_POWER = 3'h0;
    localparam logic [2:0] RESET_CAUSE_PIN = 3'h1;
    localparam logic [2:0] RESET_CAUSE_ADAPTER = 3'h4;
    localparam logic [2:0] RESET_CAUSE_LINK = 3'h5;
    localparam logic [2:0] RESET_CAUSE_CHANNEL = 3'h6;
    localparam logic [2:0] RESET_CAUSE_LINK_TOOK_CHANNEL = 3'h7;

    // The four stages of the heat control. [table 34, l. 4642-4655]
    localparam logic [1:0] HEAT_STAGE_NORMAL = 2'h0;
    localparam logic [1:0] HEAT_STAGE_LIGHT = 2'h1;
    localparam logic [1:0] HEAT_STAGE_SEVERE = 2'h2;
    localparam logic [1:0] HEAT_STAGE_SHUTDOWN = 2'h3;

    // ======================================== UCIe link
    // A flit has 256 bytes. [5.1.1.3, l. 1008-1031: 256-byte flits]
    localparam int FLIT_BYTES = 256;
    // 250 bytes of a flit belong to the protocol layer: 256 without 2 of header and twice 2 of CRC. [5.1.1.3, l. 1008-1031;
    // rtl/ucie/ucie_adapter_pkg.sv, flit format 6]
    localparam int FLIT_PAYLOAD = 250;
    // The first flit after a start has number 1. 0 is not a number. [UCIe, retry; written from memory; review 3.1]
    localparam int FIRST_NUMBER = 1;
    // Behind number 255 comes number 1 again. [UCIe, retry; written from memory]
    localparam int LAST_NUMBER = 255;
    // At most 127 flits are on the way without an acknowledgement, less than half of the numbers. [UCIe, retry; written from memory]
    localparam int FLITS_UNDER_WAY = 127;
    // The CRC of a flit is x^16 + x^15 + x^2 + 1 with a start value of 0. [UCIe, CRC of a flit; written from memory]
    localparam int CRC_POLYNOMIAL = 32773;
    // The retry buffer keeps 64 flits. [decision of the adapter]
    localparam int RETRY_PLACES = 64;
    // An acknowledgement goes out after 8 good flits at the latest. [decision of the adapter]
    localparam int ACKNOWLEDGE_FLITS = 8;
    // When nothing is acknowledged for 375 cycles, the flits on the way are sent again. One reason starts one repeat. [decision of the adapter;
    // review 3.7]
    localparam int REPLAY_TIME = 375;

    // What the number in the header of a flit says. [UCIe, header of a flit; written from memory]
    localparam logic [1:0] FLIT_KIND_NUMBER_OF_THE_FLIT = 2'h0;
    localparam logic [1:0] FLIT_KIND_ACKNOWLEDGED = 2'h1;
    localparam logic [1:0] FLIT_KIND_AGAIN = 2'h2;

    // Why the adapter has given up the link. [decision of the adapter]
    localparam logic [2:0] LINK_GIVEN_UP_NOTHING = 3'h0;
    localparam logic [2:0] LINK_GIVEN_UP_PHY = 3'h1;
    localparam logic [2:0] LINK_GIVEN_UP_PROTOCOL = 3'h2;
    localparam logic [2:0] LINK_GIVEN_UP_CAPABILITIES = 3'h3;
    localparam logic [2:0] LINK_GIVEN_UP_TIME = 3'h4;
    localparam logic [2:0] LINK_GIVEN_UP_RETRY = 3'h5;
    localparam logic [2:0] LINK_GIVEN_UP_PARTNER_RESET = 3'h6;

    // ======================================== NPU
    // An expert of M4 has 7,168 inputs. [MiniMax M4, arXiv 2612.11484, 3.3.3]
    localparam int M4_INPUTS = 7168;
    // Inside, an expert of M4 is 5,120 wide. [MiniMax M4, arXiv 2612.11484, 3.3.3]
    localparam int M4_INNER = 5120;
    // Both models have 384 experts per layer. [MiniMax M4, arXiv 2612.11484; DeepSeek-V4.1-Flash, arXiv 2609.19969]
    localparam int EXPERTS_OF_A_LAYER = 384;
    // An FP4 tile works on 32 tokens at a time. [decision: tokens per pass of a tile]
    localparam int TILE_ROWS = 32;
    // An FP4 tile takes in 256 bytes of weights per cycle. [decision: four lanes of 64 bytes per cycle]
    localparam int TILE_INPUT = 256;
    // A row of the FP4 tile makes 128 products per cycle. [rtl/pe_row_fp4.sv: 8 outputs x 16 inputs]
    localparam int ROW_PRODUCTS = 128;
    // A read lane keeps up to 64 pages under way. [decision: 256 KiB of buffer per lane]
    localparam int PAGES_OF_A_LANE = 64;
    // The lane asks for a page again with a higher read level up to seven times. [5.5, l. 2352-2358: the host repeats a read with the next level]
    localparam int READ_LEVELS_OF_THE_LANE = 7;
    // The staging ring keeps 128 parts between the request to the flash and their release. [decision of 25 December: 64 slots hold a layer of 96
    // experts back]
    localparam int PARTS_OF_THE_RING = 128;
    // The staging ring may take 256 MiB of HBM per channel. [decision: half a layer of M4 per channel]
    localparam int BYTES_OF_THE_RING = 268435456;
    // HBM_RATE = 2.4 TB/s: not a whole number, only in hbf_rules.py. An HBM4 stack gives 2.4 TB/s. [arXiv 2611.08299: 19.2 TB/s over 8 stacks]
    // An HBM4 stack holds 36 GB. [HBM4, 12 dies high]
    localparam int HBM_BYTES = 36;
    // The package has 2 compute dies. [decision: every stack stands at the edge of a compute die]
    localparam int COMPUTE_DIES = 2;
    // A compute die has at most 858 mm2. [largest field of a mask, 26 x 33 mm, arXiv 2611.35524]
    localparam int DIE_AREA = 858;
    // An attention tile has 128 rows. [decision: rtl/attn/attn_tile.sv]
    localparam int ATTENTION_ROWS = 128;
    // A row of the attention tile has 64 multipliers. [decision: rtl/attn/attn_pkg.sv]
    localparam int ATTENTION_MULTIPLIERS = 64;
    // ATTENTION_TILE_RATE = 16.384 TFLOPS per attention_tile: not a whole number, only in hbf_rules.py. An attention tile makes 16.384 TFLOPS at 1
    // GHz. [128 rows x 64 products and sums x 1 GHz]
    // 128 attention tiles have a place in the package, 64 on each compute die. [floor plan of the compute die, version 1: 64 places of 2.15 x 1.27 mm
    // between the channels of a die; second review, P1]
    localparam int ATTENTION_TILES = 128;
    // ATTENTION_USE = 0.85 : not a whole number, only in hbf_rules.py. The attention tiles work in 85 % of the cycles. [assumption of
    // model/explore.py]

    // Registers: offset, bits that can be written, value after a reset and the bits of it that are known then
    localparam logic [11:0] REG_BUCCAP = 12'h000;
    localparam logic [63:0] REG_BUCCAP_RW = 64'h0;
    localparam logic [63:0] REG_BUCCAP_RESET = 64'h217010703C1;
    localparam logic [63:0] REG_BUCCAP_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_VS = 12'h008;
    localparam logic [31:0] REG_VS_RW = 32'h0;
    localparam logic [31:0] REG_VS_RESET = 32'h7;
    localparam logic [31:0] REG_VS_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_BUCC = 12'h00C;
    localparam logic [31:0] REG_BUCC_RW = 32'hFFF00C1;
    localparam logic [31:0] REG_BUCC_RESET = 32'h7040040;
    localparam logic [31:0] REG_BUCC_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_BUCSTS = 12'h010;
    localparam logic [31:0] REG_BUCSTS_RW = 32'h0;
    localparam logic [31:0] REG_BUCSTS_RESET = 32'h0;
    localparam logic [31:0] REG_BUCSTS_KNOWN = 32'hFFFFFFF0;
    localparam logic [11:0] REG_BUCR = 12'h014;
    localparam logic [31:0] REG_BUCR_RW = 32'h3;
    localparam logic [31:0] REG_BUCR_RESET = 32'h0;
    localparam logic [31:0] REG_BUCR_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_TMON = 12'h018;
    localparam logic [31:0] REG_TMON_RW = 32'h0;
    localparam logic [31:0] REG_TMON_RESET = 32'h0;
    localparam logic [31:0] REG_TMON_KNOWN = 32'hFFFFFFFC;
    localparam logic [11:0] REG_SMEMSA = 12'h01C;
    localparam logic [63:0] REG_SMEMSA_RW = 64'h0;
    localparam logic [63:0] REG_SMEMSA_RESET = 64'h0;
    localparam logic [63:0] REG_SMEMSA_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_SMEMSZ = 12'h024;
    localparam logic [127:0] REG_SMEMSZ_RW = 128'h0;
    localparam logic [127:0] REG_SMEMSZ_RESET = 128'h0;
    localparam logic [127:0] REG_SMEMSZ_KNOWN = 128'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_FIOSA = 12'h034;
    localparam logic [63:0] REG_FIOSA_RW = 64'h0;
    localparam logic [63:0] REG_FIOSA_RESET = 64'h0;
    localparam logic [63:0] REG_FIOSA_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_FIOSZ = 12'h03C;
    localparam logic [127:0] REG_FIOSZ_RW = 128'h0;
    localparam logic [127:0] REG_FIOSZ_RESET = 128'h200000002000000020000000200000;
    localparam logic [127:0] REG_FIOSZ_KNOWN = 128'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_SMSZ = 12'h04C;
    localparam logic [63:0] REG_SMSZ_RW = 64'h0;
    localparam logic [63:0] REG_SMSZ_RESET = 64'h8000000001;
    localparam logic [63:0] REG_SMSZ_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_VSTSZ = 12'h054;
    localparam logic [63:0] REG_VSTSZ_RW = 64'hFFFF0000;
    localparam logic [63:0] REG_VSTSZ_RESET = 64'h401000050001;
    localparam logic [63:0] REG_VSTSZ_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_ESZ = 12'h05C;
    localparam logic [63:0] REG_ESZ_RW = 64'h0;
    localparam logic [63:0] REG_ESZ_RESET = 64'h10001000010001;
    localparam logic [63:0] REG_ESZ_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_ENC = 12'h064;
    localparam logic [31:0] REG_ENC_RW = 32'h0;
    localparam logic [31:0] REG_ENC_RESET = 32'h200040;
    localparam logic [31:0] REG_ENC_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_TMR0 = 12'h100;
    localparam logic [31:0] REG_TMR0_RW = 32'hFFFFFFFF;
    localparam logic [31:0] REG_TMR0_RESET = 32'h3E801;
    localparam logic [31:0] REG_TMR0_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_TMR1 = 12'h104;
    localparam logic [31:0] REG_TMR1_RW = 32'hFFFFFFFF;
    localparam logic [31:0] REG_TMR1_RESET = 32'h0;
    localparam logic [31:0] REG_TMR1_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_TMRX = 12'h108;
    localparam logic [447:0] REG_TMRX_RW = 448'h0;
    localparam logic [447:0] REG_TMRX_RESET = 448'h0;
    localparam logic [447:0] REG_TMRX_KNOWN = 448'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF;
    localparam logic [11:0] REG_LOCKOUT = 12'h140;
    localparam logic [31:0] REG_LOCKOUT_RW = 32'h0;
    localparam logic [31:0] REG_LOCKOUT_RESET = 32'h0;
    localparam logic [31:0] REG_LOCKOUT_KNOWN = 32'hFFFFFFFE;
    localparam logic [11:0] REG_MAXPEC = 12'h144;
    localparam logic [31:0] REG_MAXPEC_RW = 32'h0;
    localparam logic [31:0] REG_MAXPEC_RESET = 32'hC350;
    localparam logic [31:0] REG_MAXPEC_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_AVGPEC = 12'h148;
    localparam logic [31:0] REG_AVGPEC_RW = 32'h0;
    localparam logic [31:0] REG_AVGPEC_RESET = 32'h0;
    localparam logic [31:0] REG_AVGPEC_KNOWN = 32'h0;
    localparam logic [11:0] REG_REDCAP = 12'h14C;
    localparam logic [31:0] REG_REDCAP_RW = 32'h0;
    localparam logic [31:0] REG_REDCAP_RESET = 32'h0;
    localparam logic [31:0] REG_REDCAP_KNOWN = 32'hFFFFFFFE;
    localparam logic [11:0] REG_TTTEMP = 12'h150;
    localparam logic [31:0] REG_TTTEMP_RW = 32'hFFFF7F;
    localparam logic [31:0] REG_TTTEMP_RESET = 32'hD0B028;
    localparam logic [31:0] REG_TTTEMP_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_VID = 12'h300;
    localparam logic [31:0] REG_VID_RW = 32'h0;
    localparam logic [31:0] REG_VID_RESET = 32'h42460001;
    localparam logic [31:0] REG_VID_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_GEO_R1 = 12'h304;
    localparam logic [31:0] REG_GEO_R1_RW = 32'h0;
    localparam logic [31:0] REG_GEO_R1_RESET = 32'h4;
    localparam logic [31:0] REG_GEO_R1_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_GEO_R2 = 12'h308;
    localparam logic [31:0] REG_GEO_R2_RW = 32'h0;
    localparam logic [31:0] REG_GEO_R2_RESET = 32'h20;
    localparam logic [31:0] REG_GEO_R2_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_GEO_R3 = 12'h30C;
    localparam logic [31:0] REG_GEO_R3_RW = 32'h0;
    localparam logic [31:0] REG_GEO_R3_RESET = 32'h400;
    localparam logic [31:0] REG_GEO_R3_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_GEO_R4 = 12'h310;
    localparam logic [31:0] REG_GEO_R4_RW = 32'h0;
    localparam logic [31:0] REG_GEO_R4_RESET = 32'h40;
    localparam logic [31:0] REG_GEO_R4_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_GEO_R5 = 12'h314;
    localparam logic [31:0] REG_GEO_R5_RW = 32'h0;
    localparam logic [31:0] REG_GEO_R5_RESET = 32'h80;
    localparam logic [31:0] REG_GEO_R5_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_MAXDLU = 12'h318;
    localparam logic [31:0] REG_MAXDLU_RW = 32'h0;
    localparam logic [31:0] REG_MAXDLU_RESET = 32'h40;
    localparam logic [31:0] REG_MAXDLU_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_ZONES = 12'h31C;
    localparam logic [31:0] REG_ZONES_RW = 32'h0;
    localparam logic [31:0] REG_ZONES_RESET = 32'h20;
    localparam logic [31:0] REG_ZONES_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_ZONESZ = 12'h320;
    localparam logic [31:0] REG_ZONESZ_RW = 32'h0;
    localparam logic [31:0] REG_ZONESZ_RESET = 32'h40000;
    localparam logic [31:0] REG_ZONESZ_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_ADMID = 12'h324;
    localparam logic [31:0] REG_ADMID_RW = 32'h0;
    localparam logic [31:0] REG_ADMID_RESET = 32'h3FFF;
    localparam logic [31:0] REG_ADMID_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_RDCFG = 12'h330;
    localparam logic [31:0] REG_RDCFG_RW = 32'h771;
    localparam logic [31:0] REG_RDCFG_RESET = 32'h530;
    localparam logic [31:0] REG_RDCFG_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_BLKCFG = 12'h334;
    localparam logic [31:0] REG_BLKCFG_RW = 32'h31;
    localparam logic [31:0] REG_BLKCFG_RESET = 32'h20;
    localparam logic [31:0] REG_BLKCFG_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_RDLIM = 12'h338;
    localparam logic [31:0] REG_RDLIM_RW = 32'hFFFFF;
    localparam logic [31:0] REG_RDLIM_RESET = 32'h7A120;
    localparam logic [31:0] REG_RDLIM_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_WRCFG = 12'h33C;
    localparam logic [31:0] REG_WRCFG_RW = 32'hFFFFFF;
    localparam logic [31:0] REG_WRCFG_RESET = 32'h108040;
    localparam logic [31:0] REG_WRCFG_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_THCFG = 12'h340;
    localparam logic [31:0] REG_THCFG_RW = 32'hFFFFFF;
    localparam logic [31:0] REG_THCFG_RESET = 32'hAD80D2;
    localparam logic [31:0] REG_THCFG_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_THPER = 12'h344;
    localparam logic [31:0] REG_THPER_RW = 32'hFFFFFF;
    localparam logic [31:0] REG_THPER_RESET = 32'h186A0;
    localparam logic [31:0] REG_THPER_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_THGAP = 12'h348;
    localparam logic [31:0] REG_THGAP_RW = 32'hFFFFFFFF;
    localparam logic [31:0] REG_THGAP_RESET = 32'h8000015;
    localparam logic [31:0] REG_THGAP_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_STAT = 12'h350;
    localparam logic [31:0] REG_STAT_RW = 32'h0;
    localparam logic [31:0] REG_STAT_RESET = 32'h0;
    localparam logic [31:0] REG_STAT_KNOWN = 32'hFFF0C000;
    localparam logic [11:0] REG_TEMP = 12'h354;
    localparam logic [31:0] REG_TEMP_RW = 32'h0;
    localparam logic [31:0] REG_TEMP_RESET = 32'h0;
    localparam logic [31:0] REG_TEMP_KNOWN = 32'hFF00;
    localparam logic [11:0] REG_COPY = 12'h358;
    localparam logic [31:0] REG_COPY_RW = 32'h0;
    localparam logic [31:0] REG_COPY_RESET = 32'h0;
    localparam logic [31:0] REG_COPY_KNOWN = 32'h0;
    localparam logic [11:0] REG_JOB = 12'h35C;
    localparam logic [31:0] REG_JOB_RW = 32'h0;
    localparam logic [31:0] REG_JOB_RESET = 32'h0;
    localparam logic [31:0] REG_JOB_KNOWN = 32'h3FF0000;
    localparam logic [11:0] REG_PECNOW = 12'h360;
    localparam logic [31:0] REG_PECNOW_RW = 32'h0;
    localparam logic [31:0] REG_PECNOW_RESET = 32'h0;
    localparam logic [31:0] REG_PECNOW_KNOWN = 32'hFFFF0000;
    localparam logic [11:0] REG_BLOCKS = 12'h364;
    localparam logic [31:0] REG_BLOCKS_RW = 32'h0;
    localparam logic [31:0] REG_BLOCKS_RESET = 32'h0;
    localparam logic [31:0] REG_BLOCKS_KNOWN = 32'h0;
    localparam logic [11:0] REG_SPARE = 12'h368;
    localparam logic [31:0] REG_SPARE_RW = 32'h0;
    localparam logic [31:0] REG_SPARE_RESET = 32'h0;
    localparam logic [31:0] REG_SPARE_KNOWN = 32'hFFFFFFF8;
    localparam logic [11:0] REG_ISTAT = 12'h370;
    localparam logic [31:0] REG_ISTAT_RW = 32'h0;
    localparam logic [31:0] REG_ISTAT_RESET = 32'h0;
    localparam logic [31:0] REG_ISTAT_KNOWN = 32'hFFFF8000;
    localparam logic [11:0] REG_IMASK = 12'h374;
    localparam logic [31:0] REG_IMASK_RW = 32'h7FFF;
    localparam logic [31:0] REG_IMASK_RESET = 32'h0;
    localparam logic [31:0] REG_IMASK_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_LOGKIND = 12'h378;
    localparam logic [31:0] REG_LOGKIND_RW = 32'h7FF;
    localparam logic [31:0] REG_LOGKIND_RESET = 32'h6EE;
    localparam logic [31:0] REG_LOGKIND_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_CTRL = 12'h37C;
    localparam logic [31:0] REG_CTRL_RW = 32'h0;
    localparam logic [31:0] REG_CTRL_RESET = 32'h0;
    localparam logic [31:0] REG_CTRL_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_NERR = 12'h380;
    localparam logic [31:0] REG_NERR_RW = 32'h0;
    localparam logic [31:0] REG_NERR_RESET = 32'h0;
    localparam logic [31:0] REG_NERR_KNOWN = 32'h0;
    localparam logic [11:0] REG_NLINK = 12'h384;
    localparam logic [31:0] REG_NLINK_RW = 32'h0;
    localparam logic [31:0] REG_NLINK_RESET = 32'h0;
    localparam logic [31:0] REG_NLINK_KNOWN = 32'h0;
    localparam logic [11:0] REG_NSNAP = 12'h388;
    localparam logic [31:0] REG_NSNAP_RW = 32'h0;
    localparam logic [31:0] REG_NSNAP_RESET = 32'h0;
    localparam logic [31:0] REG_NSNAP_KNOWN = 32'h0;
    localparam logic [11:0] REG_NLOST = 12'h38C;
    localparam logic [31:0] REG_NLOST_RW = 32'h0;
    localparam logic [31:0] REG_NLOST_RESET = 32'h0;
    localparam logic [31:0] REG_NLOST_KNOWN = 32'h0;
    localparam logic [11:0] REG_TIME = 12'h390;
    localparam logic [31:0] REG_TIME_RW = 32'h0;
    localparam logic [31:0] REG_TIME_RESET = 32'h0;
    localparam logic [31:0] REG_TIME_KNOWN = 32'h0;
    localparam logic [11:0] REG_JOBZ = 12'h394;
    localparam logic [31:0] REG_JOBZ_RW = 32'hFFFFFFFF;
    localparam logic [31:0] REG_JOBZ_RESET = 32'h0;
    localparam logic [31:0] REG_JOBZ_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] REG_SCRATCH = 12'h3F8;
    localparam logic [31:0] REG_SCRATCH_RW = 32'hFFFFFFFF;
    localparam logic [31:0] REG_SCRATCH_RESET = 32'h0;
    localparam logic [31:0] REG_SCRATCH_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_ID = 12'h000;
    localparam logic [31:0] AON_ID_RW = 32'h0;
    localparam logic [31:0] AON_ID_RESET = 32'h10000;
    localparam logic [31:0] AON_ID_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_STS = 12'h004;
    localparam logic [31:0] AON_STS_RW = 32'h0;
    localparam logic [31:0] AON_STS_RESET = 32'h61;
    localparam logic [31:0] AON_STS_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_RID = 12'h008;
    localparam logic [31:0] AON_RID_RW = 32'h0;
    localparam logic [31:0] AON_RID_RESET = 32'h1;
    localparam logic [31:0] AON_RID_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_MADDR = 12'h010;
    localparam logic [63:0] AON_MADDR_RW = 64'hFFFFF000;
    localparam logic [63:0] AON_MADDR_RESET = 64'h0;
    localparam logic [63:0] AON_MADDR_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] AON_PWR = 12'h018;
    localparam logic [63:0] AON_PWR_RW = 64'hFFFFFFFF;
    localparam logic [63:0] AON_PWR_RESET = 64'hFFFFFFFF00000000;
    localparam logic [63:0] AON_PWR_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] AON_UCONFIG = 12'h058;
    localparam logic [31:0] AON_UCONFIG_RW = 32'h0;
    localparam logic [31:0] AON_UCONFIG_RESET = 32'h402;
    localparam logic [31:0] AON_UCONFIG_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_CAP = 12'h098;
    localparam logic [31:0] AON_CAP_RW = 32'h0;
    localparam logic [31:0] AON_CAP_RESET = 32'h700F0;
    localparam logic [31:0] AON_CAP_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_VPR = 12'h200;
    localparam logic [31:0] AON_VPR_RW = 32'h0;
    localparam logic [31:0] AON_VPR_RESET = 32'h2040005;
    localparam logic [31:0] AON_VPR_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_VSTART = 12'h204;
    localparam logic [63:0] AON_VSTART_RW = 64'h0;
    localparam logic [63:0] AON_VSTART_RESET = 64'h22000000210;
    localparam logic [63:0] AON_VSTART_KNOWN = 64'hFFFFFFFFFFFFFFFF;
    localparam logic [11:0] AON_VOLT = 12'h210;
    localparam logic [159:0] AON_VOLT_RW = 160'h0;
    localparam logic [159:0] AON_VOLT_RESET = 160'h5000001020000000007050001020000020500;
    localparam logic [159:0] AON_VOLT_KNOWN = 160'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF;
    localparam logic [11:0] AON_VOLT_OK = 12'h240;
    localparam logic [31:0] AON_VOLT_OK_RW = 32'h1;
    localparam logic [31:0] AON_VOLT_OK_RESET = 32'h0;
    localparam logic [31:0] AON_VOLT_OK_KNOWN = 32'hFFFFFFFF;
    localparam logic [11:0] AON_DIE = 12'h244;
    localparam logic [31:0] AON_DIE_RW = 32'h0;
    localparam logic [31:0] AON_DIE_RESET = 32'h0;
    localparam logic [31:0] AON_DIE_KNOWN = 32'hFFE00000;
    localparam logic [11:0] AON_CHANNELS = 12'h248;
    localparam logic [191:0] AON_CHANNELS_RW = 192'h0;
    localparam logic [191:0] AON_CHANNELS_RESET = 192'h0;
    localparam logic [191:0] AON_CHANNELS_KNOWN = 192'hFFFFFFF8FFFF0000FFFF0000FFFF0000FFFF0000FFFF0000;
endpackage
`default_nettype wire
