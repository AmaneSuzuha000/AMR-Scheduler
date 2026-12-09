# V2140 Convergence Delivery Report

Mode `BLIND`. Hardware boundary `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT`. `actuation_enabled=False`.

The custody chain uses local, stage-ordered SHA-256 content hashes. External third-party timestamp certification is absent.

- WP2 algorithm manifest `70e6a8e6b93dd4a7009973257fc39d99203a98c7d1398f83b17649e119cd9c44`
- WP2 frozen protocol `357cc179acbb20bcb0c99ee8884b404095bf36fdf76464a94fcee223a0ec13ef`
- WP2 development ablation `0aeb8a0e5defceaa1be24e3139792421bb72fa5a6d514868ae058a124385bfb9`
- WP2 row-level confirmation `1f7f622f26658db0db7196ed9bd32b053b80c751481bf97f8bc4789a28ebd31c`
- WP3 CRC-LNS v4 freeze `02e14cf3342c1229fd7ec12ffc7389644db12ce67333d9e1543cf881aba8187e`
- WP3 schedule holdout `de10bcb81db4dd859ee87ba008835802bb2ed9b27cc400ae11032604e274404f`
- WP4 physical closed loop `c3134b047bebeaf18e3d8fd2b7870208ac7e034273a85f884e95a0220d916a7c`

## WP1 controller and WP2 development ablation

WP1 covers live causal inputs, commitment-aware dispatch, tiered branch priorities and the realized-recipe `ceiling_v2` bounds. M1 governs fleet admission and M3b prioritizes kitting-critical transport using live state.

WP2-Dev promoted `V2_M1_M3b` as `G5_CoRe_v2` across 147 runs. Safety violations 0. `ceiling_v2` inversions 0. Custody conservation failures 0.

Rank by higher mean completions, higher mean 3h compliance, then lower mean restricted turnaround. Declared arm order breaks exact ties. Every promoted run must pass safety, bounds, and conservation.

| Variant | Mean completions | Mean 3 h compliance | Mean restricted turnaround (min) |
| --- | --- | --- | --- |
| G2_StrongB0 | 40.333 | 41.330% | 166.282 |
| G4_M1_v213 | 46.286 | 90.405% | 149.942 |
| V1_M1_M3a | 46.286 | 90.537% | 149.982 |
| V2_M1_M3b | 46.286 | 91.932% | 147.050 |
| V3_M1_M3a_M3b | 46.286 | 91.932% | 147.050 |
| V4_M1_M3a_M3b_M3c | 46.286 | 91.932% | 147.050 |
| V5_Full_TwoTier | 46.286 | 90.322% | 144.812 |

## WP2 Track 1 sealed Railway03 SLP confirmation

Mode `BLIND`. Executed 435 runs across 145 paired cohorts, with 360 primary, 30 R1 N=24 parity and 45 shock assignments. Production registration specifies 435 runs and 36 Family A claims.

The arrival-compliance denominator includes all eligible exogenous wagon arrivals in `[0, shift_end)`. Follow-up observes each eligible wagon for the 3 h arrival endpoint. R1 N=24 parity and shocks S1–S3 are exploratory.

Family A passed 16 of 36 observed primary claims using exact paired sign tests and Holm correction.

- Completion superiority · 3 / 12 observed, 12 registered
- Turnaround superiority · 6 / 12 observed, 12 registered
- Arrival-compliance noninferiority (−1.5 pp) · 7 / 12 observed, 12 registered

| Panel | Shock | Stratum / N | Arm | Runs | Eligible | Completions | `ceiling_v2` completion UB | Completion headroom | 3 h compliance | `ceiling_v2` 3 h UB | 3 h headroom (pp) | Restricted turnaround (min) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| parity | steady | R1 / 24 | G2_StrongB0 | 10 | 50.00 | 37.70 | 50.00 | 12.30 | 16.20% | 100.00% | 83.80 | 175.33 |
| parity | steady | R1 / 24 | G4_M1_v213 | 10 | 50.00 | 50.00 | 50.00 | 0.00 | 99.40% | 100.00% | 0.60 | 141.13 |
| parity | steady | R1 / 24 | G5_CoRe_v2 | 10 | 50.00 | 50.00 | 50.00 | 0.00 | 99.40% | 100.00% | 0.60 | 140.73 |
| primary | steady | R1 / 12 | G2_StrongB0 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 37.00% | 100.00% | 63.00 | 171.50 |
| primary | steady | R1 / 12 | G4_M1_v213 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 97.50% | 100.00% | 2.50 | 148.15 |
| primary | steady | R1 / 12 | G5_CoRe_v2 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 98.60% | 100.00% | 1.40 | 145.00 |
| primary | steady | R1 / 14 | G2_StrongB0 | 20 | 50.00 | 42.30 | 50.00 | 7.70 | 29.00% | 100.00% | 71.00 | 172.14 |
| primary | steady | R1 / 14 | G4_M1_v213 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 98.80% | 100.00% | 1.20 | 145.72 |
| primary | steady | R1 / 14 | G5_CoRe_v2 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 98.70% | 100.00% | 1.30 | 144.50 |
| primary | steady | R1 / 19 | G2_StrongB0 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 99.00% | 100.00% | 1.00 | 146.03 |
| primary | steady | R1 / 19 | G4_M1_v213 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 100.00% | 100.00% | 0.00 | 136.77 |
| primary | steady | R1 / 19 | G5_CoRe_v2 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 99.90% | 100.00% | 0.10 | 136.29 |
| primary | steady | R1_Mix / 19 | G2_StrongB0 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 77.90% | 100.00% | 22.10 | 153.58 |
| primary | steady | R1_Mix / 19 | G4_M1_v213 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 88.90% | 100.00% | 11.10 | 144.12 |
| primary | steady | R1_Mix / 19 | G5_CoRe_v2 | 20 | 50.00 | 50.00 | 50.00 | 0.00 | 90.30% | 100.00% | 9.70 | 144.44 |
| primary | steady | R3_Cal / 20 | G2_StrongB0 | 20 | 38.00 | 25.20 | 38.00 | 12.80 | 19.21% | 100.00% | 80.79 | 176.02 |
| primary | steady | R3_Cal / 20 | G4_M1_v213 | 20 | 38.00 | 38.00 | 38.00 | 0.00 | 81.97% | 100.00% | 18.03 | 162.24 |
| primary | steady | R3_Cal / 20 | G5_CoRe_v2 | 20 | 38.00 | 38.00 | 38.00 | 0.00 | 84.47% | 100.00% | 15.53 | 162.20 |
| primary | steady | R5_Cal / 20 | G2_StrongB0 | 20 | 36.00 | 26.20 | 36.00 | 9.80 | 8.47% | 100.00% | 91.53 | 177.37 |
| primary | steady | R5_Cal / 20 | G4_M1_v213 | 20 | 36.00 | 36.00 | 36.00 | 0.00 | 50.00% | 100.00% | 50.00 | 165.28 |
| primary | steady | R5_Cal / 20 | G5_CoRe_v2 | 20 | 36.00 | 36.00 | 36.00 | 0.00 | 55.69% | 100.00% | 44.31 | 165.85 |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | 5 | 38.00 | 24.80 | 38.00 | 13.20 | 15.26% | 100.00% | 84.74 | 177.55 |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G4_M1_v213 | 5 | 38.00 | 38.00 | 38.00 | 0.00 | 81.05% | 100.00% | 18.95 | 162.79 |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G5_CoRe_v2 | 5 | 38.00 | 38.00 | 38.00 | 0.00 | 78.95% | 100.00% | 21.05 | 164.48 |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | 5 | 38.00 | 24.80 | 38.00 | 13.20 | 15.26% | 100.00% | 84.74 | 177.55 |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G4_M1_v213 | 5 | 38.00 | 38.00 | 38.00 | 0.00 | 75.79% | 100.00% | 24.21 | 163.93 |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G5_CoRe_v2 | 5 | 38.00 | 38.00 | 38.00 | 0.00 | 81.05% | 100.00% | 18.95 | 163.44 |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | 5 | 46.00 | 20.60 | 46.00 | 25.40 | 12.61% | 100.00% | 87.39 | 177.97 |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G4_M1_v213 | 5 | 46.00 | 39.20 | 46.00 | 6.80 | 32.61% | 100.00% | 67.39 | 172.34 |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G5_CoRe_v2 | 5 | 46.00 | 37.60 | 46.00 | 8.40 | 33.48% | 100.00% | 66.52 | 171.59 |


| Panel | Shock | Stratum / N | Reference | Endpoint | Margin | Mean delta | Pairs | Sign p | Sign Holm p | Wilcoxon p | Wilcoxon Holm p | Outcome |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| parity | steady | R1 / 24 | G4_M1_v213 | completed_wagons | 0 | 0 | 10 | 1 | — | 1 | — | exploratory |
| parity | steady | R1 / 24 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0 | 10 | 0.171875 | — | 0.015625 | — | exploratory |
| parity | steady | R1 / 24 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -24.524 | 10 | 0.623047 | — | 0.695312 | — | exploratory |
| parity | steady | R1 / 24 | G2_StrongB0 | completed_wagons | 0 | 12.3 | 10 | 0.000976562 | — | 0.00195312 | — | exploratory |
| parity | steady | R1 / 24 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.832 | 10 | 0.000976562 | — | 0.00195312 | — | exploratory |
| parity | steady | R1 / 24 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -2076.54 | 10 | 0.000976562 | — | 0.00195312 | — | exploratory |
| primary | steady | R1 / 12 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1 / 12 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.011 | 20 | 0.00590897 | 0.118179 | 0.00588989 | 0.111908 | inconclusive |
| primary | steady | R1 / 12 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -188.932 | 20 | 0.131588 | 1 | 0.0153122 | 0.27562 | inconclusive |
| primary | steady | R1 / 12 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1 / 12 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.616 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1 / 12 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -1590.1 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1 / 14 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1 / 14 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | -0.001 | 20 | 0.0576591 | 1 | 0.0166893 | 0.283718 | inconclusive |
| primary | steady | R1 / 14 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -73.098 | 20 | 0.251722 | 1 | 0.216167 | 1 | inconclusive |
| primary | steady | R1 / 14 | G2_StrongB0 | completed_wagons | 0 | 7.7 | 20 | 1.52588e-05 | 0.000335693 | 3.05176e-05 | 0.000640869 | passed |
| primary | steady | R1 / 14 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.697 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1 / 14 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -1658.07 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1 / 19 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1 / 19 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | -0.001 | 20 | 2.00272e-05 | 0.00042057 | 3.8147e-06 | 8.39233e-05 | passed |
| primary | steady | R1 / 19 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -28.338 | 20 | 0.251722 | 1 | 0.498009 | 1 | inconclusive |
| primary | steady | R1 / 19 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1 / 19 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.009 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1 / 19 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -584.283 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1_Mix / 19 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1_Mix / 19 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.014 | 20 | 0.0206947 | 0.3932 | 0.00476837 | 0.0953674 | inconclusive |
| primary | steady | R1_Mix / 19 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | 19.049 | 20 | 0.748278 | 1 | 0.674223 | 1 | inconclusive |
| primary | steady | R1_Mix / 19 | G2_StrongB0 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R1_Mix / 19 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.124 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R1_Mix / 19 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -548.601 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R3_Cal / 20 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R3_Cal / 20 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.025 | 20 | 0.251722 | 1 | 0.446728 | 1 | inconclusive |
| primary | steady | R3_Cal / 20 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -2.49079 | 20 | 0.588099 | 1 | 0.898317 | 1 | inconclusive |
| primary | steady | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 12.8 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.652632 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -828.88 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R5_Cal / 20 | G4_M1_v213 | completed_wagons | 0 | 0 | 20 | 1 | 1 | 1 | 1 | inconclusive |
| primary | steady | R5_Cal / 20 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.0569444 | 20 | 0.251722 | 1 | 0.06213 | 0.99408 | inconclusive |
| primary | steady | R5_Cal / 20 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | 34.3661 | 20 | 0.748278 | 1 | 0.701181 | 1 | inconclusive |
| primary | steady | R5_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 9.8 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R5_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.472222 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| primary | steady | R5_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -690.815 | 20 | 9.53674e-07 | 3.43323e-05 | 1.90735e-06 | 6.86646e-05 | passed |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G4_M1_v213 | completed_wagons | 0 | 0 | 5 | 1 | — | 1 | — | exploratory |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | -0.0210526 | 5 | 0.8125 | — | 1 | — | exploratory |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | 101.595 | 5 | 0.96875 | — | 0.4375 | — | exploratory |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 13.2 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.636842 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S1_BogieBayOutage | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -784.053 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G4_M1_v213 | completed_wagons | 0 | 0 | 5 | 1 | — | 1 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.0526316 | 5 | 0.5 | — | 0.625 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -29.8421 | 5 | 0.8125 | — | 1 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 13.2 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.657895 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S2_FleetAttrition20pct | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -846.811 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G4_M1_v213 | completed_wagons | 0 | -1.6 | 5 | 0.9375 | — | 0.5 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G4_M1_v213 | within_3h_from_arrival_rate | -0.015 | 0.00869565 | 5 | 0.1875 | — | 0.3125 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G4_M1_v213 | restricted_turnaround_from_arrival_s | 0 | -44.8 | 5 | 0.5 | — | 0.625 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | completed_wagons | 0 | 17 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | within_3h_from_arrival_rate | -0.015 | 0.208696 | 5 | 0.03125 | — | 0.0625 | — | exploratory |
| shock | S3_HeavyReworkSurge | R3_Cal / 20 | G2_StrongB0 | restricted_turnaround_from_arrival_s | 0 | -382.8 | 5 | 0.03125 | — | 0.0625 | — | exploratory |

### Family B R1 economic downsizing

Compare N=12 and N=14 against the same arm at N=19. The reliability bound is the exact one-sided 95% Clopper–Pearson lower bound for each success criterion and their conjunction.

Fleet purchase-cost delta is `Σ (BOM_class(N) − BOM_class(19)) × unit_cost_class`. Charger and facility deltas are separate components outside the vehicle-only calculation. The reported unit costs are illustrative relative vehicle purchase-cost units.

`Flex_Medium_AGV` 1, `Frame_AGV` 1, `Light_Flat_AGV` 1, `Universal_Heavy_AGV` 1, `Wheelset_AGV` 1

| Arm | N | Per-class BOM | Vehicle Δ | Vehicle Δ % | Vehicle cost Δ |
| --- | --- | --- | --- | --- | --- |
| G5_CoRe_v2 | 12 | Flex_Medium_AGV=2, Frame_AGV=2, Light_Flat_AGV=3, Universal_Heavy_AGV=3, Wheelset_AGV=2 | -7 | -36.84% | -7 |
| G5_CoRe_v2 | 14 | Flex_Medium_AGV=2, Frame_AGV=3, Light_Flat_AGV=3, Universal_Heavy_AGV=3, Wheelset_AGV=3 | -5 | -26.32% | -5 |
| G5_CoRe_v2 | 19 | Flex_Medium_AGV=3, Frame_AGV=4, Light_Flat_AGV=4, Universal_Heavy_AGV=4, Wheelset_AGV=4 | 0 | +0.00% | +0 |
| G4_M1_v213 | 12 | Flex_Medium_AGV=2, Frame_AGV=2, Light_Flat_AGV=3, Universal_Heavy_AGV=3, Wheelset_AGV=2 | -7 | -36.84% | -7 |
| G4_M1_v213 | 14 | Flex_Medium_AGV=2, Frame_AGV=3, Light_Flat_AGV=3, Universal_Heavy_AGV=3, Wheelset_AGV=3 | -5 | -26.32% | -5 |
| G4_M1_v213 | 19 | Flex_Medium_AGV=3, Frame_AGV=4, Light_Flat_AGV=4, Universal_Heavy_AGV=4, Wheelset_AGV=4 | 0 | +0.00% | +0 |


| Arm | N | Criterion | Successes / trials | 95% lower bound | Lower bound Δ vs N=19 |
| --- | --- | --- | --- | --- | --- |
| G5_CoRe_v2 | 12 | both | 17 / 20 | 65.63% | -20.46% |
| G5_CoRe_v2 | 12 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G5_CoRe_v2 | 12 | within 3h at least 95pct | 17 / 20 | 65.63% | -20.46% |
| G5_CoRe_v2 | 14 | both | 19 / 20 | 78.39% | -7.70% |
| G5_CoRe_v2 | 14 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G5_CoRe_v2 | 14 | within 3h at least 95pct | 19 / 20 | 78.39% | -7.70% |
| G5_CoRe_v2 | 19 | both | 20 / 20 | 86.09% | +0.00% |
| G5_CoRe_v2 | 19 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G5_CoRe_v2 | 19 | within 3h at least 95pct | 20 / 20 | 86.09% | +0.00% |
| G4_M1_v213 | 12 | both | 16 / 20 | 59.90% | -26.19% |
| G4_M1_v213 | 12 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G4_M1_v213 | 12 | within 3h at least 95pct | 16 / 20 | 59.90% | -26.19% |
| G4_M1_v213 | 14 | both | 19 / 20 | 78.39% | -7.70% |
| G4_M1_v213 | 14 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G4_M1_v213 | 14 | within 3h at least 95pct | 19 / 20 | 78.39% | -7.70% |
| G4_M1_v213 | 19 | both | 20 / 20 | 86.09% | +0.00% |
| G4_M1_v213 | 19 | completed 50 of 50 | 20 / 20 | 86.09% | +0.00% |
| G4_M1_v213 | 19 | within 3h at least 95pct | 20 / 20 | 86.09% | +0.00% |

### IE Workbench fleet screening

Ranked fleet sizes are screening candidates ordered using stationary authored-transport upper bounds (U1/U2/U_tight/Q_max), with fleet size and oversaturation informing the order for candidates whose bound meets the target. Validate candidates in timed production simulation. The sealed v2.13.0 railway03_slp panel covered N in {19, 20, 24} with S1_M1_Governor layered on G2_StrongB0. N=12 and B4_Fair + CoRe-Sched remain outside that panel’s validation scope. A timed verification badge identifies fleet-size evidence for G5_CoRe_v2 under the conditions in the verified envelope. The screening rank, topology policy and selected candidate come from stationary bounds. Use screening-only candidates for further evaluation.

| Rank | Fleet N | Evidence |
| --- | --- | --- |
| 1 | 12 | `timed_simulation_verified` |
| 2 | 14 | `timed_simulation_verified` |
| 3 | 19 | `timed_simulation_verified` |
| 4 | 20 | `screening_only` |
| 5 | 24 | `timed_simulation_verified` |

## WP3 CRC-LNS v4 sealed holdout

Mode `HOLDOUT`. Verified 96 registered schedules. Production widths are W ∈ {15, 25, 35, 50}. Each score uses the same verified FIFO fallback. First-feasible time includes instance and shop setup through verification of that fallback.

| W | Arm | Feasible / rows | Mean time to first feasible (s) | Mean objective | Mean valid LB | Mean gap (%) |
| --- | --- | --- | --- | --- | --- | --- |
| 15 | CPSAT_Warm | 4 / 4 | 0.02828 | 7928.75 | 2083.00 | 270.64 |
| 15 | CRC_LNS_v3 | 4 / 4 | 0.02891 | 7336.50 | 2083.00 | 240.35 |
| 15 | CRC_LNS_v4 | 4 / 4 | 0.02896 | 7004.25 | 2083.00 | 228.06 |
| 15 | HGTS_XLG23 | 4 / 4 | 0.02827 | 7368.50 | 2083.00 | 241.79 |
| 15 | SPGA_JL26 | 4 / 4 | 0.02760 | 7932.00 | 2083.00 | 270.79 |
| 15 | TS_BDY23 | 4 / 4 | 0.02747 | 7643.25 | 2083.00 | 255.25 |
| 25 | CPSAT_Warm | 4 / 4 | 0.08291 | 26895.75 | 3349.00 | 692.66 |
| 25 | CRC_LNS_v3 | 4 / 4 | 0.08341 | 25764.00 | 3349.00 | 654.19 |
| 25 | CRC_LNS_v4 | 4 / 4 | 0.08331 | 23076.25 | 3349.00 | 572.85 |
| 25 | HGTS_XLG23 | 4 / 4 | 0.08375 | 25549.75 | 3349.00 | 649.54 |
| 25 | SPGA_JL26 | 4 / 4 | 0.08446 | 26894.75 | 3349.00 | 692.63 |
| 25 | TS_BDY23 | 4 / 4 | 0.08219 | 26112.50 | 3349.00 | 665.95 |
| 35 | CPSAT_Warm | 4 / 4 | 0.17702 | 55123.50 | 4557.00 | 1100.87 |
| 35 | CRC_LNS_v3 | 4 / 4 | 0.18141 | 53293.75 | 4557.00 | 1056.36 |
| 35 | CRC_LNS_v4 | 4 / 4 | 0.18058 | 48332.75 | 4557.00 | 948.70 |
| 35 | HGTS_XLG23 | 4 / 4 | 0.18132 | 52931.00 | 4557.00 | 1048.13 |
| 35 | SPGA_JL26 | 4 / 4 | 0.18050 | 55095.75 | 4557.00 | 1100.28 |
| 35 | TS_BDY23 | 4 / 4 | 0.17980 | 53842.00 | 4557.00 | 1068.52 |
| 50 | CPSAT_Warm | 4 / 4 | 0.42256 | 117305.00 | 6364.00 | 1734.96 |
| 50 | CRC_LNS_v3 | 4 / 4 | 0.43133 | 114682.75 | 6364.00 | 1689.56 |
| 50 | CRC_LNS_v4 | 4 / 4 | 0.42287 | 103713.50 | 6364.00 | 1519.68 |
| 50 | HGTS_XLG23 | 4 / 4 | 0.40442 | 114702.75 | 6364.00 | 1689.36 |
| 50 | SPGA_JL26 | 4 / 4 | 0.41479 | 117158.00 | 6364.00 | 1732.80 |
| 50 | TS_BDY23 | 4 / 4 | 0.42173 | 115223.25 | 6364.00 | 1697.37 |


| W / panel | Reference | Pairs | Mean paired improvement (%) | Wilcoxon p | Holm p |
| --- | --- | --- | --- | --- | --- |
| 15 | CRC_LNS_v3 | 4 | +2.524 | 0.625 | 1 |
| 15 | TS_BDY23 | 4 | +6.901 | 0.125 | 0.625 |
| 15 | HGTS_XLG23 | 4 | +2.909 | 0.625 | 1 |
| 15 | SPGA_JL26 | 4 | +11.401 | 0.125 | 0.625 |
| 15 | CPSAT_Warm | 4 | +11.364 | 0.125 | 0.625 |
| 25 | CRC_LNS_v3 | 4 | +11.031 | 0.125 | 0.625 |
| 25 | TS_BDY23 | 4 | +12.521 | 0.125 | 0.625 |
| 25 | HGTS_XLG23 | 4 | +10.709 | 0.125 | 0.625 |
| 25 | SPGA_JL26 | 4 | +15.522 | 0.125 | 0.625 |
| 25 | CPSAT_Warm | 4 | +15.526 | 0.125 | 0.625 |
| 35 | CRC_LNS_v3 | 4 | +9.310 | 0.125 | 0.625 |
| 35 | TS_BDY23 | 4 | +10.298 | 0.125 | 0.625 |
| 35 | HGTS_XLG23 | 4 | +8.611 | 0.125 | 0.625 |
| 35 | SPGA_JL26 | 4 | +12.799 | 0.125 | 0.625 |
| 35 | CPSAT_Warm | 4 | +12.850 | 0.125 | 0.625 |
| 50 | CRC_LNS_v3 | 4 | +9.681 | 0.125 | 0.625 |
| 50 | TS_BDY23 | 4 | +10.053 | 0.125 | 0.625 |
| 50 | HGTS_XLG23 | 4 | +9.658 | 0.125 | 0.625 |
| 50 | SPGA_JL26 | 4 | +11.915 | 0.125 | 0.625 |
| 50 | CPSAT_Warm | 4 | +12.020 | 0.125 | 0.625 |
| overall | CRC_LNS_v3 | 16 | +8.137 | 0.000152588 | 0.000305176 |
| overall | TS_BDY23 | 16 | +9.943 | 3.05176e-05 | 0.000152588 |
| overall | HGTS_XLG23 | 16 | +7.972 | 0.000152588 | 0.000305176 |
| overall | SPGA_JL26 | 16 | +12.909 | 3.05176e-05 | 0.000152588 |
| overall | CPSAT_Warm | 16 | +12.940 | 3.05176e-05 | 0.000152588 |

1. W=50 feasibility must be 100% across all four registered instances. **passed**.
2. Mean paired improvement must be at least 3% against each external reference at W=50 and across all holdout widths, with complete pairing.


| Gate 2 panel | External reference | Mean paired improvement (%) | Outcome |
| --- | --- | --- | --- |
| 50 | CPSAT_Warm | +12.020 | passed |
| 50 | HGTS_XLG23 | +9.658 | passed |
| 50 | SPGA_JL26 | +11.915 | passed |
| 50 | TS_BDY23 | +10.053 | passed |
| overall | CPSAT_Warm | +12.940 | passed |
| overall | HGTS_XLG23 | +7.972 | passed |
| overall | SPGA_JL26 | +12.909 | passed |
| overall | TS_BDY23 | +9.943 | passed |

## WP4 MAP02 and Railway03 TCP HIL

Execution scope `continuous_physical_and_hil_twin_simulation`. MAP02 audits all carrier pairs over piecewise-linear motion and uses the native headway audit. The decoupled Railway03 twin reports swept single-robot obstacle clearance and matching fresh VDA/Nav2 feedback.

| Scenario | Map | CBF samples | Guard mediations | Minimum continuous clearance (m) | Collisions | CBF violations | Commitment violations | Custody violations | Deadlocks | Outcome |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1_SingleAGVTransport | wheelset_workshop_v2 | 10 | 0 | 9.000000 | 0 | 0 | 0 | 0 | 0 | pass |
| P2_MultiAGVConflict | wheelset_workshop_v2 | 48 | 1 | 6.000000 | 0 | 0 | 0 | 0 | 0 | pass |
| P3_DelayAndDynamicObstacle | railway03_slp | 332 | 8 | 0.012000 | 0 | 0 | 0 | 0 | 0 | pass |
| P4_DockingAndHandover | railway03_slp | 317 | 0 | 5.672939 | 0 | 0 | 0 | 0 | 0 | pass |

P1 delivered 1 requested load. P2 delivered 3 loads with 5 opposing segments and 6 distinct standby docks.

P3 accepted 332 pose updates at 5 Hz, observed 7 repeated stopped samples and applied 2 upper-scheduler recovery decisions. The bridge reconciled committed state both mid-order and after delivery.

P4 used `AdaptiveServo-Dock` and committed fresh stopped-pose custody receipts railway03-hil-dropoff-1, railway03-hil-receipt-1. WMS conservation passed.

BridgeCompatibilityCheck passed static import and entry-point checks for both files.

- `tools/live_bridge/verify_scheduler_to_gazebo.py` · SHA-256 `fe9979bd178078d52beb904901e0a02f571eb5afe4660be80585c4e037c3e089`
- `tools/scout_mini_ab_commissioning.py` · SHA-256 `cfac27e9f8225397efd89916c7796ae3ee07990d132b207aa5f8a6899212f9e8`

Hardware scope is the continuous simulator and local TCP twin. Onsite robot commissioning is pending.
