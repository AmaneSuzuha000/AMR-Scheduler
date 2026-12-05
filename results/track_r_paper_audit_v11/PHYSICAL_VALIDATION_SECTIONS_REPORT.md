# Track R (`P6`) · Lightweight Continuous-Kinematics Validation Sections (Directions A & B)

- **Fidelity Scope**: `F2` continuous unicycle kinematics + `AdaptiveServoDock` closed-loop servo + native Rust `MetricShield` (`native_active=True`; not on-site F3 factory certification).

## Section A-Phys · Direction A (`BMF-FJ` Bogie Overhaul Continuous Replay, 10 seeds)

- **Contacts**: `0` / 10 runs
- **Mean Minimum Active Clearance**: `0.235 m`
- **Mean Continuous-vs-Discrete Makespan Drift**: `7.936%`
- **Closed-Loop `AdaptiveServoDock` Convergence (`pos_err < 0.025 m`)**: `True`

## Section B-Phys · Direction B (`DETA` Crossing Admission Continuous Replay, 10 seeds)

- **Contacts**: `0` / 10 runs
- **Mean Minimum Crossing Clearance**: `6.800 m`
- **Mean Max Observed Admission Wait**: `220.00 s`
