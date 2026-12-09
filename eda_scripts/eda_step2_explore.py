#!/usr/bin/env python3
"""
EDA Step 2: Explore Data Characteristics & Descriptive Statistics
- Separate WARMUP vs STEADY data
- Compute per-run RTT stats (mean, median, percentiles, IQR, std)
- Compute loss rates, disconnection events, queue depth stats
- Compute jitter (consecutive RTT differences)
- Generate summary statistics tables
"""

import os
import pandas as pd
import numpy as np

OUTPUT_DIR = os.environ.get("AQMP_EDA_OUTPUT", os.path.join(os.path.dirname(__file__), "..", "build", "eda"))

# ── Load pickled data from Step 1 ──────────────────────────────────────
print("╔══════════════════════════════════════════════════════════════╗")
print("║  EDA Step 2: Explore Data Characteristics                   ║")
print("╚══════════════════════════════════════════════════════════════╝")

client_df = pd.read_pickle(os.path.join(OUTPUT_DIR, "client_data.pkl"))
echo_df = pd.read_pickle(os.path.join(OUTPUT_DIR, "echo_data.pkl"))

# ── Filter to STEADY only ──────────────────────────────────────────────
steady_df = client_df[client_df["status"] == "STEADY"].copy()
# Valid RTT = only packets that got a response (rtt_ms > 0)
steady_valid = steady_df[steady_df["rtt_ms"] > 0].copy()

print(f"\n📊 Total rows: {len(client_df)} | STEADY rows: {len(steady_df)} | "
      f"STEADY with valid RTT: {len(steady_valid)}")

# ── 1. Per-Run Descriptive Statistics ──────────────────────────────────
print("\n" + "="*80)
print("PER-RUN DESCRIPTIVE STATISTICS (STEADY packets with valid RTT only)")
print("="*80)

stats_rows = []
for (net, run), grp in steady_valid.groupby(["network", "run"]):
    rtt = grp["rtt_ms"]
    qd = grp["queue_depth_ms"]

    # Jitter: absolute difference between consecutive RTTs
    jitter = rtt.diff().abs().dropna()

    row = {
        "network": net,
        "run": run,
        "n_steady_valid": len(grp),
        # RTT statistics
        "rtt_mean": round(rtt.mean(), 1),
        "rtt_median": round(rtt.median(), 1),
        "rtt_std": round(rtt.std(), 1),
        "rtt_min": round(rtt.min(), 1),
        "rtt_max": round(rtt.max(), 1),
        "rtt_p5": round(rtt.quantile(0.05), 1),
        "rtt_p25": round(rtt.quantile(0.25), 1),
        "rtt_p75": round(rtt.quantile(0.75), 1),
        "rtt_p95": round(rtt.quantile(0.95), 1),
        "rtt_p99": round(rtt.quantile(0.99), 1),
        "rtt_iqr": round(rtt.quantile(0.75) - rtt.quantile(0.25), 1),
        # Min RTT (converged)
        "min_rtt_final": round(grp["min_rtt_ms"].iloc[-1], 1),
        # Queue depth (bufferbloat proxy)
        "qd_mean": round(qd.mean(), 1),
        "qd_median": round(qd.median(), 1),
        "qd_p95": round(qd.quantile(0.95), 1),
        "qd_max": round(qd.max(), 1),
        # Jitter
        "jitter_mean": round(jitter.mean(), 1),
        "jitter_median": round(jitter.median(), 1),
        "jitter_p95": round(jitter.quantile(0.95), 1),
    }
    stats_rows.append(row)

stats_df = pd.DataFrame(stats_rows)

# Print formatted
for _, r in stats_df.iterrows():
    print(f"\n┌─ {r['network']} / {r['run']} ({r['n_steady_valid']} valid STEADY packets)")
    print(f"│  RTT:   mean={r['rtt_mean']}  median={r['rtt_median']}  "
          f"std={r['rtt_std']}  min={r['rtt_min']}  max={r['rtt_max']}")
    print(f"│  Pctl:  P5={r['rtt_p5']}  P25={r['rtt_p25']}  P75={r['rtt_p75']}  "
          f"P95={r['rtt_p95']}  P99={r['rtt_p99']}  IQR={r['rtt_iqr']}")
    print(f"│  MinRTT: {r['min_rtt_final']}ms (converged)")
    print(f"│  Queue:  mean={r['qd_mean']}  median={r['qd_median']}  "
          f"P95={r['qd_p95']}  max={r['qd_max']}")
    print(f"│  Jitter: mean={r['jitter_mean']}  median={r['jitter_median']}  "
          f"P95={r['jitter_p95']}")
    print(f"└─")

stats_df.to_csv(os.path.join(OUTPUT_DIR, "step2_per_run_stats.csv"), index=False)
print(f"\n→ Saved to eda_output/step2_per_run_stats.csv")

# ── 2. Loss & Disconnection Analysis ──────────────────────────────────
print("\n" + "="*80)
print("LOSS & DISCONNECTION ANALYSIS (all probes, excluding WARMUP)")
print("="*80)

non_warmup = client_df[client_df["status"] != "WARMUP"].copy()
loss_rows = []

for (net, run), grp in non_warmup.groupby(["network", "run"]):
    total = len(grp)
    lost = len(grp[grp["status"] == "LOST"])
    disconn = len(grp[grp["status"] == "DISCONNECTED"])
    incomplete = len(grp[grp["status"] == "INCOMPLETE"])

    # Disconnection episodes: consecutive runs of DISCONNECTED
    disc_episodes = 0
    disc_durations = []
    is_disc = (grp["status"] == "DISCONNECTED").values
    in_episode = False
    ep_start = 0
    elapsed = grp["elapsed_ms"].values

    for i in range(len(is_disc)):
        if is_disc[i] and not in_episode:
            in_episode = True
            ep_start = i
        elif not is_disc[i] and in_episode:
            in_episode = False
            disc_episodes += 1
            dur = elapsed[i] - elapsed[ep_start]
            disc_durations.append(dur)
    if in_episode:
        disc_episodes += 1
        disc_durations.append(elapsed[-1] - elapsed[ep_start])

    # Loss bursts: consecutive runs of LOST
    is_lost = (grp["status"].isin(["LOST", "DISCONNECTED"])).values
    burst_lengths = []
    bl = 0
    for v in is_lost:
        if v:
            bl += 1
        else:
            if bl > 0:
                burst_lengths.append(bl)
            bl = 0
    if bl > 0:
        burst_lengths.append(bl)

    row = {
        "network": net,
        "run": run,
        "total_probes": total,
        "lost": lost,
        "disconnected": disconn,
        "incomplete": incomplete,
        "loss_pct": round(100 * lost / total, 2),
        "disc_pct": round(100 * disconn / total, 2),
        "total_failure_pct": round(100 * (lost + disconn + incomplete) / total, 2),
        "disc_episodes": disc_episodes,
        "disc_avg_dur_ms": round(np.mean(disc_durations), 0) if disc_durations else 0,
        "disc_max_dur_ms": round(max(disc_durations), 0) if disc_durations else 0,
        "n_loss_bursts": len(burst_lengths),
        "max_burst_len": max(burst_lengths) if burst_lengths else 0,
        "avg_burst_len": round(np.mean(burst_lengths), 1) if burst_lengths else 0,
    }
    loss_rows.append(row)

loss_df = pd.DataFrame(loss_rows)

for _, r in loss_df.iterrows():
    print(f"\n┌─ {r['network']} / {r['run']} ({r['total_probes']} probes)")
    print(f"│  Lost: {r['lost']} ({r['loss_pct']}%)  "
          f"Disconnected: {r['disconnected']} ({r['disc_pct']}%)  "
          f"Total failure: {r['total_failure_pct']}%")
    print(f"│  Disconnect episodes: {r['disc_episodes']}  "
          f"avg_dur={r['disc_avg_dur_ms']}ms  max_dur={r['disc_max_dur_ms']}ms")
    print(f"│  Loss bursts: {r['n_loss_bursts']}  "
          f"max_len={r['max_burst_len']}  avg_len={r['avg_burst_len']}")
    print(f"└─")

loss_df.to_csv(os.path.join(OUTPUT_DIR, "step2_loss_analysis.csv"), index=False)
print(f"\n→ Saved to eda_output/step2_loss_analysis.csv")

# ── 3. Upstream vs Downstream Loss ────────────────────────────────────
print("\n" + "="*80)
print("UPSTREAM vs DOWNSTREAM LOSS (client→server vs server→client)")
print("="*80)

asym_rows = []
for (net, run), cgrp in client_df.groupby(["network", "run"]):
    egrp = echo_df[(echo_df["network"] == net) & (echo_df["run"] == run)]
    client_seqs = set(cgrp["seq"])
    echo_seqs = set(egrp["seq"])

    lost_client = set(cgrp[cgrp["status"].isin(["LOST", "DISCONNECTED"])]["seq"])
    upstream_lost = client_seqs - echo_seqs  # never reached server
    downstream_lost = echo_seqs & lost_client  # reached server but client says lost

    total_lost = len(lost_client)
    row = {
        "network": net,
        "run": run,
        "total_lost_at_client": total_lost,
        "upstream_lost": len(upstream_lost),
        "downstream_lost": len(downstream_lost),
        "upstream_pct": round(100 * len(upstream_lost) / max(total_lost, 1), 1),
        "downstream_pct": round(100 * len(downstream_lost) / max(total_lost, 1), 1),
        "asymmetry": "UPSTREAM" if len(upstream_lost) > len(downstream_lost) else
                     "DOWNSTREAM" if len(downstream_lost) > len(upstream_lost) else "BALANCED",
    }
    asym_rows.append(row)

asym_df = pd.DataFrame(asym_rows)
for _, r in asym_df.iterrows():
    arrow = "↑" if r["asymmetry"] == "UPSTREAM" else "↓" if r["asymmetry"] == "DOWNSTREAM" else "="
    print(f"  {r['network']:15s} {r['run']}: total_lost={r['total_lost_at_client']:3d} | "
          f"upstream={r['upstream_lost']:2d} ({r['upstream_pct']:5.1f}%) | "
          f"downstream={r['downstream_lost']:2d} ({r['downstream_pct']:5.1f}%) | "
          f"{arrow} {r['asymmetry']}")

asym_df.to_csv(os.path.join(OUTPUT_DIR, "step2_asymmetric_loss.csv"), index=False)
print(f"\n→ Saved to eda_output/step2_asymmetric_loss.csv")

# ── 4. Cross-Network Comparison Table ─────────────────────────────────
print("\n" + "="*80)
print("CROSS-NETWORK COMPARISON (aggregated across runs)")
print("="*80)

comparison_rows = []
for net, grp in steady_valid.groupby("network"):
    rtt = grp["rtt_ms"]
    qd = grp["queue_depth_ms"]
    all_probes = non_warmup[non_warmup["network"] == net]
    total = len(all_probes)
    failures = len(all_probes[all_probes["status"].isin(["LOST", "DISCONNECTED", "INCOMPLETE"])])

    comparison_rows.append({
        "network": net,
        "n_valid": len(grp),
        "median_rtt": round(rtt.median(), 1),
        "p95_rtt": round(rtt.quantile(0.95), 1),
        "p99_rtt": round(rtt.quantile(0.99), 1),
        "min_rtt": round(rtt.min(), 1),
        "max_rtt": round(rtt.max(), 1),
        "failure_pct": round(100 * failures / total, 2),
        "qd_median": round(qd.median(), 1),
        "qd_p95": round(qd.quantile(0.95), 1),
        "jitter_median": round(grp["rtt_ms"].diff().abs().median(), 1),
    })

comp_df = pd.DataFrame(comparison_rows)
print(comp_df.to_string(index=False))
comp_df.to_csv(os.path.join(OUTPUT_DIR, "step2_comparison_table.csv"), index=False)
print(f"\n→ Saved to eda_output/step2_comparison_table.csv")

# ── 5. 5G vs WiFi grouped comparison ─────────────────────────────────
print("\n" + "="*80)
print("5G vs WiFi GROUPED COMPARISON")
print("="*80)

for ntype, grp in steady_valid.groupby("network_type"):
    rtt = grp["rtt_ms"]
    qd = grp["queue_depth_ms"]
    all_p = non_warmup[non_warmup["network_type"] == ntype]
    failures = len(all_p[all_p["status"].isin(["LOST", "DISCONNECTED", "INCOMPLETE"])])
    print(f"\n  {ntype.upper():5s}: n={len(grp)} | "
          f"median_rtt={rtt.median():.1f} | p95={rtt.quantile(0.95):.1f} | "
          f"p99={rtt.quantile(0.99):.1f} | failure={100*failures/len(all_p):.2f}% | "
          f"qd_median={qd.median():.1f} | qd_p95={qd.quantile(0.95):.1f}")

print(f"\n\n✅ Step 2 complete. All stats saved to eda_output/. Proceed to Step 3 for visualizations.")
