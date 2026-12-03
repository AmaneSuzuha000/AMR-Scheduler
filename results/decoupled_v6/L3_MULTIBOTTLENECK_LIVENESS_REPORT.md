# P04 Package C2 | Standalone L3 traffic regulation

The seven-slot preview controller found substantial headroom in the finite-buffer network. The frozen traffic regulator improved throughput over guarded Myopic MaxPressure, while its advantage over the spillback-aware OR and CMA-ES controls remained unresolved. At five distinct full-fleet candidates per epoch, the learned priority sampler improved episode throughput over congestion sorting and swap search, but showed no gain over random sampling or deadline-slack sorting. The liveness model gives a finite admission bound under explicit assumptions. On the tested workloads, enforcing the bound by global drain materially reduced throughput.

[Runner](../../experiments/decoupled_v6/l3_traffic_liveness/run_p04_l3_study.py) · [Episode results and statistics](DECOUPLED_V6_SUMMARY_MANIFEST.json) · [Liveness and starvation proofs](THEORY_LIVENESS_BOUNDED_STARVATION.md)

## Protocol and reproducibility

Run `python -B experiments\decoupled_v6\p04_l3_traffic_regulation\run_p04_l3_study.py` from the workspace. With NumPy, SciPy and Windows g++ it builds the three C++17 kernels in a temporary directory beside the runner, executes synchronously and writes `result.json`. Two full runs exited 0 in 32.32 s and 32.19 s. The runner produced 360 gate episodes (180 DEV and 180 OOD), 600 OOD fleet episodes and 240 OOD liveness episodes. It also passed 8,192 fixed-reservation Orig SIPP checks against independent time-expanded DP and 5,003 admission checks (5,000 exhaustive batch comparisons plus three structural examples). Every untimed field reproduced across runs. The SHA-256 of Python's sorted-key JSON serialization after dropping wall, pre-audit and per-decision timings is `c0db4173ff8459f4ea43624d3a8531be3e873fb87e1e38eb66510d96a2838c7c`. Source and workload hashes are in the results.

Training uses only seeds `2001..2010`. Evaluation uses `3001..3010`. For the preview audit, fixed, myopic, OR and oracle arms run before tuning. DEV CMA-ES initialization and the audit of that arm finish before SMDP training. The online CMA-ES arm continues to adapt within each independent episode from already observed events. All learned SMDP and fleet weights are fixed during OOD evaluation. The simulator, horizons, workload kernels, comparators and compact learning architectures are Package C2 design choices. Each paired inference family resamples 10 seed clusters (20,000 bootstrap draws, percentile 95% CI), enumerates sign assignments for the exact two-sided signed-rank test (zeros dropped and tied absolute differences averaged), then applies Holm–Bonferroni within the named family. Pooled effects average the balanced cells within each seed. CIs are marginal and significance uses adjusted p values. This design quantifies uncertainty across workloads conditional on one training run per learned policy.

## I. Finite-buffer spillback and preview headroom

Two exclusive gates feed a common finite store. Eastbound vehicles enter at gate 0 and leave through gate 1; westbound flow is the reverse. Each gate can serve at most one vehicle per slot, downstream departures occur first, and switching direction consumes one gate-slot. The store is shared across directions with capacity 2, 4 or 8 vehicles, so a blocked exit can occupy space needed by the opposite incoming stream. Each 144-slot episode includes asynchronous unequal arrival surges and exactly paired downstream service outages. OOD intensifies the waves, extends exit closures, and injects two additional closure bursts. The simulator includes an upstream queue for each direction. It records spillback when the intermediate store is full at the beginning of a slot and a source queue is waiting. Rejected injection intents and downstream-closure coincidences are recorded separately. The common guard enforces gate clearance and store capacity on every arm.

`Fixed_Phase` alternates every five slots. Guarded `Myopic_MaxPressure` uses local source-minus-intermediate differential for entry and intermediate pressure for exit, with phase-setup terms. `SpillbackAware_OR` enumerates phase pairs for two steps under persistence of current exit availability and penalizes high shared occupancy. `OnlineGGO_CMAES` learns four edge-priority weights using 12 DEV CMA-ES iterations, then updates the edge-priority parameter distribution once every 18 slots by replaying only the previous 18 slots from their recorded initial state. Edge use is updated by an EWMA, and the fitted weights alter metering decisions. This is a gate adaptation of the guidance optimization idea. `Oracle_Preview_H7` enumerates all nine phase pairs via exact memoized DP for up to seven slots, with true future arrivals and service availability and a completion-heavy score. It executes the first phase pair only. The headroom is relative to this privileged preview controller and does not represent a full-episode optimum or a bound on an implementable policy. `SMDP_TrafficRegulator` learns a linear action-value function with SARSA on phase/hold pairs, durations 1–3, and discounted within-macro reward for completions, waiting, switching and rejected entry. It uses 56 shuffled passes over the 30 DEV streams.

OOD means per 144-slot episode. Each cell shows **completions / upstream spillback slots / gate reversals**.

| Controller | \(B=2\) | \(B=4\) | \(B=8\) |
|---|---:|---:|---:|
| Fixed phase | 69.3 / 134.3 / 56.0 | 73.6 / 124.3 / 56.0 | 80.2 / 105.8 / 56.0 |
| Myopic MaxPressure | 92.6 / 127.8 / 18.8 | 92.7 / 113.7 / 36.0 | 97.9 / 88.9 / 44.0 |
| Spillback-aware OR | 95.1 / 14.9 / 6.0 | 101.6 / 24.2 / 16.6 | 108.4 / 6.8 / 26.2 |
| Online CMA-ES | 95.7 / 127.7 / 12.0 | 101.6 / 105.3 / 16.8 | 109.3 / 69.3 / 22.9 |
| Preview H7 | 118.1 / 122.6 / 13.2 | 118.8 / 59.6 / 14.7 | 118.8 / 45.6 / 14.7 |
| Frozen SMDP | 102.8 / 101.2 / 12.0 | 105.0 / 70.8 / 17.0 | 108.7 / 39.8 / 17.9 |

At \(B=2\), Myopic MaxPressure spends 127.8 slots in spillback, including 70.4 with one or more exits closed. At \(B=8\), MaxPressure still averages 44 direction changes, each consuming a gate-slot. The OR controller lowers spillback by **94.83 slots** pooled (CI **[−108.37, −76.90]**, Holm **0.018** for OR minus Myopic). Its lower occupancy comes with a direction tradeoff. At \(B=2\), it completes 81.2 eastbound and 13.9 westbound trips, versus 68.2 and 24.4 under MaxPressure and 62.1 and 56.0 under preview. At \(B=8\), the corresponding westbound figures are 39.7, 39.5 and 53.8. These are completion counts. A wait guarantee requires the separate admission model in Part III.

| Pooled OOD comparison | Δ completions | Paired 95% CI | Holm p |
|---|---:|---:|---:|
| Preview − Fixed | +44.20 | [38.37, 50.60] | .018 |
| Preview − Myopic | +24.17 | [21.57, 26.97] | .018 |
| Preview − OR | +16.87 | [13.97, 19.83] | .018 |
| Preview − CMA-ES | +16.37 | [13.97, 18.63] | .018 |
| SMDP − Fixed | +31.13 | [24.77, 37.93] | .018 |
| SMDP − Myopic | +11.10 | [7.57, 14.27] | .018 |
| SMDP − OR | +3.80 | [0.07, 7.43] | .141 |
| SMDP − CMA-ES | +3.30 | [−0.47, 6.47] | .141 |

The pre-SMDP DEV preview achieved 121.1/121.6/122.5 completions at \(B=2/4/8\). The best non-preview comparator among the fixed, myopic, OR and CMA-ES arms achieved 106.7/110.1/113.2. The SMDP closes part of the observed OOD gap. The OOD improvement over the stronger controls is unresolved under signed-rank testing and family correction.

## II. Learned full-fleet priorities with equal candidate budgets

Every decision samples or proposes a full permutation of all \(N\) robots. The compact encoder takes the first eight reference-path steps and applies temporal attention over path occupancy, co-location and swap demand, then spatial attention over other robots conditioned on path conflicts and proximity. P04 fixes the attention weights and learns a 15-parameter pointer-style policy. The next-step distribution is a softmax over remaining robots using the encoded features and conflict attention to the selected prefix. Every selected robot is masked. Hence all \(N!\) orders are in the action support. Training uses an episode-return policy gradient with a running state-independent time baseline, one candidate per epoch and six passes through 80 DEV map, seed, size and backend combinations per pass. The reward after the committed prefix is minus mean remaining distance to the two outstanding goals, plus penalties for all waits and a local feasible-progress failure (weights 7 and 9 inside the negative reward). The frozen coefficients are shared by both backends. DEV mean reward across the six passes stayed between −2.046 and −2.033.

Each OOD run lasts 48 steps with 12 planning epochs. In every epoch the five orders are **distinct** and evaluated exactly once under a common ranking cost (terminal remaining grid distance, first arrival time and infeasibility penalty). The best is chosen and its first four steps executed. Congestion and deadline-slack each have a primary deterministic order plus four deterministic score variants. A duplicate proposal from a deterministic family is repaired by a deterministic adjacent swap. Swap search starts from a congestion/urgency ordering and proposes four moves around the incumbent under the same selector. Candidate parity gives 36,000 evaluated permutations in total; it allows planner expansions and latency to vary.

`Orig_SIPP` uses earliest arrivals in safe intervals and static distance. `EA_CPSIPP_NoCone` is a discrete L3 adapter of the P01 plan and execution prices, with safe-waiting dominance, three labels per interval, and no cone. Both use unit-time vertex and opposing-edge reservations and a cap of 56 expanded labels per agent and candidate. Unplanned starts are held through the window until their turn. With no full goal-reaching path, the search can use a safe still-progressing prefix or wait at the start. It counts a local failure if a statically near goal is missed or a farther goal sees no progress. This conservative reservation model avoids committing conflicting paths and can freeze agents in dense aisles. The benchmark plans to the current goal, keeps the next goal available for post-execution scoring, and releases subsequent goals at rolling-window boundaries. Deadlines are per-request relative targets used for scoring and measurement.

### Mean completions by OOD cell

| Map | \(N\) | RL | Random | Congestion | Slack | Swap search |
|---|---:|---:|---:|---:|---:|---:|
| Warehouse | 40 | 29.15 | 31.45 | 26.70 | 29.55 | 24.50 |
| Warehouse | 80 | 12.60 | 12.85 | 11.85 | 10.85 | 11.30 |
| Warehouse | 120 | 2.95 | 1.95 | 2.30 | 2.60 | 1.55 |
| Corridor | 40 | 10.60 | 11.15 | 8.30 | 9.75 | 7.65 |
| Corridor | 80 | 13.35 | 12.45 | 12.00 | 12.60 | 11.55 |
| Corridor | 120 | 11.90 | 11.90 | 10.45 | 9.90 | 10.35 |

The OOD warehouse has 192 free cells; the corridor has 228. The densest warehouse cell has 62.5% occupancy and nearly stalls for every policy in this short horizon. The cap and unplanned-start holds limit the extent to which these rankings inform longer-horizon approaches. There were zero illegal transitions, vertex collisions or opposing-edge collisions in an independent audit of executed prefixes. This discrete safety result comes from the common reservation contract. It provides no guarantee of fleet progress in Part II.

| RL minus comparator | Δ completions | Paired 95% CI | Holm p | Orig / NoCone mean Δ |
|---|---:|---:|---:|---:|
| Random_Perm_K5 | −0.20 | [−0.97, 0.58] | .734 | −0.15 / −0.25 |
| CongestionSorted_Det | +1.49 | [0.73, 2.26] | .035 | +1.27 / +1.72 |
| Dynamic_DeadlineSlack_Priority | +0.88 | [−0.02, 1.68] | .102 | +0.47 / +1.30 |
| LocalSearch_Swap_K5 | +2.28 | [1.64, 2.92] | .008 | +2.12 / +2.43 |

After secondary correction across eight backend-specific comparisons, swap search trails RL on both backends (Holm .016 each), and congestion sorting trails RL on NoCone (Holm .035). No other backend-specific comparison is resolved. At \(N=120\), RL's P95 decision latency across maps was about 6.9 ms with Orig and 9.9 ms with NoCone; Random took 2.7 and 5.7 ms. At the equal candidate budget, learning shows a benefit against two particular structured priority families. The strongest observed mean ranking of Random on the pooled panel limits a superiority claim for learning.

## III. Capacity and guaranteed liveness

The trial uses three shared direction-exclusive zones of four to six footprint units each, with two-zone ring trips in both directions. Two-thirds of the fleet use unit footprint and one-third use double footprint, with different traversal distributions. Initial request times, per-vehicle routes, turnaround times and bounded faults are paired exogenously by seed. The closed-loop offered count and its direction mix can then differ across policies because service generates future requests. The minor direction has a 24% generation probability. Off-road parking is private and includes protected spare capacity. Each trial lasts 360 slots.

`PDG_Tarjan_DeadlockGuard` uses seven-slot alternating phase metering and protects one physical footprint unit at each entry before the tentative PDG check. `Banker_SafeState` tries the oldest feasible heads and accepts an entry only when an iterative completion sequence exists. The IFAC-2023-style arm uses hard current-zone claims, soft downstream occupancy scores and an age override after 16 slots, with SCC rejection on tentative entry. The soft claim can defer a fresh request with excessive predicted target contention. `Capacity_Greedy_NoLiveness` applies only physical zone capacity and compatibility, favoring majority flow. `MaxLive` adds exit escrow, exact head-batch optimization and an atomic Tarjan audit. The finite-threshold arms additionally make the oldest eligible head mandatory and drain existing traffic whenever it cannot yet fit. Certificates, endpoint capacity conditions, and the exact set over which the maximization holds are specified in the theory.

### Throughput, minority exposure and isolated compute

Each cell reports **total completions / minority completions / censored minority requests / P95 decision latency (ms)**. Counts are OOD means. P95 is pooled across 3,600 decisions per size and method and includes admission selection and its safety or liveness check, excluding queue bookkeeping, simulation and measurement export. At these fleet sizes the number of candidates depends on the three-zone topology, with up to six heads. The timings describe this kernel with small active occupancy.

| Admission controller | \(N=50\) | \(N=100\) | \(N=200\) |
|---|---:|---:|---:|
| Fixed metering + PDG | 211.0 / 51.2 / 10.8 / .0007 | 242.4 / 63.2 / 9.2 / .0008 | 238.3 / 79.8 / 21.1 / .0008 |
| Banker's safe state | 293.4 / 65.4 / 15.7 / .0004 | 325.4 / 56.7 / 30.2 / .0004 | 261.5 / 15.3 / 88.6 / .0004 |
| Hard/Soft/Age + PDG | 307.0 / 73.9 / 10.4 / .0013 | 359.7 / 76.2 / 21.6 / .0014 | 349.1 / 44.9 / 80.9 / .0014 |
| Capacity greedy | 6.9 / 0.4 / 10.0 / .0002 | 25.7 / 0.0 / 24.2 / .0002 | 33.9 / 0.0 / 52.2 / .0002 |
| MaxLive, no age rule | 227.4 / 49.8 / 16.8 / .0005 | 264.5 / 29.1 / 46.7 / .0005 | 257.5 / 31.7 / 76.3 / .0005 |
| MaxLive, \(A=36\) | 167.7 / 43.8 / 8.5 / .0005 | 177.8 / 42.3 / 17.4 / .0005 | 166.7 / 41.2 / 45.4 / .0005 |
| MaxLive, \(A=12\) | 149.6 / 39.4 / 9.0 / .0005 | 166.7 / 41.0 / 16.7 / .0005 | 158.6 / 38.2 / 44.7 / .0005 |
| MaxLive, \(A=0\) | 148.1 / 38.7 / 9.1 / .0005 | 159.0 / 37.5 / 18.3 / .0005 | 154.7 / 38.1 / 44.8 / .0005 |

Every capacity-greedy episode reached a structural lock, defined by the absence of a serial completion sequence for a nonempty residual holder set after hypothetically removing all releasable holders. Every guarded episode had zero such ticks and respected footprint and direction compatibility. Zero structural locks and an age preference alone do not establish bounded admission. The 90 finite-threshold MaxLive episodes had zero SCC rollbacks and zero observed violations of the release-rank-specific wait bound. The finite-population worst-case bounds for \(A=12\) are 911, 1,811 and 3,611 slots, each longer than the measured operating window. The theorem supplies the guarantee beyond the window.

At \(N=200\), adding \(A=12\) to escrow reduced mean throughput by **38.4%** (257.5 to 158.6), increased minority completions (31.7 to 38.2) and reduced the share of minority requests still waiting at the end (69.9% to 53.2%). The latter proportions use each arm's realized offered count. The observed maximum minority head age across seeds fell from 359 to 317 slots. The completed-only minority P95 moved from 261.2 to 287.0 slots as more minority requests entered service. These summaries describe different cohorts. \(A=36\) averaged 166.7 completions and 41.2 minority completions at this load while maintaining a looser bound. With \(A=12\) the policy drained for 272.3 of 360 slots and physically occupied 1,794.1 footprint-slots against 2,797.7 charged, demonstrating the cost of simultaneous exit escrow and facility-wide arbitration.

Pooling \(N\), \(A=12\) costs **91.50** completions relative to no-age escrow (CI **[−98.63, −86.00]**), **72.27** relative to fixed metering (CI **[−78.27, −67.07]**), **135.13** relative to Banker (CI **[−146.63, −122.60]**) and **180.30** relative to Hard/Soft/Age (CI **[−191.20, −171.77]**), with Holm **.025** for all four. Relative to unguarded greedy the gain is **136.13** (CI **[120.13, 150.17]**, Holm **.025**) because persistent locks destroy capacity. Tightening \(A=36\) to \(A=0\) costs **16.80** completions pooled (CI **[−20.07, −13.33]**, Holm **.025**). Tightening \(A=12\) to 0 costs **4.37** (CI **[−7.17, −1.47]**, Holm **.164**). The maximum censored minority age is unresolved for those two threshold contrasts (Holm **.773** each). The Hard/Soft arm achieves the highest measured throughput at every size, and fixed metering serves the most minority trips at \(N=200\). Thus the observed cost of the proven guarantee depends on the comparator and the requested bound. No-age escrow, Banker and the finite-threshold arms occupy different positions in the tradeoff.

## Full-text originality and fidelity

The locators below refer to UTF-8 extracts in the read-only library. The four-state judgments are made at the mechanism level.

| Source and full-text locator | Mechanism and local evidence | Originality state |
|---|---|---|
| **8667**, `10.1613_jair.1.20611.txt`, §§4.2–4.4, lines 419–500, 520–645, 769–918 and 927–1050. Fig. 2 at 547–577. §§5.1–5.3 and Tables 1–3 at 1134–1536. | The paper uses a total order, rolling prioritized SIPP, a path-length/initial-infeasibility selector, local wait-insertion repair, alternating temporal/spatial attention, masked autoregressive decoding and post-execution shaped reward. It trains PPO with \(K=1\), tests \(K=5\), and compares RH-PP at equal K in Tables 1–2. Table 3 has RH-CBS, RH-PBS, PIBT and WPPL. P04 exercises the same fleet permutation mechanism with REINFORCE, fixed conflict attention, a different SIPP reservation fallback and selector, a smaller horizon and candidate-matched structured opponents. | **已确认存在重合** for the learned permutation generator as a contribution. **有差异但贡献价值待证** for the two-backend equal-candidate benchmark. |
| **8888**, `10.48550_arxiv.2610.18186.txt`, §§2–3, lines 348–408, 413–511, 519–556, and §5 discussion up to 1144. | The method computes a shared CNN field once per timestep, reweights goal-conditioned finite route continuations, uses two entropy-regularized Sinkhorn allocation passes (swap penalty, then destination potentials), and executes one-step proposals after conflict resolution. It uses average-reward actor–critic trained on goal completions. P04 uses attention over agents' predicted conflicts and delegates coordinated multi-step movement to SIPP using a fleet permutation. Both learn traffic-sensitive decisions from multi-agent rollout. | **已确认存在差异** for decision variable and planner interface. |
| **9663**, `10.1109_tase.2023.3276233.txt`, §§III–IV at 346–436, 505–650, §V–VI at 690–1157, esp. §VI.B and Figs. 6–7 at 1041–1157. | The topological layer monitors sectors and capacity. The middle layer routes through subsectors, the roadmap layer predicts timed trajectories. Negotiation adds loser→winner AGV edges on each affected prediction slice between the onset of waiting and the forecast conflict. It updates delayed predictions, tests every layer for acyclicity and tries another winner if a cycle appears. P04 checks a current occupancy wait-for graph on tentative entry and certifies bounded progress separately by escrow, offline refuge access, bounded leg duration and global age priority. §VII includes an industrial deployment. | **已确认存在重合** for hierarchical graph-based cycle prevention. **有差异但贡献价值待证** for the explicit admission bound and measured cost of enforcing it. |
| `10.1609_aaai.v39i14.33614.txt`, §§3.1–3.2 at 294–304 and 361–416. | OnlineGGO uses traffic-conditioned cell-edge guidance for MAPF, including guide-path updating, and CMA-ES simulator fitting of the guidance network. P04 uses a four-weight metering policy with DEV initialization and online historical replay. | **已确认存在重合** for CMA-guided traffic weighting. **已确认存在差异** for action space and adaptation timescale. |
| `10.1016_j.simpat.2021.102294.txt`, lines 42–85, and `10.48550_arxiv.2608.26759.txt`, lines 41–83, 121–162. | Spare zones for local deadlock resolution and owner-only havens with reserved executable return suffixes give prior support for refuge invariants. | **已确认存在重合** for the refuge principle. |
| IFAC-2023 Hard/Soft/Anti-Starvation style | The experimental arm is an operationalized comparator with disclosed entry, soft lookahead and aging rules. The exact intended citation and publication-level fidelity remain unverified. | **待核验**. |

[JAIR 8667](https://doi.org/10.1613/jair.1.20611) · [Shared Spatial Fields 8888](https://doi.org/10.48550/arXiv.2610.18186) · [T-ASE 9663](https://doi.org/10.1109/TASE.2023.3276233) · [OnlineGGO](https://doi.org/10.1609/aaai.v39i14.33614) · [Spare zones](https://doi.org/10.1016/j.simpat.2021.102294) · [Fixed havens](https://doi.org/10.48550/arXiv.2608.26759)

## Manuscript decision

- **Originality.** Learning full permutations, CMA-ES traffic guidance, refuges and cyclic-precedence rejection all have documented overlap. The exact finite-buffer admission calculation and coupled cost/liveness observations can support a narrowly scoped methods contribution, subject to comparison with the closest reservation variants.
- **Theoretical depth.** Escrow supplies a constructive service witness under compatible capacity, offline refuge access and bounded execution. The age-arbitration theorem gives a per-request rank bound and separates permanent resource lock from starvation. The computed live set is exact within this certificate and the specified candidate domain.
- **Empirical effectiveness.** The strongest results are preview headroom, SMDP improvement over guarded myopic pressure and the measured capacity cost of a proven wait bound. The learned priorities did not beat random K=5. Escrow plus aging substantially trails the best practical reservation comparator in throughput.
