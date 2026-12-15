# Documentation Index

## Public Platform Guides & Reference

| Guide | Scope |
| --- | --- |
| [English portal](../README.md) · [简体中文门户](../README_zh.md) | Platform overview, industrial applications, architecture, and quick start |
| [Unified Industrial Operations Console](../web/README.md) | Six workbenches, five guided demos, REST/WS API, and control-plane security |
| [System architecture](architecture/ARCHITECTURE.md) | Five-layer architecture, unified Rust workspace, operational presets, and boundaries |
| [Security & safety policy](../SECURITY.md) | Fail-closed actuation default, Rust FFI memory safety, RBAC, and vulnerability reporting |
| [Railway overhaul operating guide](RAILWAY_SMART_OVERHAUL_AGV_SOP.md) | Workshop processes, sublines, and material-flow operating procedures |
| [Model abstraction specification](MODEL_ABSTRACTION_SPEC.md) | Process topologies, fleet capabilities, and strict inventory semantics |
| [Onsite robot commissioning guide](ONSITE_ROBOT_COMMISSIONING_GUIDE.md) | Pre-commissioning checklist, SE(2) calibration, and hardware acceptance boundary |
| [Gazebo integration](../tools/ros2/amr_gazebo_guard/README.md) · [ROS 2 docking servo](../tools/ros2/wheelset_axis_servo/README.md) | Physical 1:25 workshop simulation and ROS 2 execution packages |
| [RAWSim-O live integration](../interop/LIVE.md) · [Protocol reference](../PROTOCOLS.md) | External simulator bridges and live JSON Lines / VDA 5050 interfaces |
| [Changelog](../CHANGELOG.md) | Public release history and notable platform changes |
| [Contributing](../CONTRIBUTING.md) · [Third-party SBOM (CycloneDX 1.5)](THIRD_PARTY_SBOM.cdx.json) | Verification commands, CI engineering gates, and software bill of materials |

## Research Notes & Baseline Audits

| Document | Scope |
| --- | --- |
| [EJOR 2026 integrated scheduling paper absorption](research/ejor_2026_06_038_absorption.md) | Reading notes for DOI `10.1016/j.ejor.2026.06.038`, IS3AP model/matheuristic/experiments, and implications for AMR-Scheduler |
| [Stage A algorithm baseline freeze](research/stage_a_algorithm_baseline_freeze.md) | Canonical v4.1 five-layer taxonomy, provider/flag mapping, algorithm inventory, objectives, call sites, and test gaps at `4251877` |
| [Stage B unified formulation and evaluator pilot](research/stage_b_unified_formulation_and_pilot.md) | Unified math specification, canonical lexicographic evaluator contract, B0/B1/B2 pilot protocol and exploratory results |
| [Stage B pilot raw results](research/stage_b_pilot_R1_19_1800.json) | Paired 3-seed development pilot JSON with source hashes and per-run objective records |
