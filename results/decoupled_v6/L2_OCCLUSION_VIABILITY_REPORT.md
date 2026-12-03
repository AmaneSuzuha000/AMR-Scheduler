# P05 Package C3 | Safety and liveness under occlusion and execution delays

`OccReach_BackupCBF_Filter`, `OccReach_Viability_MPC`, and the backup-filtered neural policy each had zero contacts and zero unresolved sweeps in all 80 nominal runs per mode. The backup filter completed **144/150** OOD tasks, versus **128/150** for `ORCA_Hetero`. The scenario-balanced paired difference was **+6.46 pp**, 95% CI **[−0.63, +14.17]**, Holm **p=.375**. The viability MPC completed **42/150**. Silent junction sensor dropout caused intruder contact in **9/10** backup-filter runs and **3/10** viability-MPC runs. [Theory](THEORY_OCCLUSION_VIABILITY.md) · [Results and first-contact records](DECOUPLED_V6_SUMMARY_MANIFEST.json)

## Benchmark and reproducibility

The standalone C++17 kernel uses four synthetic scenarios and takes no L3 or L4 inputs. It couples a 0.25 s control hold with 0.25 s observation age and 0.25 s actuation delay. Controlled vehicles use identical time-stamped command replay and state, actuator, and range/line-of-sight models across arms. Heavy, Medium, and Light radii are 0.46, 0.38 and 0.30 m, and maximum forward speeds are 0.91, 1.19 and 1.51 m/s. Their braking limits are 0.62, 0.88 and 1.12 m/s². The analytical ramped-speed unicycle integral and all scenario states are shared. The independent execution auditor sees the realized motion, including the external body and queued and parked robots. It uses exact chord geometry and recursive chord-error bounds, and splits the external trajectory at release and arrival. A witnessed contact or unresolved interval ends that run. [Native kernel](../../experiments/decoupled_v6/l2_occlusion_viability/control_kernel_v6.cpp)

| Scenario | Fleet and task | DEV and OOD parameterization |
|---|---|---|
| Head-on corridor | Two heterogeneous vehicles pass in a nominal 2.45 m corridor | OOD width, centerline bend, and larger initial pose jitter |
| Occluded four-way junction | Four controlled vehicles and one non-reciprocal external disk that waits and then moves at constant velocity on a mapped lane | OOD asymmetric corners, lane position, intruder release time/speed, and larger pose jitter |
| Cross-flow plaza | Six vehicles starting around a plaza with opposing destinations | OOD arena scale, angular layout and pose jitter |
| Single-bay precision docking | Three FIFO vehicles approach, align, dock, and exit, with physical reverse and settle after a failed attempt | OOD bay opening, alignment geometry, pose and noise. Each seed contains a forced first-attempt failure draw for one vehicle if it reaches service |

The panel contains **400 nominal DEV**, **400 nominal OOD**, and **300 OOD junction stress** episodes. The controller suite has nine policies and a tenth evaluation mode for the neural policy with the backup filter. Each row pairs methods on the same seed, geometry and vehicle-attempt random draws. DEV uses 2001–2010 and OOD uses 3001–3010. During implementation, preflight exposed six infeasible perturbed junction starts in an exploratory run. The common junction geometry was corrected to provide disk clearance, and every final configuration passed the same preflight. Treat the final OOD panel as a held-out perturbation set for the fitted neural model and as an exploratory engineering comparison for the complete benchmark. The standalone generator uses only the four parametric P05 scenarios and the specified DEV and OOD seed ranges. [Runner and scenario generator](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py) · [All packed scenario inputs](DECOUPLED_V6_SUMMARY_MANIFEST.json)

```cmd
python -B experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py
```

Two final synchronous runs exited 0 in **17.69 s** and **17.62 s**. Both produced the same deterministic SHA-256 `9687daf7b5a47971c86b3e1753c01ff85519779099e21cb7567b7893273bff72` over the 1,100 untimed episodes, statistics, configurations and learned weights. The runner requires Windows `g++`, NumPy, SciPy and PyTorch, compiles with `-O3` in a package-local temporary directory, then unloads and removes the DLL. The native checks include mid-interval collision witnesses, the integration formula, the speed envelope, and a case where both candidate first steps clear a wall but only one supports a safe stopping tail. The checker verifies that the accepted tail remains feasible after shifting. [Runner](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py) · [Native checks](../../experiments/decoupled_v6/l2_occlusion_viability/control_kernel_v6.cpp)

## Decision laws and comparator fidelity

| Controller | Implemented decision law |
|---|---|
| `AdaptiveTrafficShield` | W5 descending speed scaling with predicted clearance and stop envelope. Corresponds to W5’s `_Ref` arm. |
| `ORCA_Hetero` | W5 2.25 s velocity obstacle, brake-weighted reciprocal share, full responsibility for the non-reciprocal object, polygon projection and unicycle conversion. |
| `BVC_Hetero` | W5 stopping-distance and delay-inflated displacement half-planes. |
| `CBF_QP_Formal` | W5 one-step barrier decay with affine displacement support, yaw trust box and infeasible-input braking. Its endpoint condition depends on local reciprocal assumptions. |
| `ShortHorizon_MPC` | W5 five-step template search with 20 profiles, neighbor drift and a terminal stop envelope. |
| `OccReach_BackupCBF_Filter` | ORCA proposal with a deterministic passing-side preference, explicit joint stop rollout, scaled and single-mover candidates, and a stored safe suffix. Uses whole-interval checks and a stationary terminal test against the future lane closure. |
| `OccReach_Viability_MPC` | Joint finite search over five-step feedback profiles plus a brake-to-zero tail. Checks live-robot, wall and reachable-lane clearance over each entire hold. Ranks feasible plans using goal distance, control effort and right-hand preference, including the shifted prior plan in the search. |
| `Hybrid_BVC_ORCA_OccGuard` | ORCA proposal projected through BVC half-planes with a visibility-braking speed bound. The cap is \(\sqrt{2a_{\rm brake}\max(0,d_{\rm vis}-d_{\rm lat})}\), taking lane reach during braking into account and using \(d_{\rm lat}=0.5|v|\). This directional cap and local projection are evaluated empirically. |
| `GCBF_Plus_Proxy` | Learned local graph policy and neural barrier. The standalone action is the bounded learned policy. The backup mode feeds the same frozen proposal to the joint verifier. |

The W5 decision-law ports share P05 geometry, docking service logic, and audit. In W5, local CBF feasibility broke at the junction, and conservative BVC/MPC stopped in the corridor. P05 directly measures those failure modes. The backup filter also changes the reference and gives the verifier joint fleet command information, so its gain is an end-to-end comparison. A same-proposal ablation would be needed to estimate the contribution of the backup certificate alone. [W5 source report](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py) · [W5 decision kernel](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py) · [W5 rollout](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py)

## Nominal OOD outcomes

Completion cells show corridor, junction, plaza and dock counts out of 20, 40, 60 and 30 tasks, respectively. The minimum is the independent swept-clearance lower bound over pairs, walls and intruder. The contact column counts episodes with contact or an unresolved interval. The OOD nominal panel had zero unresolved intervals. Stall counts active navigation below 0.075 m/s after two seconds, mutual stop counts two such vehicles within 2.55 m after four seconds, and livelock counts moving vehicle time without 0.11 m goal-distance improvement over seven seconds. Service and scheduled waits are excluded. These durations are truncated by first contact. Unfinished vehicle-time integrates task backlog and charges uncompleted tasks to the episode horizon. Single-process latency is per fleet decision tick over all OOD runs, with the docking state-machine update, true-motion integration and independent audit outside the timer. [Per-episode data and per-scene P95](DECOUPLED_V6_SUMMARY_MANIFEST.json)

| Controller | Contact runs / 40 | Min mm | Completed / 150 | By scenario | Stall veh·s | Mutual stop s | Livelock veh·s | Unfinished veh·s | P95 ms |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| `AdaptiveTrafficShield` | 1 | −0.8 | 20 (13.3%) | 0 / 10 / 0 / 10 | 95.51 | 19.91 | 0.00 | 177.25 | 0.0192 |
| `ORCA_Hetero` | 0 | 24.1 | 128 (85.3%) | 20 / 39 / 43 / 26 | 14.64 | 2.11 | 1.39 | 108.62 | 0.0124 |
| `BVC_Hetero` | 0 | 28.0 | 30 (20.0%) | 0 / 20 / 0 / 10 | 50.09 | 7.41 | 9.07 | 183.12 | 0.0053 |
| `CBF_QP_Formal` | 15 | −39.7 | 21 (14.0%) | 0 / 11 / 0 / 10 | 50.39 | 10.28 | 0.39 | 178.84 | 0.0057 |
| `ShortHorizon_MPC` | 1 | −0.3 | 64 (42.7%) | 0 / 36 / 0 / 28 | 62.69 | 14.05 | 0.00 | 142.17 | 0.3157 |
| `OccReach_BackupCBF_Filter` | 0 | 4.9 | 144 (96.0%) | 20 / 38 / 60 / 26 | 4.36 | 0.66 | 0.59 | 98.32 | 0.1297 |
| `OccReach_Viability_MPC` | 0 | 4.0 | 42 (28.0%) | 12 / 19 / 1 / 10 | 84.49 | 16.75 | 0.06 | 162.76 | 0.3635 |
| `Hybrid_BVC_ORCA_OccGuard` | 0 | 63.8 | 74 (49.3%) | 20 / 29 / 15 / 10 | 36.97 | 4.53 | 3.35 | 166.59 | 0.0171 |
| `GCBF_Plus_Proxy` | 30 | −121.7 | 29 (19.3%) | 0 / 0 / 0 / 29 | 0.00 | 0.00 | 0.00 | 168.91 | 0.0148 |
| `GCBF_Plus_Proxy_Backup` | 0 | 3.8 | 29 (19.3%) | 0 / 0 / 0 / 29 | 103.04 | 23.32 | 0.00 | 168.91 | 0.0962 |

The three certificate-backed modes verified **44,644** decision ticks across nominal DEV and OOD. There were zero initial failures, belief containment misses, lost retained-plan feasibility checks, or unverified committed plans in this panel. MPC selected the shifted prior plan on **10,349/15,668** ticks. The neural backup used it on **8,460/16,902**. The standalone backup controller always found a safe fresh proposal in the nominal panel. Its shifted-tail self-check provides an independent fallback exercise. The native certificate lower bound is above 4 mm throughout its accepted plans. The independent auditor can report a slightly smaller lower bound because it uses a different subdivision and stopping criterion. [Theory and claim scope](THEORY_OCCLUSION_VIABILITY.md) · [Tick-level counters aggregated per episode](DECOUPLED_V6_SUMMARY_MANIFEST.json)

The hybrid’s P95 stayed under 0.05 ms in every OOD scenario. The highest per-scenario P95 was 0.0178 ms in the plaza. Its larger minimum clearance went with lower completion than ORCA and higher completion than BVC. The backup filter’s strongest observed task benefit came from the plaza, with 60/60 completions versus 43/60 for ORCA. At the dock, the backup filter and ORCA both completed 26/30, with 44 attempts, 15 failed attempts, 11 recoveries, one abort and 98.75 queued vehicle-seconds per episode. Viability MPC completed 10/30 dock tasks, with 30 attempts, 10 failed attempts, seven recoveries, one abort and 133.18 queued vehicle-seconds. [Results](DECOUPLED_V6_SUMMARY_MANIFEST.json)

### Paired OOD inference

Each nominal contrast averages scenario-specific differences within a seed before averaging the ten independent seed clusters. The 95% intervals use 20,000 paired seed-cluster percentile resamples. The two-sided exact Wilcoxon signed-rank test uses midranks for ties, removes zero differences, and enumerates all sign assignments to nonzero differences. Holm–Bonferroni adjusts the ten nominal contrasts per endpoint. Stress uses a separate nine-contrast family per endpoint for the three certificate-backed modes across three faults. The pooled completion percentages above count vehicles, while the contrasts below weight all scenarios equally. Percentile intervals and discrete, multiplicity-adjusted rank tests can give different decisions. [All 133 contrasts, seed differences, exact and adjusted p-values](DECOUPLED_V6_SUMMARY_MANIFEST.json)

| Contrast | Outcome | Mean paired difference [95% CI] | Exact p | Holm p |
|---|---|---:|---:|---:|
| Backup filter − W5 CBF | Contact or unresolved risk | −37.50 pp [−47.50, −27.50] | .00195 | .01953 |
| Backup filter − W5 CBF | Completion | +80.21 pp [+68.96, +90.00] | .00195 | .01953 |
| Backup filter − BVC | Completion | +74.58 pp [+69.17, +79.17] | .00195 | .01953 |
| Backup filter − ORCA | Completion | +6.46 pp [−0.63, +14.17] | .18750 | .37500 |
| Backup filter − ORCA | Minimum swept clearance | −1.40 mm [−6.82, +4.93] | .43164 | 1.00000 |
| Viability MPC − W5 MPC | Contact or unresolved risk | −2.50 pp [−7.50, 0.00] | 1.00000 | 1.00000 |
| Viability MPC − W5 MPC | Completion | −10.21 pp [−22.92, +3.13] | .07031 | .21094 |
| Viability MPC − Backup filter | Completion | −59.79 pp [−70.21, −50.63] | .00195 | .01953 |
| Hybrid − ORCA | Completion | −31.25 pp [−39.79, −22.08] | .00195 | .01953 |
| Hybrid − BVC | Completion | +36.88 pp [+32.92, +41.67] | .00195 | .01953 |
| Backup neural − standalone neural | Contact or unresolved risk | −75.00 pp [−75.00, −75.00] | .00195 | .01953 |
| Backup neural − standalone neural | Completion | 0.00 pp [0.00, 0.00] | 1.00000 | 1.00000 |
| Backup neural − standalone neural | Stall | +103.04 veh·s [+102.78, +103.30] | .00195 | .01953 |

The matched contact rate for backup filter and ORCA was 0/40 each. These ten seed clusters leave the rare-event difference unresolved. Viability MPC’s averaged per-episode lower clearance was 211.88 mm below W5 MPC, since the W5 controller often stopped much farther from conflict, even though its single worst run involved contact. This is distinct from the pooled minima and the recursive-feasibility result. [Results](DECOUPLED_V6_SUMMARY_MANIFEST.json)

## Adversarial junction conditions

The speed fault sets the actual crossing speed to **1.495 m/s**, 30% above the **1.15 m/s** envelope. The silent dropout masks all valid external detections stamped within **[1.25, 9.25) s**. Controlled fleet telemetry continues. The estimator treats the missing detection as evidence the lane cell is hidden. The combined case applies both faults. A missing prior/posterior containment check diagnoses a broken assumption even in a contact-free run. Counted misses include both prior and updated posterior checks. [Stress implementation](../../experiments/decoupled_v6/l2_occlusion_viability/control_kernel_v6.cpp) · [First-contact identities and times](DECOUPLED_V6_SUMMARY_MANIFEST.json)

| Mode | Fault | Contact runs / 10 | Completed / 40 | Min mm | Containment misses |
|---|---|---:|---:|---:|---:|
| Backup filter | Speed +30% | 0 | 37 | +35.0 | 432 |
| Backup filter | Dropout | 9 | 4 | −62.2 | 447 |
| Backup filter | Combined | 5 | 20 | −21.3 | 578 |
| Viability MPC | Speed +30% | 0 | 19 | +6.5 | 759 |
| Viability MPC | Dropout | 3 | 7 | −34.3 | 587 |
| Viability MPC | Combined | 0 | 13 | +8.2 | 1,266 |
| Backup neural | Speed +30% | 0 | 0 | +5.5 | 1,195 |
| Backup neural | Dropout | 0 | 0 | +4.6 | 640 |
| Backup neural | Combined | 0 | 0 | +4.6 | 1,251 |
| Hybrid guard | Speed +30% | 0 | 30 | +74.5 | 390 |
| Hybrid guard | Dropout | 9 | 3 | −59.9 | 495 |
| Hybrid guard | Combined | 0 | 29 | +69.8 | 846 |

All listed stress contacts involve the intruder. Compared with the same nominal seeds, dropout raised the backup filter’s contact risk by **+90 pp** [**+70, +100**], exact p=.00391, Holm p=.03516, and reduced completion by **−85 pp** [**−100, −60**], exact p=.00391, Holm p=.03516. Viability MPC’s dropout contact difference was **+30 pp** [**+10, +60**], exact p=.25, Holm p=1.00. Changing crossing speed also changes when the intruder reaches the conflict area relative to fleet arrival, so the stress conditions need not form a monotone ranking. Zero speed-only contacts coexist with explicit reachable-belief misses. [Paired stress contrasts](DECOUPLED_V6_SUMMARY_MANIFEST.json)

## Neural mechanism and full-text originality

The GCBF+ source is the MIT T-RO 2025 full text, local id 14196, arXiv:2401.14554v4. Section III and Theorem 1 require a valid graph CBF and safe superlevel-set inclusion. Section IV-A learns a graph barrier and distributed policy with attention. Section IV-B Eq. 21 uses safe/unsafe margin and barrier-derivative hinges, and Eq. 22 fits the policy to the previous barrier’s CBF-QP actions. Section IV-C labels a window safe when it remains safe under prior-policy rollout, gives unsafe labels to contact samples, and leaves some pre-contact samples unlabeled. Section VI evaluates scale, density, obstacle count and horizon sensitivity and discusses goal-reaching losses from dense deadlocks. The source locations are 417–548, 627–750, 809–892, 920–1006, 1355–1686 and 1849–1889. [Zhang et al., GCBF+](https://doi.org/10.1109/TRO.2025.3530348)

P05 uses two trained gated message encoders with permutation-invariant pooling, a range taper, and local robot, wall, and external or phantom-lane edge features. The policy head uses a goal-reference residual. The compact Eq. 21 analogue uses a finite-step barrier derivative, margin classification, and a derivative hinge under the clipped policy. The Eq. 22 analogue regresses to a previous-barrier QP that locally linearizes the learned barrier, uses actuator bounds and quadratic slack, and models observed edge drift. The source trains against a centralized coupled QP and differentiates through cooperating policy actions. P05 uses a per-agent QP and a frozen-edge derivative stencil. The benchmark has its own unicycle dynamics, walls, delays, topology changes, and occlusion features, and the learned superlevel set has no verified safety inclusion or invariance. [GCBF+ full text](https://doi.org/10.1109/TRO.2025.3530348) · [P05 learning code](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py)

The six training phases mixed DEV previous-policy trajectories with **7,680** DEV state templates labeled by two fixed-command holds, six braking holds and a stationary lane test. This produced **3,108** positive and **4,572** negative templates. There were **3,567** initially clear negative templates, including **3,421** with a witnessed physical wall or fleet-pair contact under the prescribed rollout. Those labels do not establish that every possible steering or joint policy must fail. On-policy traces contribute positive windows with eight further safe ticks and negatives for witnessed affected vehicles. After training, attention permutation invariance and native inference parity passed the numeric checks. The weights were frozen before the final OOD configurations were instantiated. Template sign accuracy was **85.3%** on positives and **69.2%** on negatives in-sample. The OOD navigation failures and filtered stalls show the limits of these labels and this compact training protocol. [Training losses, weights and trace-label counts](DECOUPLED_V6_SUMMARY_MANIFEST.json)

| Evidence state | Claim supported by the full-text check |
|---|---|
| 已确认存在重合 | `05-OCCMPC` covers the chain from visibility boundaries and bounded external velocities to risk regions and MPC. Its Section IV uses tangent-derived risk circles, common-prefix branching and ADMM. GCBF+ already provides learned graph barriers, rollout-based invariant labels and QP-guided distributed policy fitting. |
| 已确认存在差异 | P05’s implemented proof uses a timestamped heterogeneous fleet state, two delay queues, nested mapped-lane occupancies, continuous swept checks and a retained joint stopping suffix. The cited CMPC implementation uses single-vehicle Euler dynamics and a consensus prefix. P05 also explicitly labels failures of a prescribed pre-contact brake rollout, beyond the published GCBF+ contact negatives. |
| 待核验 | Broader priority claims about delayed backup-CBF and occlusion invariance outside the sources checked here remain pending full-text verification. |
| 有差异但贡献价值待证 | The dual-delay theorem has explicit sufficient conditions. Its comparative value against the published CMPC under the same delays and perception model remains open. The proxy’s negative result applies to this implementation and training protocol. |

The local `05-OCCMPC` card and its supporting arXiv:2503.04563v5 text were examined, including assumptions at 160–204, Eqs. 4–8 at 208–343, the branching method and Algorithm 1 at 359–434 and 499–535, and simulation and hardware at 739–798 and 858–884. The present results contain neither a side-by-side CMPC run nor a factorial ablation of phantom occupancy, stopping terminal and right-hand cost. [05-OCCMPC card](../../experiments/decoupled_v6/l2_occlusion_viability/run_p05_l2_study.py) · [Occlusion-Aware Consistent MPC](https://doi.org/10.1109/ICRA57385.2026.11695747)

**RA-L / T-ASE assessment.** The theorem gives conditional zero contact and recursive feasibility for the mapped-lane, coordinated fleet model. Liveness remains empirical. A performance-led submission is on hold because the gain over ORCA remains unresolved, the direct occlusion-MPC comparison is missing, and the guarantee fails under silent dropout. The panel is F2 parametric simulation. Real-factory F3 evidence would require facility-specific geometry and sensing, calibrated timing and dynamics, and validation of the command handoff. [Theory](THEORY_OCCLUSION_VIABILITY.md) · [Results](DECOUPLED_V6_SUMMARY_MANIFEST.json)
