#!/usr/bin/env python3
"""
EDA Step 4: Outlier Detection & Statistical Tests
- Detect RTT outliers using IQR method
- Autocorrelation analysis of RTT series
- Kruskal-Wallis test across networks
- Mann-Whitney U pairwise comparisons
- Run-to-run repeatability (run1 vs run2)
"""

import os
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns
from scipy import stats
from itertools import combinations

OUTPUT_DIR = os.environ.get("AQMP_EDA_OUTPUT", os.path.join(os.path.dirname(__file__), "..", "build", "eda"))
client_df = pd.read_pickle(os.path.join(OUTPUT_DIR, "client_data.pkl"))

sns.set_theme(style="whitegrid", font_scale=1.1)
NET_ORDER = ["airtel_5g", "jio_5g", "college_wifi", "home_wifi"]
COLORS = {"airtel_5g": "#E63946", "jio_5g": "#457B9D",
          "college_wifi": "#2A9D8F", "home_wifi": "#E9C46A"}

steady_valid = client_df[(client_df["status"] == "STEADY") & (client_df["rtt_ms"] > 0)].copy()

print("╔══════════════════════════════════════════════════════════════╗")
print("║  EDA Step 4: Outlier Detection & Statistical Tests          ║")
print("╚══════════════════════════════════════════════════════════════╝")

# ── 1. Outlier Detection (IQR method) ─────────────────────────────────
print("\n" + "="*70)
print("1. OUTLIER DETECTION (IQR × 1.5 method)")
print("="*70)

outlier_rows = []
for (net, run), grp in steady_valid.groupby(["network", "run"]):
    rtt = grp["rtt_ms"]
    q1, q3 = rtt.quantile(0.25), rtt.quantile(0.75)
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    outliers = rtt[(rtt < lower) | (rtt > upper)]
    outlier_rows.append({
        "network": net, "run": run,
        "n_total": len(rtt), "n_outliers": len(outliers),
        "outlier_pct": round(100 * len(outliers) / len(rtt), 2),
        "iqr": round(iqr, 1), "lower_fence": round(lower, 1),
        "upper_fence": round(upper, 1),
        "outlier_min": round(outliers.min(), 1) if len(outliers) > 0 else None,
        "outlier_max": round(outliers.max(), 1) if len(outliers) > 0 else None,
    })
    print(f"  {net:15s} {run}: IQR={iqr:.1f} | fence=[{lower:.1f}, {upper:.1f}] | "
          f"outliers={len(outliers)} ({100*len(outliers)/len(rtt):.1f}%)")

outlier_df = pd.DataFrame(outlier_rows)
outlier_df.to_csv(os.path.join(OUTPUT_DIR, "step4_outliers.csv"), index=False)

# Outlier visualization
fig, axes = plt.subplots(2, 4, figsize=(18, 8))
fig.suptitle("RTT Outlier Detection (IQR Method)", fontsize=14, fontweight="bold")
for i, (net, run) in enumerate([(n, r) for n in NET_ORDER for r in ["run1", "run2"]]):
    ax = axes[i % 2, i // 2]
    grp = steady_valid[(steady_valid["network"] == net) & (steady_valid["run"] == run)]
    rtt = grp["rtt_ms"]
    q1, q3 = rtt.quantile(0.25), rtt.quantile(0.75)
    iqr = q3 - q1
    upper = q3 + 1.5 * iqr
    normal = rtt[rtt <= upper]
    outliers = rtt[rtt > upper]
    ax.hist(normal, bins=40, color=COLORS[net], alpha=0.7, label="Normal")
    if len(outliers) > 0:
        ax.hist(outliers, bins=20, color="red", alpha=0.6, label="Outlier")
    ax.axvline(upper, color="black", linestyle="--", linewidth=1, label=f"Fence={upper:.0f}")
    ax.set_title(f"{net} {run}", fontsize=10)
    ax.legend(fontsize=7)
    ax.set_xlabel("RTT (ms)")

plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "outlier_detection.png"), dpi=150)
plt.close()
print("  → outlier_detection.png")

# ── 2. Autocorrelation Analysis ───────────────────────────────────────
print("\n" + "="*70)
print("2. RTT AUTOCORRELATION (are consecutive RTTs correlated?)")
print("="*70)

fig, axes = plt.subplots(2, 4, figsize=(18, 8))
fig.suptitle("RTT Autocorrelation (lag 1-30)", fontsize=14, fontweight="bold")

for i, (net, run) in enumerate([(n, r) for n in NET_ORDER for r in ["run1", "run2"]]):
    ax = axes[i % 2, i // 2]
    grp = steady_valid[(steady_valid["network"] == net) & (steady_valid["run"] == run)]
    rtt = grp["rtt_ms"].values
    max_lag = min(30, len(rtt) - 1)
    acf_vals = []
    for lag in range(1, max_lag + 1):
        corr = np.corrcoef(rtt[:-lag], rtt[lag:])[0, 1]
        acf_vals.append(corr)
    ax.bar(range(1, max_lag + 1), acf_vals, color=COLORS[net], alpha=0.7)
    # 95% confidence band
    ci = 1.96 / np.sqrt(len(rtt))
    ax.axhline(ci, color="gray", linestyle="--", linewidth=0.8)
    ax.axhline(-ci, color="gray", linestyle="--", linewidth=0.8)
    ax.axhline(0, color="black", linewidth=0.5)
    ax.set_title(f"{net} {run} (lag1={acf_vals[0]:.3f})", fontsize=10)
    ax.set_ylim(-0.3, 1.0)
    ax.set_xlabel("Lag")
    print(f"  {net:15s} {run}: lag1_autocorr={acf_vals[0]:.3f}  "
          f"lag2={acf_vals[1]:.3f}  lag5={acf_vals[4]:.3f}")

plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "autocorrelation.png"), dpi=150)
plt.close()
print("  → autocorrelation.png")

# ── 3. Kruskal-Wallis Test ────────────────────────────────────────────
print("\n" + "="*70)
print("3. KRUSKAL-WALLIS TEST (are RTT distributions different across networks?)")
print("="*70)

groups = [steady_valid[steady_valid["network"] == n]["rtt_ms"].values for n in NET_ORDER]
stat, p_val = stats.kruskal(*groups)
print(f"  H-statistic = {stat:.2f}")
print(f"  p-value     = {p_val:.2e}")
print(f"  Result: {'SIGNIFICANT — RTT distributions differ across networks' if p_val < 0.05 else 'Not significant'}")

# ── 4. Mann-Whitney U Pairwise Tests ─────────────────────────────────
print("\n" + "="*70)
print("4. MANN-WHITNEY U PAIRWISE TESTS (which networks differ?)")
print("="*70)

mw_rows = []
pairs = list(combinations(NET_ORDER, 2))
for n1, n2 in pairs:
    g1 = steady_valid[steady_valid["network"] == n1]["rtt_ms"]
    g2 = steady_valid[steady_valid["network"] == n2]["rtt_ms"]
    stat, p_val = stats.mannwhitneyu(g1, g2, alternative="two-sided")
    # Effect size (rank-biserial correlation)
    n_1, n_2 = len(g1), len(g2)
    effect = 1 - (2 * stat) / (n_1 * n_2)
    sig = "***" if p_val < 0.001 else "**" if p_val < 0.01 else "*" if p_val < 0.05 else "ns"
    mw_rows.append({
        "network_1": n1, "network_2": n2,
        "U_stat": stat, "p_value": p_val,
        "effect_size": round(effect, 3), "significance": sig
    })
    print(f"  {n1:15s} vs {n2:15s}: U={stat:.0f}  p={p_val:.2e}  "
          f"effect={effect:.3f}  {sig}")

mw_df = pd.DataFrame(mw_rows)
mw_df.to_csv(os.path.join(OUTPUT_DIR, "step4_mannwhitney.csv"), index=False)

# ── 5. Run-to-Run Repeatability ───────────────────────────────────────
print("\n" + "="*70)
print("5. RUN-TO-RUN REPEATABILITY (run1 vs run2 for same network)")
print("="*70)

fig, axes = plt.subplots(1, 4, figsize=(18, 5))
fig.suptitle("Run-to-Run RTT Comparison (run1 vs run2)", fontsize=14, fontweight="bold")

for i, net in enumerate(NET_ORDER):
    ax = axes[i]
    r1 = steady_valid[(steady_valid["network"] == net) & (steady_valid["run"] == "run1")]["rtt_ms"]
    r2 = steady_valid[(steady_valid["network"] == net) & (steady_valid["run"] == "run2")]["rtt_ms"]

    stat, p_val = stats.mannwhitneyu(r1, r2, alternative="two-sided")
    ks_stat, ks_p = stats.ks_2samp(r1, r2)

    # Overlapping histograms
    ax.hist(r1, bins=40, alpha=0.5, color=COLORS[net], label=f"run1 (med={r1.median():.0f})")
    ax.hist(r2, bins=40, alpha=0.5, color="gray", label=f"run2 (med={r2.median():.0f})")
    ax.set_title(f"{net}\nMW p={p_val:.2e} | KS p={ks_p:.2e}", fontsize=9)
    ax.legend(fontsize=7)
    ax.set_xlabel("RTT (ms)")

    verdict = "SIMILAR" if p_val > 0.05 else "DIFFERENT"
    print(f"  {net:15s}: MW p={p_val:.2e}  KS p={ks_p:.2e} → {verdict}")
    print(f"    run1: median={r1.median():.1f}  mean={r1.mean():.1f}  std={r1.std():.1f}")
    print(f"    run2: median={r2.median():.1f}  mean={r2.mean():.1f}  std={r2.std():.1f}")

plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "run_repeatability.png"), dpi=150)
plt.close()
print("  → run_repeatability.png")

# ── 6. 5G vs WiFi Statistical Test ────────────────────────────────────
print("\n" + "="*70)
print("6. 5G vs WiFi STATISTICAL TEST")
print("="*70)

g_5g = steady_valid[steady_valid["network_type"] == "5g"]["rtt_ms"]
g_wifi = steady_valid[steady_valid["network_type"] == "wifi"]["rtt_ms"]
stat, p_val = stats.mannwhitneyu(g_5g, g_wifi, alternative="two-sided")
effect = 1 - (2 * stat) / (len(g_5g) * len(g_wifi))
print(f"  5G:   n={len(g_5g)}  median={g_5g.median():.1f}  mean={g_5g.mean():.1f}")
print(f"  WiFi: n={len(g_wifi)}  median={g_wifi.median():.1f}  mean={g_wifi.mean():.1f}")
print(f"  Mann-Whitney U={stat:.0f}  p={p_val:.2e}  effect={effect:.3f}")
print(f"  Result: {'WiFi significantly faster than 5G' if p_val < 0.05 else 'No significant difference'}")

# ── Summary ───────────────────────────────────────────────────────────
print(f"\n✅ Step 4 complete. Files saved:")
for f in sorted(os.listdir(OUTPUT_DIR)):
    if f.startswith("step4") or f in ["outlier_detection.png", "autocorrelation.png", "run_repeatability.png"]:
        print(f"   📄 {f}")
print("\nProceed to Step 5 for final findings & report generation.")
