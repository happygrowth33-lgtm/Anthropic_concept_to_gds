> **Notes of the designer of this block**, written for the other designers while the work went on. `$S` = their scratch folder, which is not in this repository.

# Layout of the smaller blocks of a channel: adapter, hbf_route, hbf_mgt, hbf_boot, sideband, synchronisers

Files: RTL and benches `lay/rtl_host` (copy of the shared state, newest version merged with `lay/host/update.sh`); adapter `ucie_repo/rtl/ucie`, unchanged (state of 13:01, after the outside review);
flow `lay/flow/{ucie_adapter_wrap,hbf_mgt,hbf_route,hbf_boot,hbf_sync_all,hbf_sbreg,hbf_sbreg_host,hbf_base_die_fdi,hbf_cmd}.mk`, pins `lay/flow/pins/`, power grid
the common one (`flow/pdn.tcl`). **Everything again for a newer RTL: `bash lay/host/runs.sh`** (or `runs.sh adapter`, `route`, `mgt`, `boot`, `sync`, `sbreg`, `sbhost`, `fdi`, `cmd`).

## State
Table at the end of the work; until then `lay.py status hbf_`, `lay/plan/ready.md`.

## Changes of the RTL and why
A wire with repeaters takes 0.60 ps/um (TT), so 1,000 ps reach about 700 um with logic at both ends; the strip is 644 x 2,488 um.

| block | change | why |
|---|---|---|
| hbf_mgt (new) | hbf_csr, hbf_log with its memory 256 x 128 and hbf_therm in one macro, a register at every pin that crosses the strip | otherwise all wires between them would be pins of three small macros; the memory of the log lets only metal 5 and up over it, so it belongs into a core with metal 6 and 7 |
| hbf_csr | settings of the read path change only when hbf_route has a gap and hbf_rd_core has been idle for 16 cycles in a row; the next command goes 16 cycles later | outside review 1.13, and up to eight registers in the wires `rd_idle` and `cfg_*`; the shared file does it with `fl_idle && rd_idle` in one cycle |
| hbf_route <-> hbf_csr | serial link of 32 bits each way (`hbf_adm_rt`, `hbf_way`) in place of 4,888 wires; a place per port and kind, so nobody waits for another port; settings of the read path change only in a gap (`cfg_ask`, `cfg_free`) | the two blocks stand 480 um apart. An ADMIN write holds up the write data behind it at its port for about 50 cycles |
| hbf_route | eight halves (port x direction), each with its own copies of the common state (`hbf_tap`), one register more on the way between the halves and what they share | the block is 627 um wide: a common state in the middle would reach 310 um in every cycle |
| hbf_boot | tables, sequencer and folded decoder stay in hbf_boot; what touches the 1,152-bit data of the core dies went to `hbf_boot_dat` inside write's hbf_dat; between them 100 + 90 wires with 2 registers (`MR_WAY`) | these cells stand at the pins of the core dies, over the whole width of the channel |
| bch_dec_seq (new) | decoder of the start-up: the same answer bit for bit (200,000 words compared, 0 different) in 88 cycles in place of 9 | an eighth of the area of `bch_dec`; it reads a few dozen pages per start |
| hbf_cmd | `MR_LAT`: cycles from `mp_valid` to `mr_phys`, 4 in write's hbf_dat | the table of the blocks (hbf_blk) stands outside the core, with registers on the way there and back |
| hbf_sync, hbf_sync_rst | one kept module `hbf_sync_ff` per bit with registers `meta` and `q`; parameter STAGES gone | see "Synchronisers" |

The neighbours see the same function but for latency. The start-up takes longer with the folded decoder: 79.2 us from power-up to the first command in the small
configuration of the bench (PL_LG = 4, BLK_LG = 3), 66.5 us after a reset.
In the full size with the times of real core dies (`tb/hbf_boot/run.py time PL_LG=7 BLK_LG=10 LB_W=6 SPARES=4 LIMIT=16000000 REST_LG=10`, simulated; before the split by the formula of that test):

| start | split, us | before, us |
|---|---|---|
| new device (each of the 128 x 69 factory marks costs one question more over the link) | 1,548.8 | 898.5 |
| contents given up after a loss of power | 700.0 | 534.5 |
| after an orderly stop (two erases, one new copy) | 8,401.1 | 8,237.8 |
| warm, after a reset | 242.1 | 191.0 |

## Outside review (pull request 1)
Merged with `lay/host/update.sh` at 12:25, 12:46, 13:04 and 13:28 UTC: hbf_csr_job, hbf_csr, hbf_route, hbf_route_join, hbf_therm, hbf_boot, hbf_sbreg_mux, hbf_sbreg, hbf_sbreg_host,
hbf_base_die_fdi, the adapter. In the split hbf_route the repair of 1.12 stands in both halves of a port (`ra_empty`, `wa_empty`); the fault itself did not occur there, because the halves see
the flush for 7 cycles longer. The assertion `a_steady` of tb_hbf_csr.sv covers a read core that is still busy; with the old rule it fails after 1,553 ns (`settings_under_traffic`).

## Tests in lay/rtl_host
`MGT=1` puts hbf_mgt in place of its parts, heat set by hand; `MGT=2` with the real hbf_therm: the tests then set the temperature (85, 100, 105 C) and not the state. New: `heat_by_itself`
(temperature wanders over all thresholds, STAT, TMON and the log follow). `exchange_after_exchange` cannot bring the second exchange nearer than 50 cycles to the first one here, because the data of an
ADMIN write take that long over the link; the case that rule `a_rise` is about does not exist in this version.
