# ucb-ucie: numbers taken from the open UCIe stack of UC Berkeley

| | |
|---|---|
| Repository | https://github.com/ucb-bar/ucie |
| Commit | `179eb1a38d554e645f2c0ab2203a4eae8104702d` |
| Licence | BSD 3-Clause, see `LICENSE` (an unchanged copy) |
| Copyright | Copyright (c) 2026, The Regents of the University of California (Regents) |

None of their files is in this repository. Their stack is written in Chisel, for the standard package with up to 16 lanes and
for the Raw Format only. Constants and formats were read from it and written again in SystemVerilog, because the UCIe
specification was not at hand. The files that contain them name the origin in their header.

| Taken | From (`scala/src/uciedigital/`) | Now in |
|---|---|---|
| Scrambler: polynomial, eight seeds, seed by lane number modulo 8 | `logphy/modules/mainband/UcieLFSR.scala` | `rtl/ucie/ucie_phy_pkg.sv` |
| Bytes to lanes | `logphy/objects/MainbandByteMap.scala` | same |
| Valid lane 1111 0000 | `logphy/objects/ValidFraming.scala` | same |
| Sideband: header fields, opcodes, parity bits, codes of the messages | `sideband/objects/SidebandMessageEncodings.scala`, `SidebandTypes.scala`, `SidebandParity.scala`, `sideband/bundles/SidebandBundles.scala` | same, `rtl/ucie/ucie_adapter_pkg.sv` |
| Fields of the parameter message MBINIT.PARAM | `logphy/modules/linktraining/MBInitSM.scala` | `rtl/ucie/ucie_phy_pkg.sv` |
| Numbers and order of the training states | `common/LtsmStates.scala`, `logphy/modules/linktraining/*.scala` | `rtl/ucie/ucie_phy_pkg.sv`, `ucie_logphy_ltsm.sv` |
| States of the RDI, code of 32 GT/s | `rdi/Rdi.scala`, `common/Types.scala` | `rtl/ucie/ucie_phy_pkg.sv` |
| Exchange of capabilities and of Req/Rsp.Active between the adapters | `d2dadapter/modules/AdapterInitSM.scala`, `AdapterLSM.scala` | `rtl/ucie/ucie_adapter_lsm.sv` |

What the package file marks with [M] is not from Berkeley but from memory of the specification, not checked against the document:
the four spare lanes of the advanced package and their coding.
