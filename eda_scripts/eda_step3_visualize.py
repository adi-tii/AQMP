#!/usr/bin/env python3
"""
EDA Step 3: Data Visualization
- RTT time-series per run (with loss markers)
- RTT distribution plots (box, violin, CDF)
- Queue depth comparison
- Loss rate bar charts
- Packet status timeline
- Upstream vs downstream loss
"""

import os
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

OUTPUT_DIR = os.environ.get("AQMP_EDA_OUTPUT", os.path.join(os.path.dirname(__file__), "..", "build", "eda"))
client_df = pd.read_pickle(os.path.join(OUTPUT_DIR, "client_data.pkl"))
echo_df = pd.read_pickle(os.path.join(OUTPUT_DIR, "echo_data.pkl"))

# Style setup
sns.set_theme(style="whitegrid", font_scale=1.1)
COLORS = {"airtel_5g": "#E63946", "jio_5g": "#457B9D",
          "college_wifi": "#2A9D8F", "home_wifi": "#E9C46A"}
NET_ORDER = ["airtel_5g", "jio_5g", "college_wifi", "home_wifi"]

steady = client_df[client_df["status"] != "WARMUP"].copy()
steady_valid = steady[steady["rtt_ms"] > 0].copy()

print("╔══════════════════════════════════════════════════════════════╗")
print("║  EDA Step 3: Data Visualization                             ║")
print("╚══════════════════════════════════════════════════════════════╝")

# ── 1. RTT Time-Series per Run ─────────────────────────────────────────
print("\n📊 1/7 RTT time-series per run...")
fig, axes = plt.subplots(4, 2, figsize=(18, 16), sharex=True)
fig.suptitle("RTT Over Time — All Runs", fontsize=16, fontweight="bold")

for i, (net, run) in enumerate([(n, r) for n in NET_ORDER for r in ["run1", "run2"]]):
    ax = axes[i // 2, i % 2]
    grp = steady[(steady["network"] == net) & (steady["run"] == run)]
    valid = grp[grp["rtt_ms"] > 0]
    lost = grp[grp["status"].isin(["LOST", "DISCONNECTED"])]

    ax.plot(valid["elapsed_ms"] / 1000, valid["rtt_ms"],
            linewidth=0.6, color=COLORS[net], alpha=0.8)
    if len(lost) > 0:
        ax.scatter(lost["elapsed_ms"] / 1000, [0] * len(lost),
                   color="red", marker="|", s=30, alpha=0.7, label="Lost/Disconn")
    ax.set_title(f"{net} — {run}", fontsize=11, fontweight="bold")
    ax.set_ylabel("RTT (ms)")
    ax.set_ylim(bottom=-20)
    if len(lost) > 0:
        ax.legend(loc="upper right", fontsize=8)

axes[-1, 0].set_xlabel("Elapsed Time (s)")
axes[-1, 1].set_xlabel("Elapsed Time (s)")
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "rtt_timeseries_all.png"), dpi=150)
plt.close()
print("  ✓ rtt_timeseries_all.png")

# ── 2. RTT Box Plots ──────────────────────────────────────────────────
print("📊 2/7 RTT box plots...")
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
fig.suptitle("RTT Distribution Comparison (STEADY, valid RTT)", fontsize=14, fontweight="bold")

# Per network+run
sns.boxplot(data=steady_valid, x="network", y="rtt_ms", hue="run",
            order=NET_ORDER, ax=ax1, palette="Set2", fliersize=2)
ax1.set_title("Per Network & Run")
ax1.set_ylabel("RTT (ms)")
ax1.set_xlabel("")
ax1.tick_params(axis="x", rotation=15)

# Per network type
sns.boxplot(data=steady_valid, x="network_type", y="rtt_ms",
            order=["5g", "wifi"], ax=ax2, palette="coolwarm", fliersize=2)
ax2.set_title("5G vs WiFi")
ax2.set_ylabel("RTT (ms)")
ax2.set_xlabel("")
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "rtt_boxplot_comparison.png"), dpi=150)
plt.close()
print("  ✓ rtt_boxplot_comparison.png")

# ── 3. RTT Violin Plots ───────────────────────────────────────────────
print("📊 3/7 RTT & queue depth violin plots...")
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
fig.suptitle("Distribution Density (STEADY, valid RTT)", fontsize=14, fontweight="bold")

sns.violinplot(data=steady_valid, x="network", y="rtt_ms",
               order=NET_ORDER, ax=ax1, palette=COLORS, inner="quartile", cut=0)
ax1.set_title("RTT Distribution")
ax1.set_ylabel("RTT (ms)")
ax1.set_xlabel("")
ax1.tick_params(axis="x", rotation=15)

sns.violinplot(data=steady_valid, x="network", y="queue_depth_ms",
               order=NET_ORDER, ax=ax2, palette=COLORS, inner="quartile", cut=0)
ax2.set_title("Queue Depth (Bufferbloat Proxy)")
ax2.set_ylabel("Queue Depth (ms)")
ax2.set_xlabel("")
ax2.tick_params(axis="x", rotation=15)
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "violin_rtt_queuedepth.png"), dpi=150)
plt.close()
print("  ✓ violin_rtt_queuedepth.png")

# ── 4. CDF Plots ──────────────────────────────────────────────────────
print("📊 4/7 CDF plots...")
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
fig.suptitle("Cumulative Distribution Functions", fontsize=14, fontweight="bold")

for net in NET_ORDER:
    data = steady_valid[steady_valid["network"] == net]["rtt_ms"].sort_values()
    cdf = np.arange(1, len(data) + 1) / len(data)
    ax1.plot(data, cdf, label=net, color=COLORS[net], linewidth=1.5)

ax1.set_xlabel("RTT (ms)")
ax1.set_ylabel("CDF")
ax1.set_title("RTT CDF by Network")
ax1.legend()
ax1.axhline(y=0.95, color="gray", linestyle="--", alpha=0.5, label="P95")
ax1.axhline(y=0.99, color="gray", linestyle=":", alpha=0.5, label="P99")

for net in NET_ORDER:
    data = steady_valid[steady_valid["network"] == net]["queue_depth_ms"].sort_values()
    cdf = np.arange(1, len(data) + 1) / len(data)
    ax2.plot(data, cdf, label=net, color=COLORS[net], linewidth=1.5)

ax2.set_xlabel("Queue Depth (ms)")
ax2.set_ylabel("CDF")
ax2.set_title("Queue Depth CDF by Network")
ax2.legend()
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "rtt_cdf_comparison.png"), dpi=150)
plt.close()
print("  ✓ rtt_cdf_comparison.png")

# ── 5. Loss Rate Bar Chart ────────────────────────────────────────────
print("📊 5/7 Loss rate bar chart...")
loss_data = []
for (net, run), grp in steady.groupby(["network", "run"]):
    total = len(grp)
    lost = len(grp[grp["status"] == "LOST"])
    disc = len(grp[grp["status"] == "DISCONNECTED"])
    loss_data.append({"network": net, "run": run,
                      "Lost %": 100 * lost / total,
                      "Disconnected %": 100 * disc / total})

loss_df = pd.DataFrame(loss_data)

fig, ax = plt.subplots(figsize=(10, 5))
x = np.arange(len(NET_ORDER))
w = 0.35
for i, run in enumerate(["run1", "run2"]):
    subset = loss_df[loss_df["run"] == run].set_index("network").loc[NET_ORDER]
    bars = ax.bar(x + i * w, subset["Lost %"], w * 0.5, label=f"{run} Lost",
                  color=[COLORS[n] for n in NET_ORDER], alpha=0.7 + i * 0.3)
    ax.bar(x + i * w, subset["Disconnected %"], w * 0.5,
           bottom=subset["Lost %"], label=f"{run} Disconn",
           color=[COLORS[n] for n in NET_ORDER], alpha=0.3 + i * 0.2,
           hatch="///")

ax.set_ylabel("Failure Rate (%)")
ax.set_title("Packet Loss & Disconnection Rate by Network", fontweight="bold")
ax.set_xticks(x + w / 2)
ax.set_xticklabels(NET_ORDER)
ax.legend(fontsize=8, ncol=2)
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "loss_analysis.png"), dpi=150)
plt.close()
print("  ✓ loss_analysis.png")

# ── 6. Packet Status Timeline ─────────────────────────────────────────
print("📊 6/7 Packet status timeline...")
status_colors = {"STEADY": "#2A9D8F", "LOST": "#E63946",
                 "DISCONNECTED": "#264653", "WARMUP": "#F4A261",
                 "INCOMPLETE": "#E76F51"}

fig, axes = plt.subplots(8, 1, figsize=(16, 10), sharex=True)
fig.suptitle("Packet Status Timeline", fontsize=14, fontweight="bold")

for i, (net, run) in enumerate([(n, r) for n in NET_ORDER for r in ["run1", "run2"]]):
    ax = axes[i]
    grp = client_df[(client_df["network"] == net) & (client_df["run"] == run)]
    for status, color in status_colors.items():
        mask = grp["status"] == status
        if mask.any():
            ax.scatter(grp.loc[mask, "elapsed_ms"] / 1000, [1] * mask.sum(),
                       c=color, s=3, marker="|", label=status)
    ax.set_yticks([])
    ax.set_ylabel(f"{net}\n{run}", fontsize=8, rotation=0, ha="right", va="center")
    if i == 0:
        ax.legend(loc="upper right", fontsize=7, ncol=5, markerscale=3)

axes[-1].set_xlabel("Elapsed Time (s)")
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "status_timeline.png"), dpi=150)
plt.close()
print("  ✓ status_timeline.png")

# ── 7. Upstream vs Downstream Loss ─────────────────────────────────────
print("📊 7/7 Upstream vs downstream loss...")
asym_data = []
for (net, run), cgrp in client_df.groupby(["network", "run"]):
    egrp = echo_df[(echo_df["network"] == net) & (echo_df["run"] == run)]
    client_seqs = set(cgrp["seq"])
    echo_seqs = set(egrp["seq"])
    lost_at_client = set(cgrp[cgrp["status"].isin(["LOST", "DISCONNECTED"])]["seq"])
    up = len(client_seqs - echo_seqs)
    down = len(echo_seqs & lost_at_client)
    asym_data.append({"network": net, "run": run, "Upstream": up, "Downstream": down})

asym_df = pd.DataFrame(asym_data)

fig, ax = plt.subplots(figsize=(10, 5))
labels = [f"{r['network']}\n{r['run']}" for _, r in asym_df.iterrows()]
x = np.arange(len(labels))
ax.bar(x, asym_df["Upstream"], 0.4, label="Upstream (client→server)", color="#457B9D")
ax.bar(x, -asym_df["Downstream"], 0.4, label="Downstream (server→client)", color="#E63946")
ax.set_ylabel("Packet Count")
ax.set_title("Asymmetric Loss: Upstream vs Downstream", fontweight="bold")
ax.set_xticks(x)
ax.set_xticklabels(labels, fontsize=8)
ax.axhline(0, color="black", linewidth=0.5)
ax.legend()
plt.tight_layout()
plt.savefig(os.path.join(OUTPUT_DIR, "upstream_vs_downstream_loss.png"), dpi=150)
plt.close()
print("  ✓ upstream_vs_downstream_loss.png")

# ── Summary ────────────────────────────────────────────────────────────
files = [f for f in os.listdir(OUTPUT_DIR) if f.endswith(".png")]
print(f"\n✅ Step 3 complete. Generated {len(files)} plots in eda_output/:")
for f in sorted(files):
    print(f"   📈 {f}")
print("\nProceed to Step 4 for outlier handling & statistical tests.")
