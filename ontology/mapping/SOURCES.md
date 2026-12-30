# Sources for the SoC mapping

The design references and result paths point to [the source revision c7a3497](https://github.com/happygrowth33-lgtm/Anthropic_concept_to_gds/tree/c7a349799b765724603b5a0f43693a98dc12babf). The snapshot retains earlier test results and local checks separately. Use [the review guide](README.md) to interpret the links, data and open questions.

HBF excerpts and page references come from the Open Compute Project's [High Bandwidth Flash (HBF) High-Level Base Die Specification, version 0.7.0](https://www.opencompute.org/documents/ocp-hbf-architecture-specification-v0-7-0-final-pdf), August 3, 2026, by Chinnakrishnan Ballapuram of Sandisk Corporation and Dongsop Lee of SK hynix. Section 1.1 identifies the Modified OWFa 0.9 Final Specification Agreement and the treatment of the appendices. See the [OCP agreements](https://www.opencompute.org/contributions/templates-agreements) and [source checksums](mapwork/source-hashes.txt).

The extracted rows, translated summaries and proposed links reflect the project's review. Consult the cited edition for the specification text and tables. The UCIe entries cover HBF requirements and project materials. Full UCIe 3.0 and AoU 0.8 conformance remains unverified.

UCIe © 2022–2025 UNIVERSAL CHIPLET INTERCONNECT EXPRESS, INC. All rights reserved.

The [NAND, TSV and production review](qualification-review.csv) distinguishes HBF-derived requirements, local design targets and proposed checks. The per-row references link to the specification or to the pinned revision of the design notes and RTL. The 32+1 spare allocation comes from the project's HBF test design. Physical placement, materials, defect distributions and lifetime qualification require supplier and process data.

[Bench results](mapwork/ac/runs/storage.json) record tests, commands, source tree IDs and the digest of the added vertical-interface test. [Selected log lines](mapwork/ac/runs/storage-summary.log) also preserve the excluded default configuration of the invalid-block test. The [replay script](mapwork/ac/qualification/replay.py) runs the counted configurations on a temporary export at the same revision.

The [SDD allocation](sdd-path.csv) is a project draft. Its architecture goals refer to decisions and objectives in [objects.toml](../objects.toml). The SoC requirements cite the HBF specification and the [NPU design brief](../../docs/design/soc.md). The brief places PCIe and the host chiplet outside this design. The [layout report](../../docs/layout_state.md) provides block stages and violations at the design revision. The four management levels, shared assignments and proposed work do not establish customer approval, production readiness or additional hardware test results.
