# Paper Outline C (Reserve) · Staleness-Aware Safety Filtering under Bounded Headway Separation

- **Target Venues**: *IEEE Transactions on Automation Science and Engineering* (IEEE T-ASE), *IEEE Robotics and Automation Letters* (RA-L), or *IEEE Transactions on Control Systems Technology* (TCST)
- **Backing Evidence Packs**: [L2_HEADWAY_SEPARATION_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/system_evolution_v9/L2_HEADWAY_SEPARATION_REPORT.md) · [THEORY_HEADWAY_SEPARATION.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/system_evolution_v9/THEORY_HEADWAY_SEPARATION.md) · [L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/system_evolution_v9/L2_AUTONOMOUS_DOCKING_LOOP_REPORT.md) · [DIRECTION_C_ORIGINALITY_AUDIT.md](https://github.com/AmaneSuzuha000/AMR-Scheduler/blob/abb8b2d3f6b3fdf5e47a2c511d132097c37352aa/results/track_r_paper_audit_v11/DIRECTION_C_ORIGINALITY_AUDIT.md)
- **Fidelity Boundary**: Continuous-time kinematic C++/Rust swept-chord simulation (`F2`) with bounded observation/actuation staleness (`static_lag = D_max + tau_nom`) and 7-stage wheelset docking receipts (`F2`); explicitly uncalibrated against on-site F3 hardware sensors or Gazebo ODE physics.

---

## 1. Abstract & Research Gap

Learning-based and predictive multi-robot safety filters—including occlusion-aware MPC (`zheng_2026_occmpc`), GCBF+ (`zhang_2025_tro_gcbf_plus`), backup CBFs (`chen_2021_backup_cbf`), and predictive safety filters (`wabersich_2021_psf`)—either assume fresh observations or inflate uncertainty uniformly by the worst-case communication outage $D_{\max}$. Under shared exclusive crossings with recurring packet loss/frame dropouts, static worst-case inflation collapses throughput (`0%` admission across intermediate headways), whereas timestamp-agnostic filters lose invariance during silent frame stalls. We derive an exact **bounded-headway separation theorem** proving the feasible headway interval $h \in (5.51565\text{ s},\; 13.51565\text{ s}]$, pair timestamp-conditioned reach-set propagation with immutable actuation-prefix replay (`Headway-CBF`), and close the continuous-kinematics docking/handoff contract loop (`AdaptiveServo_Dock`).

---

## 2. Theorem 2 & Safety Architecture

1. **Theorem 2 · Exact Headway Separation Band (`THEORY_HEADWAY_SEPARATION.md`)**:
   Under bounded follower/intruder kinematics, swept chord clearance, and static worst-case observation lag $\Delta_{\text{stat}} = D_{\max} + \tau_{\text{nom}}$, adaptive timestamp-conditioned safety filtering guarantees zero-contact recursive backup feasibility while strictly avoiding starvation across recurring crossing headways satisfying:
   $$5.51565\text{ s} < h \le 13.51565\text{ s}.$$
2. **Staleness-Aware Backup CBF (`Headway-CBF`)**:
   Propagates explicit observation age $\tau_k = t_k - t^{\text{obs}}_k$ across the immutable actuator prefix buffer before synthesizing backup deceleration certificates, checking continuous chord-swept disks rather than discrete step endpoints.
3. **Closed-Loop Receiving Servo (`AdaptiveServo_Dock`)**:
   Integrates 7-stage continuous docking kinematics with wheelset bin-observer and inspection-cycle contracts (`localized_dock_valid`, `DockedBinObserver`, `InspectionCycle`).

---

## 3. Verified Quantitative Findings (`v2.1` + `P6`)

1. **Recurring-Traffic Headway Grid (`seeds 6001..6030`, `10,650` episodes/pass, `0` start adjustments)**:
   - Across `h = {7, 9, 11} s × {0, 10, 20}%` frame-dropout duty: **`Headway-CBF`** completed **`1,620 / 1,620` requests (`100%`) with `0` contacts and `0` theorem violations** vs **`0 / 1,620` (`0%`)** for fixed worst-case `Naive_Inflated_PSF` (**H3 `+100.00 pp`**, **H4 `−66.60 s`** restricted mean transit time, both Holm $p=7.45\times 10^{-9}$).
   - **Anchor Audit & Branch Comparison**: Eliminated stale-anchor audit failures (**H1 `−86.67 pp`**) and beat branching MPC **H2 (`+15.28 pp` vs `BranchOpt`)**, while tying sparse single-intruder panels (`1,770 / 1,770`, `0` contacts).
2. **7-Stage Continuous Docking Contract Loop (`seeds 7101..7130`, `38,880` transfers/pass, `26,031,947` swept intervals)**:
   - **`0` wall/bay contacts** across all `26,031,947` audited swept intervals.
   - **`AdaptiveServo_Dock`** cleared **4/4** Holm tests: **`99.58%`** verified completion (`12,905 / 12,960`) vs `59.16%` (`FixedRetry_Dock`) and `39.29%` (`OpenLoop_NoRetry`), lowering failure-charged seed P95 by **`−37.20 s`** (`60.00 -> 22.80 s`, Holm $p=7.45\times 10^{-9}$; verified-only P95 `8.70 / 21.50 / 31.50 s`). All `25,664` accepted receipts passed wheelset contracts and `12/12` injected faults were rejected.
   - Exported `3,240` raw continuous docking delay samples (`handoff_retry_cdf.json`) for L5/L3 downstream system replay.

---

## 4. Literature Positioning & Explicitly Verified Falsifiers

- **Full-Text Separation**: Distinct from `zheng_2026_occmpc` (`#14836`, occlusion shadows without stale packet age), `zhang_2025_tro_gcbf_plus` (`#14196`, continuous boundary GCBF+ without dropout backup), `li_2026_big_cbf` (`#13886`), `wabersich_2021_psf`, and `singletary_2020_delay_cbf` (actuation-only delay without exteroceptive staleness + exact Theorem 2 headway band).
- **Documented Falsifiers (`30/30` seeds)**: Unmodeled `+30%` intruder overspeed and Byzantine forged `(seq, timestamp)` replay deterministically break reach-set belief containment (detected in falsifier audits despite backup braking preventing physical contacts). Must not be claimed safe against adversarial spoofing.
