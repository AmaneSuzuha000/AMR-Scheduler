"""Task 5: Lightweight Cost-Sensitive & DFL Pilots (`L0 -> L4`).

Compares strictly lightweight models under identical cluster-split data and causal features:
  - L0_LinearCostReg (Ridge cost regression per action)
  - L1_TreeGBDT (HistGradientBoostingRegressor with cluster balancing)
  - L2_CompactMLP (2-layer MLP cost regressor)
  - L3_CostSensitiveRanker (regret-weighted multi-class cross-entropy ranker)
  - L4_DFL_Policy (Decision-Focused soft-min expected counterfactual regret minimization)
"""

from __future__ import annotations

import json
import pathlib
import pickle
import sys
import time
from typing import Any

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.neural_network import MLPRegressor
import torch
import torch.nn as nn

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.carl_decision_value import CARL_OUT_DIR
from experiments.carl_decision_value.causal_features import vectorize_features
from experiments.carl_decision_value.causal_integrity import _pct
from experiments.carl_decision_value.feature_information_audit import event_cost_vector, load_recovery_dataset
from experiments.cpsa_scientific_attribution.recovery_headroom_audit import ACTIONS


class _TorchScorer(nn.Module):
    def __init__(self, in_dim: int) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_dim, 48),
            nn.ReLU(),
            nn.Linear(48, 24),
            nn.ReLU(),
            nn.Linear(24, len(ACTIONS)),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


def _eval_selector(name: str, scores_or_neg_costs: np.ndarray, C_va: np.ndarray, M_va: np.ndarray, lats_ms: list[float]) -> dict[str, Any]:
    """Compute counterfactual regret & ranking accuracy given utility scores (higher=better)."""
    regrets, opt_hits, near_hits, accs = [], [], [], []
    reroute_idx = ACTIONS.index("REROUTE")
    rr_regrets = []
    for i in range(len(C_va)):
        legal = np.where(M_va[i])[0]
        if len(legal) == 0:
            continue
        best_c = float(np.min(C_va[i, legal]))
        pick = int(legal[int(np.argmax(scores_or_neg_costs[i, legal]))])
        reg = float(C_va[i, pick] - best_c)
        regrets.append(reg)
        opt_hits.append(1.0 if reg <= 1e-6 else 0.0)
        near_hits.append(1.0 if reg <= 2.5 else 0.0)
        # Pairwise ranking concordance across legal action pairs
        if len(legal) >= 2:
            conc, tot = 0, 0
            for idx_a in range(len(legal)):
                for idx_b in range(idx_a + 1, len(legal)):
                    a, b = legal[idx_a], legal[idx_b]
                    if abs(C_va[i, a] - C_va[i, b]) > 1e-3:
                        tot += 1
                        if (scores_or_neg_costs[i, a] > scores_or_neg_costs[i, b]) == (C_va[i, a] < C_va[i, b]):
                            conc += 1
            if tot > 0:
                accs.append(conc / tot)
        if M_va[i, reroute_idx]:
            rr_regrets.append(float(C_va[i, reroute_idx] - best_c))
        else:
            rr_regrets.append(float(C_va[i, ACTIONS.index("KEEP")] - best_c))

    return {
        "model": name,
        "val_mean_regret": round(float(np.mean(regrets)) if regrets else 0.0, 3),
        "val_median_regret": round(float(np.median(regrets)) if regrets else 0.0, 3),
        "val_pair_rank_acc": round(float(np.mean(accs)) if accs else 0.0, 4),
        "val_opt_hit_rate": round(float(np.mean(opt_hits)) if opt_hits else 0.0, 4),
        "val_near_hit_rate": round(float(np.mean(near_hits)) if near_hits else 0.0, 4),
        "reroute_val_regret": round(float(np.mean(rr_regrets)) if rr_regrets else 0.0, 3),
        "inf_p50_ms": _pct(lats_ms, 0.50),
        "inf_p95_ms": _pct(lats_ms, 0.95),
    }


def _train_and_eval_fraction(
    train_evs: list[dict[str, Any]],
    val_evs: list[dict[str, Any]],
    tier: str,
    save_models: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    X_tr_raw = np.asarray([vectorize_features(e["features"], tier) for e in train_evs], dtype=float)
    X_va_raw = np.asarray([vectorize_features(e["features"], tier) for e in val_evs], dtype=float)
    mu = np.mean(X_tr_raw, axis=0)
    sd = np.maximum(1e-6, np.std(X_tr_raw, axis=0))
    X_tr = (X_tr_raw - mu) / sd
    X_va = (X_va_raw - mu) / sd

    C_tr = np.zeros((len(train_evs), len(ACTIONS)), dtype=float)
    M_tr = np.zeros((len(train_evs), len(ACTIONS)), dtype=bool)
    for i, e in enumerate(train_evs):
        C_tr[i], M_tr[i] = event_cost_vector(e, "h40")

    C_va = np.zeros((len(val_evs), len(ACTIONS)), dtype=float)
    M_va = np.zeros((len(val_evs), len(ACTIONS)), dtype=bool)
    for i, e in enumerate(val_evs):
        C_va[i], M_va[i] = event_cost_vector(e, "h40")

    # Cluster balancing weights (prevent high-event episodes from dominating fit)
    cl_counts: dict[str, int] = {}
    for e in train_evs:
        cl_counts[e["cluster_id"]] = cl_counts.get(e["cluster_id"], 0) + 1
    w_tr = np.asarray([1.0 / max(1, cl_counts[e["cluster_id"]]) for e in train_evs], dtype=float)
    w_tr = w_tr / np.mean(w_tr)

    models_bundle: dict[str, Any] = {"tier": tier, "mu": mu, "sd": sd}
    metrics: list[dict[str, Any]] = []

    # L0: Ridge Cost Regression
    l0_regs = {}
    l0_scores = np.full_like(C_va, -1e6)
    l0_lats = []
    for a_i, act in enumerate(ACTIONS):
        tr_idx = np.where(M_tr[:, a_i])[0]
        if len(tr_idx) >= 5:
            m = Ridge(alpha=5.0)
            m.fit(X_tr[tr_idx], C_tr[tr_idx, a_i], sample_weight=w_tr[tr_idx])
            l0_regs[act] = m
    for i in range(len(X_va)):
        t0 = time.perf_counter()
        row = X_va[i : i + 1]
        for a_i, act in enumerate(ACTIONS):
            if act in l0_regs:
                l0_scores[i, a_i] = -float(l0_regs[act].predict(row)[0])
        l0_lats.append((time.perf_counter() - t0) * 1000.0)
    models_bundle["L0_LinearCostReg"] = l0_regs
    metrics.append(_eval_selector("L0_LinearCostReg", l0_scores, C_va, M_va, l0_lats))

    # L1: Tree / HistGBDT
    l1_regs = {}
    l1_scores = np.full_like(C_va, -1e6)
    l1_lats = []
    for a_i, act in enumerate(ACTIONS):
        tr_idx = np.where(M_tr[:, a_i])[0]
        if len(tr_idx) >= 8:
            m = HistGradientBoostingRegressor(max_depth=3, max_iter=65, learning_rate=0.07, l2_regularization=1.5, random_state=42)
            m.fit(X_tr[tr_idx], C_tr[tr_idx, a_i], sample_weight=w_tr[tr_idx])
            l1_regs[act] = m
    for i in range(len(X_va)):
        t0 = time.perf_counter()
        row = X_va[i : i + 1]
        for a_i, act in enumerate(ACTIONS):
            if act in l1_regs:
                l1_scores[i, a_i] = -float(l1_regs[act].predict(row)[0])
        l1_lats.append((time.perf_counter() - t0) * 1000.0)
    models_bundle["L1_TreeGBDT"] = l1_regs
    metrics.append(_eval_selector("L1_TreeGBDT", l1_scores, C_va, M_va, l1_lats))

    # L2: Compact MLP Cost Regressor
    l2_regs = {}
    l2_scores = np.full_like(C_va, -1e6)
    l2_lats = []
    for a_i, act in enumerate(ACTIONS):
        tr_idx = np.where(M_tr[:, a_i])[0]
        if len(tr_idx) >= 8:
            m = MLPRegressor(hidden_layer_sizes=(48, 24), alpha=2.0, max_iter=800, early_stopping=True, random_state=42)
            m.fit(X_tr[tr_idx], C_tr[tr_idx, a_i])
            l2_regs[act] = m
    for i in range(len(X_va)):
        t0 = time.perf_counter()
        row = X_va[i : i + 1]
        for a_i, act in enumerate(ACTIONS):
            if act in l2_regs:
                l2_scores[i, a_i] = -float(l2_regs[act].predict(row)[0])
        l2_lats.append((time.perf_counter() - t0) * 1000.0)
    models_bundle["L2_CompactMLP"] = l2_regs
    metrics.append(_eval_selector("L2_CompactMLP", l2_scores, C_va, M_va, l2_lats))

    # Tensor prep for L3 & L4
    xt = torch.tensor(X_tr, dtype=torch.float32)
    ct = torch.tensor(C_tr, dtype=torch.float32)
    mt = torch.tensor(M_tr, dtype=torch.bool)
    wt = torch.tensor(w_tr, dtype=torch.float32)
    xv = torch.tensor(X_va, dtype=torch.float32)
    min_tr = torch.where(mt, ct, torch.tensor(1e6)).min(dim=1, keepdim=True).values
    max_tr = torch.where(mt, ct, torch.tensor(-1e6)).max(dim=1, keepdim=True).values
    best_a_idx = torch.where(mt, ct, torch.tensor(1e6)).argmin(dim=1)
    rel_c = torch.where(mt, ct - min_tr, torch.tensor(0.0))
    spread_w = wt * torch.clamp((max_tr.squeeze(1) - min_tr.squeeze(1)) / 20.0, min=0.1, max=5.0)

    # L3: Cost-Sensitive Classification / Ranking
    torch.manual_seed(42)
    l3_net = _TorchScorer(X_tr.shape[1])
    opt3 = torch.optim.AdamW(l3_net.parameters(), lr=4e-3, weight_decay=2e-2)
    ce_fn = nn.CrossEntropyLoss(reduction="none")
    for _ in range(240):
        opt3.zero_grad()
        logits = l3_net(xt).masked_fill(~mt, -1e9)
        loss = (ce_fn(logits, best_a_idx) * spread_w).mean()
        loss.backward()
        opt3.step()
    l3_net.eval()
    l3_scores = np.zeros_like(C_va)
    l3_lats = []
    with torch.no_grad():
        for i in range(len(X_va)):
            t0 = time.perf_counter()
            l3_scores[i] = l3_net(xv[i : i + 1]).numpy()[0]
            l3_lats.append((time.perf_counter() - t0) * 1000.0)
    models_bundle["L3_CostSensitiveRanker"] = l3_net.state_dict()
    metrics.append(_eval_selector("L3_CostSensitiveRanker", l3_scores, C_va, M_va, l3_lats))

    # L4: Decision-Focused Learning (Clipped Counterfactual Regret + Auxiliary Ranking Anchor)
    torch.manual_seed(43)
    l4_net = _TorchScorer(X_tr.shape[1])
    opt4 = torch.optim.AdamW(l4_net.parameters(), lr=3e-3, weight_decay=3e-2)
    tau = 0.70
    rel_c_clip = torch.clamp(rel_c, 0.0, 120.0)
    for _ in range(320):
        opt4.zero_grad()
        logits = l4_net(xt).masked_fill(~mt, -1e9)
        probs = torch.softmax(logits / tau, dim=1)
        exp_reg = (probs * rel_c_clip).sum(dim=1)
        loss = (exp_reg * wt).mean() + 0.15 * (ce_fn(logits, best_a_idx) * wt).mean()
        loss.backward()
        opt4.step()
    l4_net.eval()
    l4_scores = np.zeros_like(C_va)
    l4_lats = []
    with torch.no_grad():
        for i in range(len(X_va)):
            t0 = time.perf_counter()
            l4_scores[i] = l4_net(xv[i : i + 1]).numpy()[0]
            l4_lats.append((time.perf_counter() - t0) * 1000.0)
    models_bundle["L4_DFL_Policy"] = l4_net.state_dict()
    metrics.append(_eval_selector("L4_DFL_Policy", l4_scores, C_va, M_va, l4_lats))

    if save_models:
        mdir = CARL_OUT_DIR / "models"
        mdir.mkdir(parents=True, exist_ok=True)
        with (mdir / "carl_models_bundle.pkl").open("wb") as f:
            pickle.dump(models_bundle, f)

    return metrics, models_bundle


def main() -> None:
    CARL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    events = load_recovery_dataset()
    train_evs = [e for e in events if e["split"] == "train"]
    val_evs = [e for e in events if e["split"] == "val"]

    # Pick optimal feature tier selected cleanly by Task 4
    ab_path = CARL_OUT_DIR / "information_value_ablation.json"
    if ab_path.exists():
        ab = json.loads(ab_path.read_text(encoding="utf-8"))
        best_tier = str(ab.get("best_tier_by_val_regret", "F3"))
    else:
        best_tier = "F3"

    print(f"=== [CARL Task 5] Cost-Sensitive & DFL Pilots (`tier={best_tier}`, Train={len(train_evs)}, Val={len(val_evs)}) ===", flush=True)
    full_metrics, _ = _train_and_eval_fraction(train_evs, val_evs, best_tier, save_models=True)
    for m in full_metrics:
        print(
            f"  [{m['model']:24s}] ValRegret={m['val_mean_regret']:6.3f} (vs REROUTE={m['reroute_val_regret']:6.3f}) "
            f"RankAcc={100*m['val_pair_rank_acc']:5.1f}% Hit={100*m['val_opt_hit_rate']:5.1f}% P95={m['inf_p95_ms']:.3f}ms",
            flush=True,
        )

    # H1a learning curve check across cluster subsets (50% vs 100% clusters)
    clusters = sorted({e["cluster_id"] for e in train_evs})
    half_cl = set(clusters[: max(1, len(clusters) // 2)])
    half_tr = [e for e in train_evs if e["cluster_id"] in half_cl]
    half_metrics, _ = _train_and_eval_fraction(half_tr, val_evs, best_tier, save_models=False)

    payload = {
        "wall_s": round(time.perf_counter() - t0, 2),
        "feature_tier": best_tier,
        "n_train": len(train_evs),
        "n_val": len(val_evs),
        "models_full": full_metrics,
        "models_half_clusters": half_metrics,
    }
    (CARL_OUT_DIR / "cost_sensitive_learning_report.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md = [
        "# Task 5: Lightweight Cost-Sensitive & DFL Pilots Report (`IF-CARL-DECISION-VALUE-01`)",
        "",
        f"> 特征层级: **`{best_tier}`** · `Train={len(train_evs)}` (`{len(clusters)}` 簇) · `Val={len(val_evs)}` · 全模型无 GNN / 无 PPO",
        "",
        "| 模型 (`L0-L4`) | Val 平均 Regret | `Always_REROUTE` Regret | 成对排序准确率 | 最优命中率 | 近优命中率 (`<=2.5`) | 推理 P95 (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in full_metrics:
        md.append(
            f"| `{m['model']}` | **{m['val_mean_regret']:.3f}** | {m['reroute_val_regret']:.3f} | "
            f"{100*m['val_pair_rank_acc']:.1f}% | {100*m['val_opt_hit_rate']:.1f}% | {100*m['val_near_hit_rate']:.1f}% | {m['inf_p95_ms']:.3f} |"
        )
    md.extend([
        "",
        "## H1a 样本量敏感性对照（50% 训练簇 vs 100% 训练簇 `L4_DFL_Policy`）",
        f"- 50% 簇 (`n={len(half_tr)}`): `Val Regret = {next(x['val_mean_regret'] for x in half_metrics if x['model']=='L4_DFL_Policy'):.3f}`",
        f"- 100% 簇 (`n={len(train_evs)}`): `Val Regret = {next(x['val_mean_regret'] for x in full_metrics if x['model']=='L4_DFL_Policy'):.3f}`",
    ])
    (CARL_OUT_DIR / "cost_sensitive_learning_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"Saved Task 5 learning report -> {CARL_OUT_DIR / 'cost_sensitive_learning_report.md'}", flush=True)


if __name__ == "__main__":
    main()
