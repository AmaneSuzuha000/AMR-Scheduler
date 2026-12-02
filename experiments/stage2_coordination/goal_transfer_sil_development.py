"""Paired development-only pilot of the Stage 2 WP4 swept SIL feedback bundle."""

from __future__ import annotations

import hashlib
import itertools
import json
import platform
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any
from unittest.mock import patch

from amr_sched.baselines.policy_registry import is_external_policy, resolve_policy_name
from experiments.stage2_coordination import wp4_track_b_cross_fidelity as wp4

SCENARIOS = ("track1", "track2")
SEEDS = (43001, 43002)
FIXTURE_TIMING_SEED = 301
POLICIES = {
    "rule_v10": "RuleV10PhysicalProposer",
    "V19_ADAPTIVE_RL": "V19AdaptiveCouplingProposer",
    "V20_NAJS": "V20NAJSProposer",
    "V20_1_NAJS": "V201NAJSProposer",
}
TIERS = wp4.TIERS[3:5]
CHECKPOINT_ROOT = "amr_sched/checkpoints/"
EXPECTED_PRIMARY = {
    "V19_ADAPTIVE_RL": CHECKPOINT_ROOT + "v19/v19_hetero_rl.npz",
    "V20_NAJS": CHECKPOINT_ROOT + "v20/v20_critic_weights.npz",
    "V20_1_NAJS": CHECKPOINT_ROOT + "v20/v20_critic_weights.npz",
}
OUT = wp4.ROOT / "results" / "project_acceptance" / "goal_transfer_sil_development_01"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def fixed_fixture(builder: Any) -> Any:
    def build(*, physical: bool, seed: int) -> Any:
        require(seed in SEEDS and physical, "unexpected fixture invocation")
        return builder(physical=physical, seed=FIXTURE_TIMING_SEED)

    return build


def route_state(sim: Any) -> tuple[dict, dict]:
    return (
        {agv.agv_id: tuple(agv.route) for agv in sim.agvs},
        {rid: tuple(edges) for rid, edges in sim._guide_corridors.items()},
    )


def run_episode(scenario: str, tier: str, policy: str, seed: int, hashes: dict[str, str]) -> dict:
    require(scenario in SCENARIOS and tier in TIERS and seed in SEEDS, "invalid pilot cell")
    require(policy in POLICIES and resolve_policy_name(policy) == policy and is_external_policy(policy),
            f"unrecognized or nonexternal policy {policy}")
    counts: Counter = Counter()
    rejections: Counter = Counter()
    observed_shas: set[str] = set()
    observed_backends: set[str] = set()
    coordinators = []
    physics = []

    class ObservedPhysics(wp4._WorkshopContinuousPhysics):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            physics.append(self)

        def step_macro_second(self, sim: Any, t_macro: float, **kwargs: Any) -> Any:
            blocked_edges = kwargs["blocked_edges"]
            counts["scheduled_block_ticks"] += bool(blocked_edges)
            counts["block_edge_present_ticks"] += any(
                sim.network.has_edge(u, v) or sim.network.has_edge(v, u) for u, v in blocked_edges
            )
            counts["slowdown_ticks"] += any(scale < 1.0 for scale in kwargs["speed_factors"].values())
            return super().step_macro_second(sim, t_macro, **kwargs)

    class ObservedCoordinator(wp4.PhysicalCVCRCoordinator):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            delegate = self._external_proposer
            require(self.policy_method == policy and type(delegate).__name__ == POLICIES[policy],
                    f"unexpected proposer for {policy}: {type(delegate).__name__}")
            require(self.budget_ms == 35.0 and self.epoch_interval == 12, "WP4 timing drift")
            require((self._belief_model is not None) == (tier == TIERS[1]), "WP4 belief setting drift")
            coordinators.append(self)
            commit = self.owner.validate_and_commit
            observed_snapshot_digest = None

            def propose(snapshot: Any, network: Any, *, budget_ms: float) -> Any:
                nonlocal observed_snapshot_digest
                raw = delegate(snapshot, network, budget_ms=budget_ms)
                observed_snapshot_digest = snapshot.compute_digest()
                require(raw.policy_id == policy and raw.snapshot_digest == observed_snapshot_digest,
                        f"proposal identity/digest mismatch for {policy} at tick {snapshot.tick}")
                counts["snapshot_checks"] += 1
                future = {t.task_id for t in self.simulator.tasks if t.release_step > snapshot.tick}
                require(not future.intersection(t.task_id for t in snapshot.tasks), "future task row exposed")
                counts["snapshots_with_future_rows_hidden"] += bool(future)
                counts["snapshots_with_future_kit_ids_in_operations"] += any(
                    future.intersection(operation.kit_task_ids) for operation in snapshot.operations
                )
                telemetry = raw.telemetry or {}
                counts["policy_keep_fallbacks"] += bool(telemetry.get("fallback_keep"))
                counts["raw_route_payloads"] += bool(raw.proposed_routes)
                counts["raw_live_repair_payloads"] += bool(raw.proposed_live_repairs)
                counts["raw_bottleneck_lock_payloads"] += bool(raw.proposed_bottleneck_locks)
                if policy in EXPECTED_PRIMARY:
                    sha = telemetry.get("checkpoint_sha256")
                    backend = telemetry.get("inference_backend")
                    require(sha == hashes[EXPECTED_PRIMARY[policy]] and backend == "numpy",
                            f"unexpected checkpoint or backend for {policy}: {sha}, {backend}")
                    observed_shas.add(sha)
                    observed_backends.add(backend)
                return raw

            # Keep the proposer object's PDG interfaces and transaction owner's native validation.
            class ObservedProposer:
                def __getattr__(self, attr: str) -> Any:
                    return getattr(delegate, attr)

                def __call__(self, *args: Any, **kwargs: Any) -> Any:
                    return propose(*args, **kwargs)

            def observe_commit(proposal: Any, *, execution_feedback: Any = None) -> Any:
                require(proposal.snapshot_digest == observed_snapshot_digest, "sanitized proposal digest mismatch")
                before_routes, before_guides = route_state(self.simulator)
                receipt = commit(proposal, execution_feedback=execution_feedback)
                require(receipt.snapshot_digest == observed_snapshot_digest, "transaction digest mismatch")
                after_routes, after_guides = route_state(self.simulator)
                require(receipt.accepted or (before_routes, before_guides) == (after_routes, after_guides),
                        "a rejected transaction altered routes or guides")
                counts["transactions"] += 1
                if receipt.accepted:
                    counts["accepted_transactions"] += 1
                    counts["accepted_route_payloads"] += bool(proposal.proposed_routes)
                    counts["accepted_with_agv_route_state_change"] += before_routes != after_routes
                    counts["accepted_with_guide_state_change"] += before_guides != after_guides
                else:
                    rejections.update(reason.partition(":")[0] for reason in receipt.reasons)
                return receipt

            self._external_proposer = ObservedProposer()
            self.owner.validate_and_commit = observe_commit

    t0 = time.perf_counter()
    # Adapt only this serial experiment invocation. Native owner and physics remain in control.
    with (
        patch.object(wp4, "_build_track1_spec", fixed_fixture(wp4._build_track1_spec)),
        patch.object(wp4, "_build_track2_spec", fixed_fixture(wp4._build_track2_spec)),
        patch.object(wp4, "PhysicalCVCRCoordinator", ObservedCoordinator),
        patch.object(wp4, "_WorkshopContinuousPhysics", ObservedPhysics),
    ):
        result = wp4._run_wp4_episode(scenario, tier, policy, seed)
    require(len(coordinators) == len(physics) == 1, "missing coordinator or physics")
    coord = coordinators[0]
    history = [h for h in coord.history if h.triggered]
    require(len(history) == counts["transactions"] == counts["snapshot_checks"] > 0, "missing decision evidence")
    require(sum(h.receipt_accepted for h in history) == counts["accepted_transactions"], "receipt count mismatch")
    return {
        **result,
        **{key: counts[key] for key in (
            "snapshot_checks", "snapshots_with_future_rows_hidden", "snapshots_with_future_kit_ids_in_operations",
            "policy_keep_fallbacks", "raw_route_payloads", "raw_live_repair_payloads", "raw_bottleneck_lock_payloads",
            "transactions", "accepted_transactions", "accepted_route_payloads", "accepted_with_agv_route_state_change",
            "accepted_with_guide_state_change", "scheduled_block_ticks", "block_edge_present_ticks", "slowdown_ticks",
        )},
        "rejected_transactions": counts["transactions"] - counts["accepted_transactions"],
        "rejection_reasons": dict(sorted(rejections.items())),
        "trigger_reasons": dict(sorted(Counter(h.trigger_reason for h in history).items())),
        "deadline_overruns": sum(h.propose_ms > 35.0 for h in history),
        "reassigned_events": sum(len(h.reassigned_tasks) for h in history),
        "detour_events": sum(len(h.replanned_detours) for h in coord.history),
        "coordinator_corridor_close_events": sum(len(h.closed_corridors) for h in coord.history),
        "min_sampled_pair_clearance_m": round(physics[0].min_pair_clear_m, 6),
        "macroticks_executed": len(coord.history),
        "runtime_checkpoint_sha256": sorted(observed_shas),
        "runtime_inference_backends": sorted(observed_backends),
        "wall_s": round(time.perf_counter() - t0, 2),
    }


def pair_rows(rows: list[dict]) -> list[dict]:
    pairs = []
    by_key = {(r["scenario"], r["seed"], r["policy"], r["tier"]): r for r in rows}
    require(len(by_key) == len(rows) == len(SCENARIOS) * len(SEEDS) * len(POLICIES) * len(TIERS),
            "pilot matrix is incomplete or duplicated")
    for scenario, seed, policy in itertools.product(SCENARIOS, SEEDS, POLICIES):
        t3, t4 = (by_key[scenario, seed, policy, tier] for tier in TIERS)
        pairs.append({
            "scenario": scenario, "seed": seed, "policy": policy,
            "comp100_t3": t3["comp100"], "comp100_t4": t4["comp100"],
            "objective_delta_t4_minus_t3": round(t4["net_obj"] - t3["net_obj"], 2),
            "shield_delta_t4_minus_t3": t4["shield_int"] - t3["shield_int"],
        })
    return pairs


def render(payload: dict) -> str:
    rows = payload["rows"]
    pairs = payload["pairs"]
    lines = [
        "# Stage 2 swept SIL development pilot", "",
        f"The pilot ran {len(rows)} episodes ({len(pairs)} matched T3/T4 pairs) across the two WP4 workshop fixtures. "
        "Seeds 43001 and 43002 were declared for development. Fixture release and due-date offsets are fixed "
        "using construction seed 301. Both fixtures use the stock WP4 slow-robot and corridor-window logic. "
        "The JSON records whether the scheduled blocked edge exists in each fixture and the number of macro ticks exposed.", "",
        "Both tiers use the same 1 s scheduler clock, 0.20 s kinematic substeps, deterministic disturbance schedule, "
        "arrival receipts, turning model, circular braking shield, 12-tick periodic epoch, 35 ms proposal budget, "
        "and 1200-tick main loop. T3 delivers pose/receipt feedback with nominal coordination telemetry. "
        "T4 supplies changing speed/ETA state, explicit corridor and shield-congestion reports, and belief estimation. "
        "Triggered proposal counts and actual route histories can differ. The single bundled contrast estimates "
        "the joint effect in this SIL runner. Wall-clock budgets and execution namespaces prevent a claim of exact reproducibility.", "",
        "The objective is the stock WP4 SIL score: makespan + 2 × summed task/operation tardiness + 5000 × unfinished "
        "tasks + 3000 × unfinished operations + 15 × reassignment events. Completion requires every task and operation. "
        "Sampled overlapping pair-substeps, shield interventions, independent schedule audit and custody changes are recorded separately.", "",
        "| Policy | Complete T3 → T4 | Mean WP4 objective T3 → T4 | Mean Δ T4 − T3 | Better / tied / worse | "
        "Audits passed T3 → T4 | Overlap pair-substeps T3 → T4 | Shield interventions T3 → T4 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for policy in POLICIES:
        t3, t4 = ([r for r in rows if r["tier"] == tier and r["policy"] == policy] for tier in TIERS)
        deltas = [r["objective_delta_t4_minus_t3"] for r in pairs if r["policy"] == policy]
        better, tied, worse = (sum(comparison(x) for x in deltas) for comparison in (
            lambda x: x < 0, lambda x: x == 0, lambda x: x > 0,
        ))
        lines.append(
            f"| `{policy}` | {sum(r['comp100'] for r in t3)}/{len(t3)} → {sum(r['comp100'] for r in t4)}/{len(t4)} | "
            f"{mean(r['net_obj'] for r in t3):.2f} → {mean(r['net_obj'] for r in t4):.2f} | {mean(deltas):+.2f} | "
            f"{better} / {tied} / {worse} | {sum(r['audit_pass'] for r in t3)}/{len(t3)} → "
            f"{sum(r['audit_pass'] for r in t4)}/{len(t4)} | {sum(r['collisions'] for r in t3)} → "
            f"{sum(r['collisions'] for r in t4)} | {sum(r['shield_int'] for r in t3)} → {sum(r['shield_int'] for r in t4)} |"
        )
    lines += ["", "## Paired outcomes", "", "| Fixture | Seed | Policy | Complete T3 → T4 | Objective T3 → T4 | Δ |",
              "|---|---:|---|---|---:|---:|"]
    row_index = {(r["scenario"], r["seed"], r["policy"], r["tier"]): r for r in rows}
    for pair in pairs:
        sc, seed, pol = pair["scenario"], pair["seed"], pair["policy"]
        t3, t4 = (row_index[sc, seed, pol, tier] for tier in TIERS)
        lines.append(f"| {sc} | {seed} | `{pol}` | {int(t3['comp100'])} → {int(t4['comp100'])} | "
                     f"{t3['net_obj']:.2f} → {t4['net_obj']:.2f} | {pair['objective_delta_t4_minus_t3']:+.2f} |")
    totals = {key: sum(r[key] for r in rows) for key in (
        "transactions", "accepted_transactions", "rejected_transactions", "accepted_route_payloads",
        "accepted_with_agv_route_state_change", "accepted_with_guide_state_change", "snapshot_checks",
        "snapshots_with_future_rows_hidden", "snapshots_with_future_kit_ids_in_operations", "custody_viol",
        "raw_live_repair_payloads", "raw_bottleneck_lock_payloads", "policy_keep_fallbacks", "deadline_overruns",
    )}
    lines += [
        "", "## Guard and provenance", "",
        f"- {totals['accepted_transactions']}/{totals['transactions']} transaction receipts were accepted. "
        f"Of the accepted receipts, {totals['accepted_route_payloads']} carried a route payload, "
        f"{totals['accepted_with_agv_route_state_change']} changed simulator AGV route state immediately at commit, "
        f"and {totals['accepted_with_guide_state_change']} changed guide state. Native motion and detour decisions operate separately. "
        f"The physical sanitizer drops live repairs and bottleneck locks; raw proposals carried these in "
        f"{totals['raw_live_repair_payloads']} and {totals['raw_bottleneck_lock_payloads']} decisions respectively.",
        f"- All {totals['snapshot_checks']} observed proposal input/receipt digests matched. Future task rows were absent "
        f"in {totals['snapshots_with_future_rows_hidden']} snapshots with future releases. Operation records still referenced future "
        f"kit task IDs in {totals['snapshots_with_future_kit_ids_in_operations']} of these snapshots. This check covers task-row "
        "visibility and transaction freshness. A sealed future-suffix counterfactual requires a separate experiment.",
        f"- Observed {totals['custody_viol']} custody violations, {totals['policy_keep_fallbacks']} policy-internal KEEP choices, "
        f"and {totals['deadline_overruns']} instrumented proposal times above 35 ms. The timing includes observer overhead.",
        f"- All {len(payload['checkpoint_sha256_before'])} checkpoint source hashes matched before and after the matrix. "
        "Every learned proposal reported the expected primary checkpoint hash and NumPy inference backend. "
        "The raw JSON preserves all file and runtime hashes and each episode’s guard and status counters.",
        "- These two workshop families and two development seeds provide descriptive outcomes. The scope is swept "
        "software-in-the-loop; deployment acceptance and attribution to individual feedback components require separate evidence.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.perf_counter()
    before = wp4.snapshot_frozen_track_b_weights()
    required = set(EXPECTED_PRIMARY.values()) | {
        CHECKPOINT_ROOT + "v19/v19_staged_rl.npz", CHECKPOINT_ROOT + "v17_window_protection.npz",
    }
    require(required <= before.keys(), f"missing packaged checkpoints: {sorted(required - before.keys())}")
    rows = []
    for i, (scenario, seed, policy) in enumerate(itertools.product(SCENARIOS, SEEDS, POLICIES)):
        tiers = TIERS if (i + SEEDS.index(seed)) % 2 == 0 else TIERS[::-1]
        for tier in tiers:
            r = run_episode(scenario, tier, policy, seed, before)
            rows.append(r)
            print(f"{len(rows):02} {scenario} {seed} {policy} {tier[:2]} complete={r['comp100']} "
                  f"obj={r['net_obj']} receipt={r['accepted_transactions']}/{r['transactions']} wall={r['wall_s']}s", flush=True)
    after = wp4.snapshot_frozen_track_b_weights()
    require(before == after, "checkpoint hashes changed within the matrix")
    sources = (Path(__file__), Path(wp4.__file__))
    payload = {
        "schema": "amr.goal-transfer-swept-sil-dev.v1",
        "scope": "unsealed_development_only",
        "source_sha256": {p.relative_to(wp4.ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "execution_seeds": list(SEEDS),
        "fixed_fixture_timing_seed": FIXTURE_TIMING_SEED,
        "proposal_budget_ms": 35.0,
        "nominal_epoch_interval_ticks": 12,
        "wall_s": round(time.perf_counter() - t0, 2),
        "checkpoint_sha256_before": before,
        "checkpoint_sha256_after": after,
        "rows": rows,
        "pairs": pair_rows(rows),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.with_suffix(".json").write_text(json.dumps(payload, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    OUT.with_suffix(".md").write_text(render(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
