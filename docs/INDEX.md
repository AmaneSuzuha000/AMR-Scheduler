# Documentation Index

## Part A: Public Platform Guides & Reference

| Guide | Scope |
| --- | --- |
| [English portal](../README.md) · [简体中文门户](../README_zh.md) | Platform overview, industrial applications, architecture, and quick start |
| [Unified Industrial Operations Console](../web/README.md) | Six workbenches, five guided demos, REST/WS API, and control-plane security |
| [System architecture](architecture/ARCHITECTURE.md) | Five-layer architecture, unified Rust workspace, operational presets, and boundaries |
| [Security & safety policy](../SECURITY.md) | Fail-closed actuation default, Rust FFI memory safety, RBAC, and vulnerability reporting |
| [Railway overhaul operating guide](RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes, sublines, and material-flow operating procedures |
| [Model abstraction specification](MODEL_ABSTRACTION_SPEC.md) | Process topologies, fleet capabilities, and strict inventory semantics |
| [Onsite robot commissioning guide](ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | Pre-commissioning checklist, SE(2) calibration, and hardware acceptance boundary |
| [Railway 01/02 maturity gap specification](RAILWAY01_02_MV5_GAP_SPEC.md) | Honest `MV0–MV6` maturity diagnostics and parking/loop requirements |
| [Requirements traceability matrix](REQUIREMENTS_TRACEABILITY_MATRIX.md) | End-to-end mapping from project requirements to verified tests and artifacts |
| [Gazebo integration](../tools/ros2/amr_gazebo_guard/README.md) · [ROS 2 docking servo](../tools/ros2/wheelset_axis_servo/README.md) | Physical 1:25 workshop simulation and ROS 2 execution packages |
| [RAWSim-O live integration](../interop/LIVE.md) · [Protocol reference](../PROTOCOLS.md) | External simulator bridges and live JSON Lines / VDA 5050 interfaces |
| [Contributing](../CONTRIBUTING.md) · [Third-party SBOM (CycloneDX 1.5)](THIRD_PARTY_SBOM.cdx.json) | Verification commands, CI engineering gates, and software bill of materials |

## Part B: Internal Research & Experimental Archives

- [Research portfolio](../RESEARCH_PORTFOLIO.md) maps scientific themes to source implementations and evidence packages.
- [Asset inheritance matrix](ASSET_INHERITANCE.md) records `I0–I5`/`HOLD` integration status, cross-version attribution boundaries, and 21-project C# governance.
- [Research roadmap](GRAND_PLAN.md) records architectural planning and milestone evolution.
- [Paper working materials](papers/) collect draft research directions and outlines.
- [Benchmark scenes](../scenes/benchmarks/v1/) and [results archive](../results/) preserve frozen scenario inputs, research evidence, and figures.
- [Changelog](../CHANGELOG.md) records full release history through `v2.15.0`.

| Release / Evidence Package | Report, Sealed Specs & Preserved Data |
| --- | --- |
| `v2.2.1` Demonstrator audit | [Acceptance matrix](../experiments/v221_demonstrator_audit/REQUIREMENTS_ACCEPTANCE_MATRIX.md) · [Manifest](../experiments/v221_demonstrator_audit/manifest.sha256) |
| `v2.4.0` Joint acceptance | [Report](../experiments/v240_joint_acceptance/V240_JOINT_ACCEPTANCE_REPORT.md) · [Manifest](../experiments/v240_joint_acceptance/manifest.sha256) |
| `v2.5.0` Joint closure | [Report](../experiments/v250_joint_closure/V250_JOINT_CLOSURE_REPORT.md) · [Manifest](../experiments/v250_joint_closure/manifest.sha256) |
| `v2.6.0` Integrated production & logistics | [Report](../experiments/v260_integrated_prod_logistics/V260_INTEGRATED_OPTIMIZATION_REPORT.md) · [Protocol spec](../experiments/v260_integrated_prod_logistics/p7_frozen_protocol.spec) · [Manifest](../experiments/v260_integrated_prod_logistics/manifest.sha256) |
| `v2.7.0` Commitment-aware dynamic opt | [Report](../experiments/v270_commitment_dynamic_opt/V270_COMMITMENT_DYNAMIC_OPT_REPORT.md) · [Protocol spec](../experiments/v270_commitment_dynamic_opt/p7_v270_frozen_protocol.spec) · [Manifest](../experiments/v270_commitment_dynamic_opt/manifest.sha256) |
| `v2.8.0` High-concurrency traffic & CBF | [Report](../experiments/v280_high_concurrency_traffic/V280_HIGH_CONCURRENCY_TRAFFIC_REPORT.md) · [Protocol spec](../experiments/v280_high_concurrency_traffic/p6_v280_frozen_protocol.spec) · [Manifest](../experiments/v280_high_concurrency_traffic/manifest.sha256) |
| `v2.9.0` SGM-MEMIR & dual-certified CRC-LNS | [Report](../experiments/v290_world_sota/V290_WORLD_SOTA_REPORT.md) · [Protocol spec](../experiments/v290_world_sota/p_v290_frozen_protocol.spec) · [Manifest](../experiments/v290_world_sota/manifest.sha256) |
| `v2.10.0` Layout co-design, CRC-LNS v3 & HIL | [Report](../experiments/v2100_codesign_sota/V2100_CODESIGN_SOTA_REPORT.md) · [Protocol spec](../experiments/v2100_codesign_sota/p_v2100_frozen_protocol.spec) |
| `v2.11.0` Fixed-layout bounds & cross-topo blind | [Report](../experiments/v2110_fixed_layout_cross_topo/V2110_FIXED_LAYOUT_CROSS_TOPO_REPORT.md) · [Algo freeze](../experiments/v2110_fixed_layout_cross_topo/p_v2110_algo_freeze.spec) · [Protocol spec](../experiments/v2110_fixed_layout_cross_topo/p_v2110_frozen_protocol.spec) |
| `v2.12.0` Capacity cuts, B4_Fair & A1_v2 | [Report](../experiments/v2120_scientific_breakthroughs/V2120_SCIENTIFIC_BREAKTHROUGH_REPORT.md) · [Algo freeze](../experiments/v2120_scientific_breakthroughs/p_v2120_algo_freeze.spec) · [Protocol spec](../experiments/v2120_scientific_breakthroughs/p_v2120_frozen_protocol.spec) |
| `v2.13.0` CoRe-Sched joint opt & IE workbench | [Report](../experiments/v2130_core_sched_ie/V2130_CORE_SCHED_AND_IE_REPORT.md) · [Algo freeze](../experiments/v2130_core_sched_ie/p_v2130_algo_freeze.spec) · [Protocol spec](../experiments/v2130_core_sched_ie/p_v2130_frozen_protocol.spec) |
| `v2.14.0` CoRe-Sched v2, CRC-LNS v4 & MAP02 HIL | [Report](../experiments/v2140_sota_frontier/V2140_CONVERGENCE_DELIVERY_REPORT.md) · [Algo freeze](../experiments/v2140_sota_frontier/p_v2140_algo_freeze.spec) · [Protocol spec](../experiments/v2140_sota_frontier/p_v2140_frozen_protocol.spec) |
| `v2.15.0` Full-stack security & FFI remediation | [Changelog (`v2.15.0`)](../CHANGELOG.md) · [Security policy](../SECURITY.md) · [SBOM](THIRD_PARTY_SBOM.cdx.json) |
