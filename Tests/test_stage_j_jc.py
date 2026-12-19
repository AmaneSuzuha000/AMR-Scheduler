"""Stage J+ Wave 2 J-C suite, parity and fail-closed guard tests."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import tools.stage_j.run_stage_j_jc as jc
from amr_sched.stage_j.expert_pool import DEFAULT_ASSET_ROOT, FROZEN_EXPERT_ORDER
from tools.stage_j.run_stage_j_jc import (
    PILOT_SEEDS,
    PRIMARY_SEEDS,
    assert_seed_disjoint,
    dispatch_plan,
    execute_rows,
    planned_rows,
)

ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def test_plan_960_and_interleaved_single_expert_batches() -> None:
    rows = planned_rows()
    require(len(rows) == 960, "plan must contain exactly 960 rows")
    require(sum(r["mode"] == "native" for r in rows) == 600, "native must contain 600 rows")
    require(sum(r["mode"] != "native" for r in rows) == 360, "two controls must contain 180 rows each")
    batches = dispatch_plan(rows)
    require([batch[0]["expert"] for batch in batches[:len(FROZEN_EXPERT_ORDER)]] == list(FROZEN_EXPERT_ORDER), "expert batches were not interleaved")
    require(sorted(r["row_id"] for batch in batches for r in batch) == sorted(r["row_id"] for r in rows), "batch dispatch dropped/duplicated rows")


def test_worker_cost_parity_covers_all_cost_terms() -> None:
    spec = importlib.util.spec_from_file_location("stage_j_test_worker_costs", ROOT / "tools/stage_j/legacy_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fields = module.COST_FIELDS
    require(module.COST_ROUNDING_TOLERANCE == 0.00535 + 1e-8, "2/4-decimal bound changed")
    native = {name: float(index) for index, name in enumerate(fields)}
    accounting = native.copy()
    parity = module._cost_parity(native, accounting)
    require(set(parity) == {f"cost_{name}" for name in fields}, "native parity omitted a cost term")
    accounting["net_obj"] += .01
    require(not module._cost_parity(native, accounting)["cost_net_obj"], "cost mismatch was accepted")


def test_sealed_seed_disjointness_rejects_collisions(tmp_path: Path) -> None:
    assert_seed_disjoint(list(PRIMARY_SEEDS + PILOT_SEEDS))
    with pytest.raises(ValueError, match="intersect"):
        assert_seed_disjoint([91001], sealed={91001})
    (tmp_path / "results").mkdir()
    (tmp_path / "docs/research").mkdir(parents=True)
    for name in ("g3_fresh_blind_holdout.csv", "g5_pristine_blind_holdout.csv", "g4_val72_repair_ablation.csv"):
        with (tmp_path / "results" / name).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["seed", "episode_key"])
            writer.writeheader()
            writer.writerow({"seed": 91991, "episode_key": "ring_91991"})
    (tmp_path / "docs/research/stage_g2_holdout_confirmatory.json").write_text(json.dumps({"seed": 91991}), encoding="utf-8")
    with pytest.raises(ValueError, match="intersect"):
        assert_seed_disjoint([91991], root=tmp_path)


@pytest.mark.skipif(not DEFAULT_ASSET_ROOT.is_dir(), reason="external pinned export is absent")
def test_native_real_rule_and_neural_pilot(tmp_path: Path) -> None:
    rows = [r for r in planned_rows(PILOT_SEEDS[:1]) if r["mode"] == "native" and r["topology"] == "ring" and r["expert"] in {"rule_v10", "IJCAI26_PGMPO"}]
    result = execute_rows(rows, tmp_path, timeout_s=180, deadline_s=360, batch_size=1)
    require(result["status"] == "COMPLETE", f"pilot failed: {result['rows']}")
    require(not result["pairing_errors"], "scenario or initial observable mismatch")
    for row in result["rows"]:
        require(row["cost_sum_err"] <= .0005, "cost identity violated")
        require(row["use_rust"] is True and row["backend"] == "numpy" and row["allow_untrained"] is False, "strict inference configuration changed")
        require(row["pt_load_count"] == 0, "PT file loaded")
        require(row["legacy_rounding_delta"] <= 0.00535 + 1e-8, "unexplained cost rounding")
        require(all(row["native_wrapper_parity"].values()), "native wrapper parity failed")
        require(row["proposal_commit_wall_ms_total"] >= 0 and row["episode_wall_ms"] >= 0, "wall timings absent")
        require(row["proposal_commit_timing_scope"] == "perf_counter_ns_at_env_proposal_commit_boundaries", "virtual duration mislabeled as wall timing")
        require(row["episode_wall_ms"] + row["accounting_wall_ms"] == row["combined_wall_ms"], "native episode wall includes accounting replay")
        require(row["cost_parity_checked_before_canonicalization"] is True, "native costs were canonicalized before parity")
        require(all(f"cost_{name}" in row["native_wrapper_parity"] for name in row["native_cost_terms"]), "native parity cost coverage incomplete")
    neural = next(r for r in result["rows"] if r["expert"] == "IJCAI26_PGMPO")
    require(neural["checkpoint_provenance"], "neural checkpoint provenance absent")
    require(all(len(c["sha256"]) == 64 and c["path"].endswith(".npz") for c in neural["checkpoint_provenance"]), "checkpoint provenance invalid")


def test_budget_rejection_atomicity_and_freeze_interval() -> None:
    spec = importlib.util.spec_from_file_location("stage_j_test_worker_controls", ROOT / "tools/stage_j/legacy_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ns = module.__dict__
    ns["_CONTROL_STATS"].clear()
    class KeepModule:
        ACTION_KEEP = 0
    ns["sys"].modules["amr_sched.rl"] = KeepModule
    try:
        proposal = SimpleNamespace(candidate_digest="candidate", snapshot_digest="snapshot",
                                   proposed_assignment={"old": "new", "urgent": "a1"},
                                   proposed_task_sequences={}, proposed_bays={"op": "new_bay"}, proposed_crews={})
        old = SimpleNamespace(task_id="old", assigned_agv="old_agv", status="assigned")
        urgent = SimpleNamespace(task_id="urgent", assigned_agv=None, release_step=0, hidden_until_release=False,
                                 is_urgent=True, priority="URGENT", status="pending")
        op = SimpleNamespace(op_id="op", bay_id="bay", crew_id=1, started=False, end_step=None)
        sim = SimpleNamespace(_step_cursor=5, tasks=[old, urgent], _task_by_id={"old": old, "urgent": urgent},
                              _pinned_task_queues={})
        owner = SimpleNamespace(_reject=lambda tick, prop, reasons: SimpleNamespace(accepted=False, reasons=reasons))
        env = SimpleNamespace(sim=sim, tracker=SimpleNamespace(operations=[op]), owner=owner, decision_logs=[])
        upper, _ = ns["_churn_upper_bound"](env, proposal)
        require(upper == 3, f"conservative upper bound wrong: {upper}")
        before = ns["_state_fingerprint"](env)
        receipt = owner._reject(5, proposal, ["J_CHANGE_BUDGET"])
        require(not receipt.accepted and receipt.reasons == ["J_CHANGE_BUDGET"], "budget rejection not explicit")
        require(ns["_state_fingerprint"](env) == before, "budget rejection changed state")
        action = SimpleNamespace(is_replan=True)
        def decode(value: int) -> Any:
            return action if value != 0 else SimpleNamespace(is_replan=False)
        env._decode_selected_action = decode
        env._current_mask = lambda obs: [1, 1]
        env.get_observation = lambda: []
        remapped, last = ns["_freeze_action"](env, 2, 0)
        require(remapped == 0 and last == 0, "freeze interval did not force KEEP without advancing last_attempt")
        unchanged, unchanged_last = ns["_freeze_action"](env, 0, last)
        require(unchanged == 0 and unchanged_last == last, "KEEP incorrectly advanced replan timer")
        allowed, allowed_last = ns["_freeze_action"](env, 2, last)
        require(allowed == 0 and allowed_last == last, "sub-32 replan was not frozen")
        later = SimpleNamespace(**{**env.__dict__, "sim": SimpleNamespace(_step_cursor=37)})
        allowed, allowed_last = ns["_freeze_action"](later, 2, last)
        require(allowed == 2 and allowed_last == 37, "expired freeze interval did not permit replan")
    finally:
        ns["sys"].modules.pop("amr_sched.rl", None)


def test_batch_timeout_marks_rows_without_silent_success(tmp_path: Path) -> None:
    if not DEFAULT_ASSET_ROOT.is_dir():
        pytest.skip("external pinned export is absent")
    rows = [r for r in planned_rows(PILOT_SEEDS[:1]) if r["mode"] == "native" and r["topology"] == "ring" and r["expert"] == "rule_v10"]
    result = execute_rows(rows, tmp_path, timeout_s=.001, deadline_s=20, batch_size=1)
    require(len(result["rows"]) == 1 and result["rows"][0]["status"] == "TIMEOUT", "worker timeout was not marked TIMEOUT")
    require(result["status"] == "INCOMPLETE", "timeout reported as complete")



@pytest.mark.parametrize("invalid", ["empty", "duplicate", "unsafe", "missing_status"])
def test_worker_response_integrity_fails_closed(invalid: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    planned = planned_rows(PILOT_SEEDS[:1])[:1]
    returned = {**planned[0], "status": "OK"}
    response_rows = [returned]
    if invalid == "empty":
        response_rows = []
    elif invalid == "duplicate":
        response_rows = [returned, returned.copy()]
    elif invalid == "unsafe":
        returned["actuation_enabled"] = True
    else:
        returned.pop("status")
    response = SimpleNamespace(status="OK", payload={"rows": response_rows}, error=None)
    launcher = SimpleNamespace(run=lambda operation, payload: response)
    monkeypatch.setattr(jc, "stage_isolated_launcher", lambda *args, **kwargs: launcher)
    monkeypatch.setattr(jc, "repo_head", lambda root: "0" * 40)
    result = execute_rows(planned, tmp_path)
    require(result["status"] == "INCOMPLETE", "invalid worker response became COMPLETE")
    require(all(row["status"] == "ERROR" for row in result["rows"]), "invalid response was accepted")


def test_cached_checkpoint_provenance_is_retained_across_same_policy_rows() -> None:
    spec = importlib.util.spec_from_file_location("stage_j_test_worker_provenance", ROOT / "tools/stage_j/legacy_worker.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    ns = module.__dict__
    ns["CHECKPOINTS"].clear()
    ns["_POLICY_CHECKPOINTS"].clear()
    loaded: dict[str, dict[str, str]] = {}
    ns["_rust_required"] = lambda use_rust: None
    ns["_peak_rss"] = lambda: 0

    def fake_episode(instance: dict[str, Any]) -> dict[str, Any]:
        policy = str(instance["expert"])
        if policy not in loaded:
            loaded[policy] = {"path": f"E:/only/{policy}.npz", "sha256": "a" * 64, "provenance": "pinned_f1fc1660_export"}
            ns["CHECKPOINTS"].append(loaded[policy])
        return {"policy": policy, "episode": instance["row_id"]}

    ns["_run_episode"] = fake_episode
    ns["_finish_episode"] = lambda raw, instance: {**raw, "checkpoint_provenance": list(ns["CHECKPOINTS"])}
    instances = [
        {"expert": "V20_NAJS", "row_id": "a"}, {"expert": "V20_NAJS", "row_id": "b"},
        {"expert": "V19_ADAPTIVE_RL", "row_id": "c"}, {"expert": "V20_NAJS", "row_id": "d"},
    ]
    result = module._run_batch({"instances": instances})
    rows = result["rows"]
    require(rows[0]["checkpoint_provenance"] == rows[1]["checkpoint_provenance"], "cached V20 provenance was lost")
    require(rows[3]["checkpoint_provenance"] == rows[0]["checkpoint_provenance"], "return to cached policy lost provenance")
    require(rows[2]["checkpoint_provenance"][0]["path"].endswith("V19_ADAPTIVE_RL.npz"), "policy provenance leaked across experts")
