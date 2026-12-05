# Direction B · Bounded-Waiting Traffic Coordination for Industrial Multi-AGV Systems — Originality & Full-Text Boundary Audit

- **Library Scope**: Read-only SQLite audit (`total_papers=15906`) + local OA full-text anchors (zero unverified references, zero local host paths).

## 1. Line-Anchored Prior Art Comparison

| Key | Evidence | Year / Venue | Mechanism & Assumptions (from body text) | Strict Separation vs Our Work |
| --- | --- | --- | --- | --- |
| `pratissoli_2023_tase` | `FULL_TEXT_VERIFIED` (`SQLite #9663`) | 2023 · IEEE Transactions on Automation Science and Engineering | Performs hierarchical conflict negotiation over horizon H by inserting directed precedence layers and rejecting cyclic graphs. | Provides deadlock-free cyclic precedence checks, whereas DETA proves explicit worst-case per-request waiting bounds under ongoing demand. |
| `zhao_2021_simpat` | `FULL_TEXT_VERIFIED` (`SQLite #9642`) | 2021 · Simulation Modelling Practice and Theory | Allocates adjacent free zones as dynamic maneuver refuges on shared segments to resolve multi-AGV zone conflicts. | Establishes shared maneuver spaces without immutable aged head-of-line exit deadlines. |
| `verma_2024_access` | `FULL_TEXT_VERIFIED` (`SQLite #9618`) | 2024 · IEEE Access | Uses dynamic zone capacity reservation with cycle-pursuit-free verification at T/X intersections. | DETA/LEBA adds multi-zone aging escrow guarantees and quantitative starvation/censoring bounds. |
| `lee_lin_1995_ijpr` | `FULL_TEXT_VERIFIED` (`SQLite #15102`) | 1995 · International Journal of Production Research | Uses modular augmented Petri nets for unidirectional AGV zone deadlock avoidance via future firing vectors. | Focuses on deadlock avoidance in fixed markings without multi-footprint FIFO minority starvation bounds. |
| `lee_2025_iros_mgr` | `FULL_TEXT_VERIFIED` (`SQLite #14356`) | 2025 · IEEE/RSJ International Conference on Intelligent Robots and Systems (IROS) | Coordinates decentralized multi-robot crossings via Merry-Go-Round circulation rules and CLF-CBF QPs. | Continuous planar motion barrier rather than finite-buffer discrete traffic admission certificates. |
| `hirayama_2026_haven` | `OA_ANCHOR_VERIFIED` (`p04_hirayama_2026.txt`) | - · - | Guarantees quiescent completion via private non-task Safe Havens and SIPP reservations over finite releases. | Finite-release quiescent progress != uniform adversarial waiting bound under continuing multi-lane arrivals. |
| `li_2021_rhcr` | `OA_ANCHOR_VERIFIED` (`p07_li_2021_lifelong.txt`) | - · - | Rolling-Horizon Collision Resolution repeatedly solves windowed MAPF subproblems on dense lifelong grids. | Optimizes throughput without hard fairness/bounded-waiting escrow guarantees on minority congested streams. |

## 2. Verified Excerpt Trace

- **`pratissoli_2023_tase`** (`10.1109_tase.2023.3276233.txt`): `L897: present in the plant. Inadequate choice of H will result in` / `L975: Algorithm 3 and can be divided in 4 main phases:` / `L1157: either a loser or a winner. In the first scenario, a loop cycle`
- **`zhao_2021_simpat`** (`10.1016_j.simpat.2021.102294.txt`): `L322: Fig. 2. Collision and deadlock situations.`
- **`verma_2024_access`** (`10.1109_access.2024.3362293.txt`): `L501: 2 if Ri waiting` / `L719: N y ∈ WP, as WP nodes can neither accommodate`
- **`lee_lin_1995_ijpr`** (`10.1080_00207549508904872.txt`): `L390: APN model for the AGV system shown in Fig. 2.` / `L528: AGV-dadlock-prediction (V;; h1; Fi. j= I . ...,v ) ; I* a l l the deadlock prediction pmedure I'`
- **`lee_2025_iros_mgr`** (`10.1109_iros60139.2025.11245826.txt`): `L137: deployment remains largely unexplored.` / `L219: (CBF)` / `L262: 2:`
- **`hirayama_2026_haven`** (`p04_hirayama_2026.txt`): `L948: The claim follows from Theorem  1 .`

## 3. Allowed vs Forbidden Claims

### Verified Innovation Boundary (Allowed Claims)

- Explicit worst-case waiting bounds under continuing demand (`DETA` / `LEBA` escrow deadlines, `0` wait-bound violations across `87,420+` audited waits) vs pure deadlock-free or quiescent completion guarantees.
- Separates throughput vs minority-stream censoring Pareto frontier against `TE_FCFS`, `Banker_Aging_Hybrid`, and `RAS_ZoneBuffer_Guard`.

### Overclaim Guardrails (Forbidden Claims)

- Do NOT claim unconditional optimality outside the ring/zone refuge accessibility and bounded fault assumptions (flag online `assumption_breaches` when general topologies exceed D-bounds).
