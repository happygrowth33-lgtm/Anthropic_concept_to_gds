# Task: designer of the bridge to the other compute die and of the host link (step 10 of soc.md)
Work copy `$S/dbg/soc/brg`, work folder `$S/dbg/soc/work_brg`, mail file `$S/dbg/soc/mail/brg.md`. A checker works beside you from the first minute (`tb/soc/brg/`).
Read first: soc.md 3, 4, 5 (`far`, places 96 to 127, row 5, 6, 7), **12**, 13 (command 9, windows), 15, 17 (row 10, ports); `docs/design/mesh.md` (`mesh_end`, `o_ready`), `docs/design/ucie.md`; `rtl/ucie/ucie_adapter*.sv` with `tb/ucie/` (FDI side, flits of 256 bytes, 250 useful, repeat after errors); `rtl/link/npu_host*.sv` as an example of credits over the adapter.
The package has **two compute dies**. Operands, results and fixed weights cross between them at up to 236 GB/s each way; today nothing carries them, so no two compute dies have ever run together.
Build in `rtl/soc/`:
1. `bridge`: two UCIe modules (x64, 32 Gb/s, 250 GB/s useful each), each die turned against the other: the upper module sends memory words (2,117 bits in 133 units of 16 bits without gaps) and receives small packets (three per flit), the lower one the reverse. It clears `far`, gives an HWR word one of its places 96 to 127 and puts it into row 5 or 7, all else into row 6.
   What comes out of the mesh cannot be stopped (`mesh_end` with `o_ready` is allowed here, integrate_todo point 13): credits over the link, a full side must never stop the other direction.
2. `host_link`: one UCIe module to a host chiplet, AXI4 target of 512 bits; host writes become HWQ with single = 1, reads REQ with rkind HRD, registers by command 9; the ring of commands in HBM is the program's.
3. **Start and loss:** nothing may be accepted before the link is up (the same hole as in `rtl/link/npu_host.sv` line 93, found on 26 December: in reset it says "ready" and forgets), and after a lost link every word is either delivered once or reported as lost with its place.
Clock: the receive clocks of the modules are their own; every crossing through `soc_sync`/`gray_port`.
Numbers to reach: 236 GB/s of memory words and 188 GB/s of small packets each way at once, delay from mesh to mesh, area against 0.1 mm2, 1.15 GHz after synthesis.
Page: `docs/design/bridge.md`. Milestones: port list with timing rules 17:10 UTC; first complete version lint clean 17:50; two bridges back to back carry one word 18:30; report 21:00 UTC.
