# RF-MARS S4 — When local gains reach wagon capacity

**Decision:** the temporal L3 workshop adapter clears a transport bottleneck in the selected high-load regime. A shorter L2 junction delay and a locally better L4 kitting metric do not imply more wagons/day. With slow, near-saturated bays the gain shrinks; with slow bays and quiet transport it nearly disappears. Funding implication: measure and classify the binding resource before buying robots or changing a controller.

[Protocol](../../experiments/dual_track_v8/system_3layer_integration/protocol.md) · [Frozen interfaces](RF_MARS_3LAYER_CONTRACTS_SPEC.md) · [Result (raw runs, tapes hashes, estimates)](DUAL_TRACK_V8_SUMMARY_MANIFEST.json) · [Vector summary](rf_mars_transmission_chain.svg)

## 1. Frontier and fleet decision

At the DEV-selected point **96 arrivals/day, 120 AGVs (15 H/60 M/45 L), 1.5x bay service rate, 360 background offers/day**, OOD 000→111 increases daily completions **68.50→96.00**, 27.5 [26.45, 28.6]/day, and compliance **12.32%→100%**, 87.68 [86.37, 88.99] pp. This is a replication on held-out streams at a deliberately selected stressed point, not a typical-point average. The upper cell is demand-limited (96/96), but the frontier and the baseline are not. 000 delivered fewer than reference with bogie utilization 55.1%; 111 reached the process-only reference count and raised that utilization to 62.7%. Fleet deployment utilization was only 5.3%→5.1% (including assigned dwell and off-road reservation), so this is **traffic-resource/guard limited**, not evidence that robot count binds. More baseline robots do not monotonically increase throughput.

At the same active condition and all 20 days, **111 at N=40 passes for H/M/L=(10,20,10), (5,20,15), and (15,20,5)**; 000 passes no combination anywhere on N=40..120. Thus no finite baseline fleet-size savings estimate is identified. This is policy enablement, not an 80-robot saving. The research brief's ≥100-scale requirement is exercised in the factorial; separately imposing N≥100 makes the grid minimum 100 for 111, no qualifying 000 tested. At 60 arrivals and 0.75x, both pass at **N=40 with (5,20,15)**, so the grid fleet reduction there is zero. For 111 all three tested mixes also pass there. N=40 is the bottom tested size; global integer optimum and failure probabilities are unknown. Forty-eight offered wagons cannot meet the 50/day target under the empty-start definition.

For each arrival intensity × bay rate, the table projects the full DEV grid over the three candidate mixes and five sizes (state is minimum size passing on all three DEV days, not necessarily on OOD; `—` means no passing cell). Both policies' range of mean completions across the underlying 15 cells is included. All 225 × 2 configurations × three seeds are in JSON.
| Arrivals/day | Bay rate | 000 completions | 000 grid min N | 111 completions | 111 grid min N |
| --- | --- | --- | --- | --- | --- |
| 48 | 0.75 | 47.7–47.7 | — | 47.7–47.7 | — |
| 48 | 1.0 | 48.0–48.0 | — | 48.0–48.0 | — |
| 48 | 1.5 | 48.0–48.0 | — | 48.0–48.0 | — |
| 60 | 0.75 | 54.3–55.0 | 40 | 55.0–55.0 | 40 |
| 60 | 1.0 | 55.3–56.0 | 40 | 56.0–56.0 | 40 |
| 60 | 1.5 | 56.0–56.0 | 40 | 56.0–56.0 | 40 |
| 72 | 0.75 | 64.7–67.7 | — | 68.7–69.0 | — |
| 72 | 1.0 | 64.7–68.3 | 40 | 71.0–71.0 | 40 |
| 72 | 1.5 | 65.0–70.0 | 40 | 72.0–72.0 | 40 |
| 84 | 0.75 | 65.3–69.3 | — | 73.0–73.0 | — |
| 84 | 1.0 | 66.7–71.7 | — | 78.7–78.7 | 40 |
| 84 | 1.5 | 65.7–71.0 | — | 80.0–80.0 | 40 |
| 96 | 0.75 | 64.7–68.3 | — | 73.3–73.7 | — |
| 96 | 1.0 | 69.7–79.3 | — | 92.3–92.7 | — |
| 96 | 1.5 | 68.0–78.0 | — | 96.0–96.0 | 40 |

## 2. Semantic failure at zero margin: missed windows, not observed locks

P05 provided stall vehicle-seconds, aged ticks and aged fallbacks, **not transfer-timestamp CDFs** and not a halt/retry arm. Use within-seed incremental P05 episode stall/fallback to derive the aware proxy; the common halt/retry comparator is assumed to wait across the measured aged period plus one decision tick. This is a traceable empirical-input model, not a measured interlock or braking-time distribution. DETA and GlobalDrain in the full workshop are adapters, not a proof that their original comparison extends unchanged. The actual S1 kernel's temporal escrow and atomic stock transition are replayed separately with a fail-closed admission/drain handler. The cardinality denominator is 7,200 per replay cell; one blocked intended batch at aware margin zero was safely deferred. No permanent structural lock, no direct-conflict bound violation, and no unfinished or unresolved trip/bound at the drain horizon were observed in any replay cell. Therefore the zero-margin timing premise is falsified, but the stronger lock/wait-failure claim is **not supported**. The smallest allowance to remove overrun as well as meet all gates is **3 slots (9 s)**. It is not the smallest allowance for zero locks alone. With a shared safety floor, smaller realized L2 stalls do not automatically free padded reservations earlier, so weak throughput transmission in this design is interpretable but not universal.

| Delay proxy | Slots | Overruns / windows | Overrun % | Bad wait / audited | Failed due batches | Locks | Trips / 360 slots |
| --- | --- | --- | --- | --- | --- | --- | --- |
| nominal | 0 | 0/7200 | 0.00 | 0/7200 | 0 | 0 | 420.33 |
| halt_retry | 0 | 7200/7200 | 100.00 | 0/7200 | 0 | 0 | 231.33 |
| halt_retry | 1 | 3578/7200 | 49.69 | 0/7200 | 0 | 0 | 231.92 |
| halt_retry | 2 | 1772/7200 | 24.61 | 0/7200 | 0 | 0 | 240.75 |
| halt_retry | 3 | 0/7200 | 0.00 | 0/7200 | 0 | 0 | 327.33 |
| halt_retry | 4 | 0/7200 | 0.00 | 0/7200 | 0 | 0 | 324.58 |
| staleness_aware | 0 | 1858/7200 | 25.81 | 0/7200 | 1 | 0 | 272.83 |
| staleness_aware | 1 | 536/7200 | 7.44 | 0/7200 | 0 | 0 | 317.58 |
| staleness_aware | 2 | 316/7200 | 4.39 | 0/7200 | 0 | 0 | 332.08 |
| staleness_aware | 3 | 0/7200 | 0.00 | 0/7200 | 0 | 0 | 382.42 |
| staleness_aware | 4 | 0/7200 | 0.00 | 0/7200 | 0 | 0 | 383.17 |

## 3. Complete factorial and cross-layer interpretation

In the active panel **all L3=1 cells** complete 96 wagons/day and meet the time target on every eligible wagon on all days. This limits estimation of benefits within that stratum. L3 increases loaded crossings, shortens reverse-stream queue exposure, and reduces both turnaround and Heavy substitution; without a stronger L3 traffic adapter, the L4 likelihood of assigning a Heavy to an easier job is mostly governed by constrained dispatch opportunities, not just the scarcity price. The frozen L4 correction **does not decrease Heavy misallocation here**; it improves measured kitting wait while daily completions and mean turnaround worsen slightly, and background completions also decline. The completion denominator changes under L4; this is not uniform shortening of each kit. L2 reduces realized stall by 1.42 s/crossing; its daily completion contrast is small and inconclusive. In particular, the positive L4×L3 throughput contrast (+0.6375 in product-code units) offsets the negative L4 main effect in the already saturated L3=1 cells; it is not evidence of positive synergistic wagon output above the L3-only cell. None of these paired contrasts is a mediation analysis.

The common Analytical_OR adapter uses capacity-compatible assignment, a scarcity penalty and an estimated marginal join benefit; both arms use the same candidate cap, urgency terms, home routing and aged-head rule. The 19-feature checkpoint comes from fixed DEV fit 0, no S4 refit: durations/age/slack become minutes, node code becomes canonical stage/home ID, ready capacity uses non-clairvoyant reserved ETA and offers, and join moments use RF-MARS dwell/ETA proxies rather than the original P03 model. The bias cancels in the idle difference. The GlobalDrain adapter atomically reserves the loaded aisle block's resource set through block clearance and gives aged heads first opportunity; it need not stop disjoint traffic. The DETA adapter replaces this with individual temporal resource claims and up to 900 s of protected booking lookahead for aged heads. The comparison is of those joint design choices, not isolation of lockset vs lookahead. The two L2 arms have the same conservative padded resources and closure floor, so the comparison isolates the **in-model stall/recovery proxy** within that construction.

### Cell means (20 days per cell)

| Metric | 000 | 001 | 010 | 011 | 100 | 101 | 110 | 111 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Junction stall (s/crossing) | 1.646 | 0.2278 | 1.663 | 0.2344 | 1.645 | 0.2269 | 1.663 | 0.2344 |
| Loaded crossings/h | 38.37 | 38.5 | 46.98 | 46.98 | 38.04 | 38.12 | 46.97 | 46.97 |
| Reverse queue exposure (s) | 7880 | 7800 | 131.1 | 131.6 | 8106 | 8082 | 129.7 | 129.7 |
| Heavy misallocation (pp) | 61.52 | 61.46 | 0 | 0 | 61.69 | 61.59 | 0.04425 | 0 |
| Kitting wait (min) | 45.08 | 44.69 | 39.34 | 39.33 | 41.52 | 41.24 | 39.33 | 39.36 |
| Mean turnaround (h) | 5.199 | 5.153 | 1.412 | 1.411 | 5.268 | 5.267 | 1.405 | 1.404 |
| P95 turnaround (h) | 8.186 | 8.097 | 1.998 | 1.997 | 8.277 | 8.243 | 1.985 | 1.987 |
| ≤3 h compliance (pp) | 12.32 | 12.74 | 100 | 100 | 11.55 | 11.49 | 100 | 100 |
| Wagons/day | 68.5 | 68.8 | 96 | 96 | 67.2 | 67.55 | 96 | 96 |
| Joint-SLO day rate (0–1) | 0 | 0 | 1 | 1 | 0 | 0 | 1 | 1 |
| Background moves/day | 301.1 | 303.1 | 359.1 | 359.1 | 298.6 | 299.6 | 358.9 | 359 |

### Seven orthogonal effects per endpoint

Each cell is effect [10,000 paired-bootstrap 95% CI], exact two-sided signed-rank p. Main effects are averaged high-minus-low; interactions are product-code high-minus-low (half the usual two-factor difference-of-differences and one-quarter for the triple difference). Marginal tests, no multiplicity correction; p and bootstrap intervals need not agree. `result.json` includes number of nonzero pairs, all panel contrasts, and the between-panel differences of gains.

**Junction stall (s/crossing)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -0.0003904 [-0.001592, 0.0007097] | 0.498 |
| L3 | 0.01248 [0.001872, 0.02382] | 0.04405 |
| L2 | -1.423 [-1.464, -1.38] | 1.907e-06 |
| L4xL3 | 0.0003461 [-0.0008015, 0.001594] | 0.6477 |
| L3xL2 | -0.005384 [-0.0134, 0.002343] | 0.33 |
| L4xL2 | -1.759e-05 [-0.0015, 0.001631] | 0.7285 |
| L4xL3xL2 | 0.0001064 [-0.00157, 0.001603] | 0.7285 |

**Loaded crossings/h**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -0.1797 [-0.2573, -0.1005] | 0.0006161 |
| L3 | 8.718 [8.471, 8.973] | 1.907e-06 |
| L2 | 0.0526 [0.006771, 0.09896] | 0.08109 |
| L4xL3 | 0.1714 [0.09115, 0.249] | 0.0007362 |
| L3xL2 | -0.0526 [-0.09896, -0.006771] | 0.08109 |
| L4xL2 | -0.01302 [-0.07292, 0.04583] | 0.7452 |
| L4xL3xL2 | 0.01302 [-0.04583, 0.07292] | 0.7452 |

**Reverse queue exposure (s)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | 126.3 [62.02, 191.2] | 0.001986 |
| L3 | -7836 [-8025, -7647] | 1.907e-06 |
| L2 | -25.74 [-55.23, 3.067] | 0.05826 |
| L4xL3 | -127.9 [-193.5, -63.57] | 0.001986 |
| L3xL2 | 26.05 [-2.457, 54.97] | 0.05826 |
| L4xL2 | 13.83 [-15.71, 45.98] | 0.7562 |
| L4xL3xL2 | -14.07 [-45.76, 15.16] | 0.7285 |

**Heavy misallocation (pp)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | 0.08944 [-0.07826, 0.2619] | 0.4304 |
| L3 | -61.55 [-61.95, -61.15] | 1.907e-06 |
| L2 | -0.05206 [-0.1791, 0.06477] | 0.5706 |
| L4xL3 | -0.06732 [-0.2501, 0.114] | 0.5459 |
| L3xL2 | 0.02993 [-0.07268, 0.1359] | 0.6215 |
| L4xL2 | -0.02188 [-0.1234, 0.07896] | 0.8408 |
| L4xL3xL2 | -0.0002456 [-0.1266, 0.1156] | 0.9563 |

**Kitting wait (min)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -1.743 [-2.481, -0.9055] | 0.001209 |
| L3 | -3.791 [-4.822, -2.766] | 1.907e-06 |
| L2 | -0.1633 [-0.4442, 0.1109] | 0.2305 |
| L4xL3 | 1.758 [1.052, 2.38] | 0.0002613 |
| L3xL2 | 0.1713 [-0.1147, 0.4609] | 0.2305 |
| L4xL2 | 0.03996 [-0.2717, 0.3602] | 0.9563 |
| L4xL3xL2 | -0.01671 [-0.3345, 0.296] | 0.9854 |

**Mean turnaround (h)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | 0.04235 [0.004002, 0.08097] | 0.04405 |
| L3 | -3.814 [-3.892, -3.732] | 1.907e-06 |
| L2 | -0.01191 [-0.02686, 0.003315] | 0.114 |
| L4xL3 | -0.04922 [-0.0877, -0.01123] | 0.02664 |
| L3xL2 | 0.01132 [-0.003996, 0.02619] | 0.1327 |
| L4xL2 | 0.01111 [-0.001983, 0.02468] | 0.1893 |
| L4xL3xL2 | -0.01121 [-0.02477, 0.001982] | 0.165 |

**P95 turnaround (h)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | 0.05335 [0.01686, 0.09229] | 0.02664 |
| L3 | -6.209 [-6.316, -6.108] | 1.907e-06 |
| L2 | -0.03055 [-0.05456, -0.00559] | 0.01718 |
| L4xL3 | -0.06474 [-0.1061, -0.02488] | 0.01531 |
| L3xL2 | 0.03074 [0.00575, 0.05541] | 0.02664 |
| L4xL2 | 0.01472 [-0.01086, 0.03919] | 0.2611 |
| L4xL3xL2 | -0.01313 [-0.0375, 0.01198] | 0.3884 |

**≤3 h compliance (pp)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -0.506 [-1.042, 0.01488] | 0.105 |
| L3 | 87.98 [86.9, 89.08] | 1.907e-06 |
| L2 | 0.08929 [-0.08929, 0.2679] | 0.3896 |
| L4xL3 | 0.506 [-0.01488, 1.042] | 0.105 |
| L3xL2 | -0.08929 [-0.2679, 0.08929] | 0.3896 |
| L4xL2 | -0.119 [-0.2976, 0.04464] | 0.1797 |
| L4xL3xL2 | 0.119 [-0.04464, 0.2976] | 0.1797 |

**Wagons/day**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -0.6375 [-0.975, -0.3125] | 0.002899 |
| L3 | 27.99 [26.99, 29.04] | 1.907e-06 |
| L2 | 0.1625 [0, 0.3375] | 0.1108 |
| L4xL3 | 0.6375 [0.3125, 0.975] | 0.002899 |
| L3xL2 | -0.1625 [-0.3375, 0] | 0.1108 |
| L4xL2 | 0.0125 [-0.225, 0.25] | 0.9242 |
| L4xL3xL2 | -0.0125 [-0.25, 0.225] | 0.9242 |

**Joint-SLO day rate (0–1)**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | 0 [0, 0] | 1 |
| L3 | 1 [1, 1] | 1.907e-06 |
| L2 | 0 [0, 0] | 1 |
| L4xL3 | 0 [0, 0] | 1 |
| L3xL2 | 0 [0, 0] | 1 |
| L4xL2 | 0 [0, 0] | 1 |
| L4xL3xL2 | 0 [0, 0] | 1 |

**Background moves/day**

| Effect | Point [95% CI] | Exact p |
| --- | --- | --- |
| L4 | -1.525 [-2.475, -0.5625] | 0.006393 |
| L3 | 58.38 [55.61, 61.04] | 1.907e-06 |
| L2 | 0.775 [0.225, 1.375] | 0.02285 |
| L4xL3 | 1.45 [0.5125, 2.388] | 0.006359 |
| L3xL2 | -0.75 [-1.363, -0.1875] | 0.04034 |
| L4xL2 | -0.25 [-1.025, 0.475] | 0.7073 |
| L4xL3xL2 | 0.275 [-0.4503, 1.062] | 0.5887 |

## 4. Station attenuation and bottleneck classification

Changing the bay rate alone from 1.5x to 0.75x, keeping the active workshop tape and N=120, cuts the 111−000 throughput gain from **+27.50 to +9.20/day** (66.5% attenuation) and the compliance gain from **+87.68 to +10.30 pp**. Both policies fail the joint SLO at 0.75x. The low-rate baseline has two simultaneous constraints: bogie occupancy is 98.5%, yet 000 finishes almost 10/day fewer than the process-only reference. With only the quiet offered background change at 0.75x, bogie utilization stays near 99%, the gap from 000 to the transport-free reference shrinks to 1.20/day, and 111 adds **0.45/day** with no joint-SLO improvement. That is the stronger station-limited diagnostic; not an isolated comparison across background levels. The small but positive quiet count gain and the ~0.52 h quiet P95 decrease can coexist: less transport waiting within the same station-capacity ceiling. Under busy 0.75x, 111 actually **increases kitting wait** as it sends components into a saturated bogie queue faster. A local-to-system transmission diagram does not imply the arrows are bottleneck-independent.

| Panel | 000/day | 111/day | Process-only/day | 000 compliance % | 111 compliance % | 000 bogie occupancy | 111 bogie occupancy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Active | 68.5 | 96 | 96 | 12.32 | 100 | 0.5508 | 0.6274 |
| 0.75x, same demand | 63.95 | 73.15 | 73.95 | 6.131 | 16.43 | 0.9853 | 0.9857 |
| 0.75x, quiet | 72.75 | 73.2 | 73.95 | 15.71 | 16.61 | 0.9854 | 0.9857 |

| Metric | Active Δ [95% CI] | 0.75x Δ [95% CI] | Quiet Δ [95% CI] | Active − same-point Δ [95% CI] |
| --- | --- | --- | --- | --- |
| Junction stall (s/crossing) | -1.411 [-1.457, -1.361] | -1.415 [-1.46, -1.366] | -1.448 [-1.488, -1.405] | 0.003988 [-0.003626, 0.01263] |
| Loaded crossings/h | 8.604 [8.342, 8.867] | 6.215 [5.802, 6.598] | 0.01875 [0.00625, 0.03333] | 2.39 [2.123, 2.671] |
| Reverse queue exposure (s) | -7750 [-7947, -7546] | -5434 [-5716, -5143] | -483.1 [-499, -465.5] | -2316 [-2528, -2111] |
| Heavy misallocation (pp) | -61.52 [-62.05, -60.97] | -60.76 [-61.25, -60.26] | -55.22 [-55.99, -54.41] | -0.7532 [-1.352, -0.1389] |
| Kitting wait (min) | -5.714 [-7.14, -4.176] | 43.21 [38.76, 47.49] | -1.952 [-2.596, -1.303] | -48.92 [-53.87, -43.65] |
| Mean turnaround (h) | -3.794 [-3.884, -3.702] | -1.49 [-1.558, -1.418] | -0.2691 [-0.28, -0.258] | -2.305 [-2.381, -2.226] |
| P95 turnaround (h) | -6.199 [-6.31, -6.092] | -1.81 [-1.959, -1.664] | -0.5176 [-0.5649, -0.47] | -4.389 [-4.521, -4.258] |
| ≤3 h compliance (pp) | 87.68 [86.37, 88.99] | 10.3 [9.405, 11.19] | 0.8929 [0.4167, 1.429] | 77.38 [75.83, 79.05] |
| Wagons/day | 27.5 [26.45, 28.6] | 9.2 [8.45, 10] | 0.45 [0.25, 0.65] | 18.3 [17.65, 18.95] |
| Joint-SLO day rate (0–1) | 1 [1, 1] | 0 [0, 0] | 0 [0, 0] | 1 [1, 1] |
| Background moves/day | 57.9 [54.7, 60.95] | 42.45 [39.7, 45.25] | 0 [-0.15, 0.15] | 15.45 [13.15, 17.55] |

## 5. Evidence, verification and operating limits

- Compliance denominator is the 21-hour maturity cohort (84 per active day), counting incomplete mature wagons as misses; durations are completion-conditional. Reverse queue exposure includes unfinished age to horizon. No inferred physical failure probability from simulated zero overlaps. 000→111 mean WIP at active load falls 20.28→5.62 wagons. Independent event sweep equals per-wagon seconds, and `WIP = completed/day × mean completed time in days + unfinished exposure/86400` reconciles exactly. This is finite-window accounting, not a stationary Little's-law assumption.
- Per pass: 132 ring replays; 160 factorial, 80 controls, 560 additional sizing, 120 lower-edge, 1,350 DEV and 85 zero-transport reference runs. `1920` positive/negative schema checks per pass. No interval-capacity/closure overlaps, illegal dispatches, bay-capacity failures or broken kitting precedence. **No continuous trajectories are executed**, so 0 conflicts is not an observed physical-contact counter; the continuous-safety evidence remains the scoped P05 result. Simulated closure intervals are known to the reservation interlock; an unexpected mid-motion obstruction is not an equivalent failure. One handoff per loaded tour; no PLC timing, charging, pedestrian flow, docking retry or vehicle degradation.
- On Windows, staged C++17 `-O3`, Python double run **33.59 s**, EXIT 0, compact sorted untimed payload SHA-256 `0218d4ecfe9a1b57d5507fef2c477ea0e5fb72b2ee0c06b527bc1ae5cfe0359a`. Build directories cleaned; render checks hashes of the input files and existing verified P04/P05 PDFs. Run from root: `python -B experiments/dual_track_v8/system_3layer_integration/run_rf_mars_system_v8.py`; render: same path with `render_report.py`. The publishable result is the F1 workshop + F2-source replay, not F3 factory certification.
- DEV engineering only: MinGW relative `-save-temps=obj` + static runtime resolved object path/dependency issues; stale native assertion processes were stopped and build files removed. Increased off-road staging with the public knob when the fleet mix did not fit, not a map change. Refined the whole-tour guard to a loaded aisle block before freeze to avoid an unnecessarily exclusive baseline. Safe overrun detection checks unacknowledged transfers at the deadline, before the planner can reuse expired space. No such changes were made after running the OOD seeds.
