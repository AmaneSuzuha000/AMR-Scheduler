"""Task 4: Causal Information Value Ablation (`F0 -> F1 -> F2 -> F3 -> F4`).

Tests H1b cleanly on identical Train -> Val splits and identical models
(`HistGradientBoostingRegressor` + `CostSensitiveSoftmax`), measuring both
predictive error and downstream decision regret / ranking accuracy.
"""

from __future__ import annotations

import json
import pathlib
import sys
import time
from typing import Any

import numpy as np
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
import torch
import torch.nn as nn

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR
from experiments.carl_decision_value.causal_features import FEATURE_GROUPS, vectorize_features
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS


def load_recovery_dataset() -> list[dict[str, Any]]:
    v2_path = CARL_OUT_DIR / "recovery_dataset_v2.jsonl"
    ds_path = v2_path if v2_path.exists() else (CARL_OUT_DIR / "recovery_dataset.jsonl")
    if not ds_path.exists():
        raise FileNotFoundError(f"Missing dataset {ds_path}; run Task 3 first.")
    rows = []
    with ds_path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def event_cost_vector(ev: dict[str, Any], horizon_key: str = "h40") -> tuple[np.ndarray, np.ndarray]:
    """Return `(costs[5], legal_mask[5])` aligned with `ACTIONS`."""
    costs = np.zeros(len(ACTIONS), dtype=float)
    mask = np.zeros(len(ACTIONS), dtype=bool)
    for i, act in enumerate(ACTIONS):
        info = ev["causal_mc"].get(act, {})
        h = info.get("horizons", {}).get(horizon_key, {})
        if ev["legal_mask"].get(act, False) and h and h.get("safe", False):
            mask[i] = True
            costs[i] = float(h["cost"])
        else:
            costs[i] = 1e4
    return costs, mask


def _fit_eval_tier(
    train_evs: list[dict[str, Any]],
    val_evs: list[dict[str, Any]],
    tier: str,
) -> dict[str, Any]:
    """Train identical GBDT CostRegressor + Compact Cost-Sensitive Ranker on tier features."""
    X_tr_raw = np.asarray([vectorize_features(e["features"], tier) for e in train_evs], dtype=float)
    X_va_raw = np.asarray([vectorize_features(e["features"], tier) for e in val_evs], dtype=float)
    mu = np.mean(X_tr_raw, axis=0)
    sd = np.maximum(1e-6, np.std(X_tr_raw, axis=0))
    X_tr = (X_tr_raw - mu) / sd
    X_va = (X_va_raw - mu) / sd

    C_tr = np.zeros((len(train_evs), len(ACTIONS)), dtype=float)
    M_tr = np.zeros((len(train_evs), len(ACTIONS)), dtype=bool)
    for i, ev in enumerate(train_evs):
        C_tr[i], M_tr[i] = event_cost_vector(ev, "h40")

    C_va = np.zeros((len(val_evs), len(ACTIONS)), dtype=float)
    M_va = np.zeros((len(val_evs), len(ACTIONS)), dtype=bool)
    for i, ev in enumerate(val_evs):
        C_va[i], M_va[i] = event_cost_vector(ev, "h40")

    # 1. Identical HistGBDT per-action regressor
    gbdt_preds = np.full_like(C_va, 1e6)
    mae_list, true_all = [], []
    for a_i in range(len(ACTIONS)):
        tr_idx = np.where(M_tr[:, a_i])[0]
        va_idx = np.where(M_va[:, a_i])[0]
        if len(tr_idx) < 8:
            continue
        reg = HistGradientBoostingRegressor(max_depth=3, max_iter=60, learning_rate=0.08, l2_regularization=1.0, random_state=42)
        reg.fit(X_tr[tr_idx], C_tr[tr_idx, a_i])
        if len(va_idx) > 0:
            p_va = reg.predict(X_va[va_idx])
            gbdt_preds[va_idx, a_i] = p_va
            mae_list.extend(np.abs(p_va - C_va[va_idx, a_i]).tolist())
            true_all.extend(C_va[va_idx, a_i].tolist())

    # Compute regret & accuracy for GBDT selector on val
    gbdt_regrets, gbdt_opt_hits, gbdt_near_hits, gbdt_rhos = [], [], [], []
    always_reroute_idx = ACTIONS.index("REROUTE")
    reroute_regrets = []
    for i in range(len(val_evs)):
        legal_idx = np.where(M_va[i])[0]
        if len(legal_idx) == 0:
            continue
        best_c = float(np.min(C_va[i, legal_idx]))
        # Choose action with minimum predicted cost among legal actions
        pick = int(legal_idx[int(np.argmin(gbdt_preds[i, legal_idx]))])
        regret = float(C_va[i, pick] - best_c)
        gbdt_regrets.append(regret)
        gbdt_opt_hits.append(1.0 if regret <= 1e-6 else 0.0)
        gbdt_near_hits.append(1.0 if regret <= 2.5 else 0.0)
        if M_va[i, always_reroute_idx]:
            reroute_regrets.append(float(C_va[i, always_reroute_idx] - best_c))
        else:
            keep_idx = ACTIONS.index("KEEP")
            reroute_regrets.append(float(C_va[i, keep_idx] - best_c))
        if len(legal_idx) >= 3 and np.std(C_va[i, legal_idx]) > 1e-6 and np.std(gbdt_preds[i, legal_idx]) > 1e-6:
            r, _ = spearmanr(-gbdt_preds[i, legal_idx], -C_va[i, legal_idx])
            if np.isfinite(r):
                gbdt_rhos.append(float(r))

    # 2. Identical PyTorch Cost-Sensitive Softmax selector (H1d-aware evaluation across F0..F4)
    torch.manual_seed(42)
    net = nn.Sequential(
        nn.Linear(X_tr.shape[1], 32),
        nn.ReLU(),
        nn.Linear(32, len(ACTIONS)),
    )
    opt = torch.optim.AdamW(net.parameters(), lr=5e-3, weight_decay=2e-2)
    xt = torch.tensor(X_tr, dtype=torch.float32)
    ct = torch.tensor(C_tr, dtype=torch.float32)
    mt = torch.tensor(M_tr, dtype=torch.bool)
    min_tr = torch.where(mt, ct, torch.tensor(1e6)).min(dim=1, keepdim=True).values
    rel_c_tr = torch.where(mt, ct - min_tr, torch.tensor(0.0))

    for _ep in range(180):
        opt.zero_grad()
        logits = net(xt).masked_fill(~mt, -1e9)
        probs = torch.softmax(logits, dim=1)
        loss = (probs * rel_c_tr).sum(dim=1).mean()
        loss.backward()
        opt.step()

    with torch.no_grad():
        xv = torch.tensor(X_va, dtype=torch.float32)
        mv = torch.tensor(M_va, dtype=torch.bool)
        va_logits = net(xv).masked_fill(~mv, -1e9).numpy()

    dfl_regrets, dfl_opt_hits, dfl_near_hits = [], [], []
    for i in range(len(val_evs)):
        legal_idx = np.where(M_va[i])[0]
        if len(legal_idx) == 0:
            continue
        best_c = float(np.min(C_va[i, legal_idx]))
        pick = int(legal_idx[int(np.argmax(va_logits[i, legal_idx]))])
        reg = float(C_va[i, pick] - best_c)
        dfl_regrets.append(reg)
        dfl_opt_hits.append(1.0 if reg <= 1e-6 else 0.0)
        dfl_near_hits.append(1.0 if reg <= 2.5 else 0.0)

    return {
        "tier": tier,
        "n_features": len(FEATURE_GROUPS[tier]),
        "gbdt_val_mae": round(float(np.mean(mae_list)) if mae_list else 0.0, 2),
        "gbdt_spearman": round(float(np.mean(gbdt_rhos)) if gbdt_rhos else 0.0, 4),
        "gbdt_mean_regret": round(float(np.mean(gbdt_regrets)) if gbdt_regrets else 0.0, 3),
        "gbdt_opt_hit_rate": round(float(np.mean(gbdt_opt_hits)) if gbdt_opt_hits else 0.0, 4),
        "gbdt_near_hit_rate": round(float(np.mean(gbdt_near_hits)) if gbdt_near_hits else 0.0, 4),
        "dfl_mean_regret": round(float(np.mean(dfl_regrets)) if dfl_regrets else 0.0, 3),
        "dfl_opt_hit_rate": round(float(np.mean(dfl_opt_hits)) if dfl_opt_hits else 0.0, 4),
        "dfl_near_hit_rate": round(float(np.mean(dfl_near_hits)) if dfl_near_hits else 0.0, 4),
        "always_reroute_regret": round(float(np.mean(reroute_regrets)) if reroute_regrets else 0.0, 3),
    }


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    events = load_recovery_dataset()
    train_evs = [e for e in events if e["split"] == "train"]
    val_evs = [e for e in events if e["split"] in ("val", "dev_test")]
    # Wait: keep pure Val vs Train strictly separated without touching dev_test!
    val_only = [e for e in events if e["split"] == "val"]

    print(f"=== [CARL Task 4] Incremental Feature Information Audit (Train={len(train_evs)}, Val={len(val_only)}) ===", flush=True)
    results = []
    for tier in ("F0", "F1", "F2", "F2P", "F3", "F4"):
        r = _fit_eval_tier(train_evs, val_only, tier)
        results.append(r)
        print(
            f"  [{tier} ({r['n_features']:2d}d)] GBDT Regret={r['gbdt_mean_regret']:6.3f} (Hit={100*r['gbdt_opt_hit_rate']:4.1f}%) | "
            f"DFL Regret={r['dfl_mean_regret']:6.3f} (Hit={100*r['dfl_opt_hit_rate']:4.1f}%) | Always_REROUTE={r['always_reroute_regret']:6.3f}",
            flush=True,
        )

    best_tier = min(results, key=lambda x: min(x["gbdt_mean_regret"], x["dfl_mean_regret"]))["tier"]
    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "n_train": len(train_evs),
        "n_val": len(val_only),
        "best_tier_by_val_regret": best_tier,
        "tiers": results,
    }
    (CARL_OUT_DIR / "information_value_ablation.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 4: Incremental Causal Information Value Ablation (`F0 -> F4`)",
        "",
        f"> `Train={len(train_evs)}`, `Val={len(val_only)}`（严格全回合簇隔离，零 Dev-Test/盲测触碰）· 验证集最低遗憾特征层级: **`{best_tier}`**",
        "",
        "| 特征层级 | 维度 | GBDT MAE | GBDT Regret | GBDT 最优命中 | DFL Regret | DFL 最优命中 | `Always_REROUTE` Regret |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in results:
        md.append(
            f"| `{r['tier']}` | {r['n_features']} | {r['gbdt_val_mae']:.2f} | {r['gbdt_mean_regret']:.3f} | "
            f"{100*r['gbdt_opt_hit_rate']:.1f}% | **{r['dfl_mean_regret']:.3f}** | **{100*r['dfl_opt_hit_rate']:.1f}%** | {r['always_reroute_regret']:.3f} |"
        )
    (CARL_OUT_DIR / "information_value_ablation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 4 ablation -> {CARL_OUT_DIR / 'information_value_ablation.md'}", flush=True)


if __name__ == "__main__":
    main()
