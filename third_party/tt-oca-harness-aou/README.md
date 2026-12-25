# tt-oca-harness-aou (AXI over UCIe), RTL only

| | |
|---|---|
| Repository | https://github.com/tenstorrent/tt-oca-harness-aou |
| Commit | `ac2a05c2b9198d6647a7a5b4ba5bd571d32c3eb7` |
| Licence | Apache-2.0, see `LICENSE`, `NOTICE`, `COPYRIGHT` |
| Copyright | BOS Semiconductors, Tenstorrent USA Inc and contributors |

`RTL/` is the complete `RTL/` folder of that commit (67 source files, 4 file lists). `LICENSE`, `NOTICE` and `COPYRIGHT`
are copies too. **Nothing in them has been modified.** Documentation, register sources and the UVM test bench were left out.
This `README.md` is ours and replaces the one of the repository.

Check against a clone of the commit: `diff -r RTL <clone>/RTL`.

Who uses it: `rtl/link/hbf_link_core.sv` instantiates `AOU_TOP` with four resource planes, 512-bit AXI and a 256-byte FDI
(`FDI_CONFIG = FDI_CFG_SP_256B`). Everything that HBF needs beyond it lives in `rtl/link/`, not here. Three modules are part of
the folder but not used by that configuration: `AOU_2X1_ARBITER`, `AOU_SYNC_FIFO_NS1M_SREADY`, `AOU_UP_FIFO`.

What to know before relying on it:

- Its authors call it pre-release, evaluation quality. It implements the Basic Profile of the AoU specification only
  (10-bit IDs, 2-bit responses, 16 user bits as FLEX), not the HBF profile.
- `AOU_TPSRAM`, `AOU_SOC_SYNCHSR`, `AOU_SOC_GFMUX_LVT` and `AOU_SOC_BUF` are behavioural and have to be replaced by library cells.
- Verilator needs `tb/link/lint.vlt`: the authors run it with the same warnings switched off.
