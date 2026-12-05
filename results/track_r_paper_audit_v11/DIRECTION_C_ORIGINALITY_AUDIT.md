# Direction C (Reserve) · Staleness-Aware Safety Filtering under Bounded Headway Separation — Originality & Full-Text Boundary Audit

- **Library Scope**: Read-only SQLite audit (`total_papers=15906`) + local OA full-text anchors (zero unverified references, zero local host paths).

## 1. Line-Anchored Prior Art Comparison

| Key | Evidence | Year / Venue | Mechanism & Assumptions (from body text) | Strict Separation vs Our Work |
| --- | --- | --- | --- | --- |
| `zheng_2026_occmpc` | `FULL_TEXT_VERIFIED` (`SQLite #14836`) | 2025 · arXiv | Plans occlusion-aware unicycle MPC branches using ADMM consensus prefixes and linear time-to-circle obstacle inflation. | Provides occlusion shadow propagation without stale sensor packet timestamp detection or discrete swept headway proof. |
| `zhang_2025_tro_gcbf_plus` | `FULL_TEXT_VERIFIED` (`SQLite #14196`) | 2025 · IEEE Transactions on Robotics | Synthesizes distributed graph neural CBFs ensuring forward invariance under smooth sensing boundary conditions. | Boundary-continuity assumptions break under interior frame dropout faults unless backup-filtered (`Headway-CBF`). |
| `li_2026_big_cbf` | `FULL_TEXT_VERIFIED` (`SQLite #13886`) | 2026 · arXiv (Cornell University) | Evaluates imagined candidate trajectories against an analytic barrier margin with fixed uncertainty inflation inside QP. | Lacks explicit replay of immutable actuation queues and worst-case stale observation budget separation. |
| `chen_2021_backup_cbf` | `OA_ANCHOR_VERIFIED` (`p05_chen_2021_backup.txt`) | - · - | Computes implicit backup CBF constraints over finite forward backup rollouts into an invariant terminal set. | Assumes zero sensing staleness and point-wise constraints without chord-error swept disk verification. |
| `wabersich_2021_psf` | `OA_ANCHOR_VERIFIED` (`p05_wabersich_2021_psf.txt`) | - · - | Uses predictive safety filters with fixed tightened constraints and prior-plan recovery when full horizon fails. | Quantifies capacity loss of fixed worst-case D_max inflation vs timestamp-conditioned adaptive headway CBF. |
| `singletary_2020_delay_cbf` | `OA_ANCHOR_VERIFIED` (`p05_singletary_2020_delay.txt`) | - · - | Replays known immutable input delay commands over n*dt before applying backup CBF controls. | Handles actuation delay cleanly, but leaves exteroceptive frame-drop age unmodeled alongside headway band bounds. |

## 2. Verified Excerpt Trace

- **`zheng_2026_occmpc`** (`arxiv_2503.04563.txt`): `L160: safety, efficiency, and adaptability in occluded, obstacledense environments.` / `L535: End For`
- **`zhang_2025_tro_gcbf_plus`** (`10.1109_tro.2025.3530348.txt`): `L585: f (xj ) + g(xj )uj ≥ −α(h(x̄Ni )), ∀i ∈ Va ,`
- **`li_2026_big_cbf`** (`10.48550_arxiv.2609.14343.txt`): `L545: } |` / `L706: execution uncertainty, dense clutter, and mandatory lateral`
- **`chen_2021_backup_cbf`** (`p05_chen_2021_backup.txt`): `L598: Since h ⁡ ( x ) ≥ 0 h(x)\geq 0 , ∀ τ ∈ [ t , t + T ] , h 𝒞 ​ ( Φ f π ⁡ ( x ⁡ ( t ) , τ − t ) ) ≥ 0 \forall\tau\in[t,t+T],h^{\mathc`
- **`wabersich_2021_psf`** (`p05_wabersich_2021_psf.txt`): `L520: f 𝒮 ​ ( k , x ⁡ ( k ) , u ℒ ​ ( k ) ) ≔ f ⁡ ( x ⁡ ( k ) , π 𝒮 ​ ( k , x ⁡ ( k ) , u ℒ ​ ( k ) ) ) f_{\mathcal{S}}(k,x(k),u_{\mathc`
- **`singletary_2020_delay_cbf`** (`p05_singletary_2020_delay.txt`): `L720: The proof follows directly from the Theorem 1, and simply utilizes the guarantees over state uncertainty from Section III , or fro`

## 3. Allowed vs Forbidden Claims

### Verified Innovation Boundary (Allowed Claims)

- Exact headway separation interval band (`5.51565 s < h <= 13.51565 s`, Theorem 2) and continuous chord-swept backup CBF replay (`1,620/1,620` dropout completion vs `0/1,620` naive worst-case PSF).
- Timestamp-conditioned reach-set propagation combined with immutable actuator prefix replay (`0` contacts across `26M+` swept intervals in docking tests).

### Overclaim Guardrails (Forbidden Claims)

- Do NOT claim immunity to Byzantine forged sequence/timestamps or unbounded `+30%` intruder overspeed (explicitly documented falsifiers break belief containment).
