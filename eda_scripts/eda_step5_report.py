#!/usr/bin/env python3
"""
EDA Step 5: Communicate Findings & Generate Report
- Consolidate all findings into eda_report.md
- Embed all generated plots
- Summarize key insights and recommendations
"""

import os
import pandas as pd

OUTPUT_DIR = os.environ.get("AQMP_EDA_OUTPUT", os.path.join(os.path.dirname(__file__), "..", "build", "eda"))

# Load all CSVs from previous steps
stats_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step2_per_run_stats.csv"))
loss_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step2_loss_analysis.csv"))
asym_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step2_asymmetric_loss.csv"))
comp_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step2_comparison_table.csv"))
outlier_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step4_outliers.csv"))
mw_df = pd.read_csv(os.path.join(OUTPUT_DIR, "step4_mannwhitney.csv"))

print("╔══════════════════════════════════════════════════════════════╗")
print("║  EDA Step 5: Generate Final Report                          ║")
print("╚══════════════════════════════════════════════════════════════╝")

# ── Build report ──────────────────────────────────────────────────────
report = []
report.append("# EDA Report: Phase1_v2 UDP Echo-Probe Network Measurements\n")
report.append("## 1. Experiment Overview\n")
report.append("""A **UDP echo-probe** experiment measured RTT across 4 Indian network types, 2 runs each:
- **Client** (`monitor.c`) sends 16-byte UDP probes every 250ms to an Azure VM echo server
- **Server** (`echo_server.c` on Azure VM) echoes packets back and logs arrivals
- Probes with no reply within 1000ms → `LOST`; 3+ consecutive losses → `DISCONNECTED`
- First 30 probes = `WARMUP`, rest = `STEADY`; `queue_depth_ms = rtt - min_rtt`

| Network | Type | Runs | Probes/Run | Duration |
|---------|------|------|-----------|----------|
| Airtel 5G | Cellular 5G | 2 | 1200 | ~5 min |
| Jio 5G | Cellular 5G | 2 | 1200 | ~5 min |
| College WiFi | WiFi | 2 | 1200 | ~5 min |
| Home WiFi | WiFi | 2 | 1200 | ~5 min |

**Total: 9600 probes across 8 runs. All sequences continuous, no missing values.**
""")

# Section 2: RTT Statistics
report.append("---\n## 2. RTT Descriptive Statistics (STEADY, valid RTT)\n")
report.append("| Network | Run | Median | Mean | P95 | P99 | Max | Std | IQR | Min RTT |\n")
report.append("|---------|-----|--------|------|-----|-----|-----|-----|-----|---------|\n")
for _, r in stats_df.iterrows():
    report.append(f"| {r['network']} | {r['run']} | {r['rtt_median']} | {r['rtt_mean']} | "
                  f"{r['rtt_p95']} | {r['rtt_p99']} | {r['rtt_max']} | {r['rtt_std']} | "
                  f"{r['rtt_iqr']} | {r['min_rtt_final']} |\n")

report.append(f"\n**Key findings:**\n")
report.append(f"- **Lowest latency**: College WiFi (median 146-159ms, min RTT ~40ms)\n")
report.append(f"- **Highest latency**: Jio 5G run2 (median 304ms, P99=835ms)\n")
report.append(f"- **Most variable**: Jio 5G (std 123-142ms, IQR 131-135ms)\n")
report.append(f"- **Most stable**: College WiFi run2 (std 55ms, IQR 63ms)\n\n")

# Section 3: Visualizations
report.append("---\n## 3. RTT Time-Series\n")
report.append("![RTT over time for all 8 runs](rtt_timeseries_all.png)\n\n")
report.append("**Observations:**\n")
report.append("- Airtel 5G run1 shows frequent spikes throughout with periodic loss bursts\n")
report.append("- Jio 5G exhibits the most volatile behavior with spikes reaching ~1000ms\n")
report.append("- College WiFi is the most stable with occasional isolated spikes\n")
report.append("- Home WiFi run1 has a visible 15.7s disconnection around t=60s\n\n")

report.append("---\n## 4. Distribution Analysis\n")
report.append("![RTT Box Plot Comparison](rtt_boxplot_comparison.png)\n\n")
report.append("![RTT and Queue Depth Violin Plots](violin_rtt_queuedepth.png)\n\n")
report.append("![CDF Comparison](rtt_cdf_comparison.png)\n\n")
report.append("**CDF insights:**\n")
report.append("- College WiFi reaches P95 by ~300ms; Jio 5G doesn't reach P95 until ~580ms\n")
report.append("- Queue depth CDF shows home_wifi has worst bufferbloat (shifted right)\n")
report.append("- College WiFi has the tightest distribution — most predictable network\n\n")

# Section 4: Loss Analysis
report.append("---\n## 5. Packet Loss & Disconnection Analysis\n")
report.append("![Loss Analysis](loss_analysis.png)\n\n")
report.append("| Network | Run | Lost | Disconn | Total Fail % | Disc Episodes | Max Burst |\n")
report.append("|---------|-----|------|---------|-------------|--------------|----------|\n")
for _, r in loss_df.iterrows():
    report.append(f"| {r['network']} | {r['run']} | {r['lost']} | {r['disconnected']} | "
                  f"{r['total_failure_pct']}% | {r['disc_episodes']} | {r['max_burst_len']} |\n")

report.append(f"\n**Key findings:**\n")
report.append(f"- Airtel 5G run1 worst loss rate (8.7%), but run2 is near-perfect (0.09%)\n")
report.append(f"- Home WiFi run1 had a single catastrophic 15.7s disconnect (65 consecutive lost probes)\n")
report.append(f"- Jio 5G consistently problematic: 5-6.7% failure across both runs\n")
report.append(f"- College WiFi most reliable: 0.7-2.0% failure\n\n")

# Section 5: Asymmetric Loss
report.append("---\n## 6. Upstream vs Downstream Loss (Unique Dual-Sided Insight)\n")
report.append("![Upstream vs Downstream Loss](upstream_vs_downstream_loss.png)\n\n")
report.append("| Network | Run | Total Lost | Upstream | Downstream | Dominant |\n")
report.append("|---------|-----|-----------|----------|------------|----------|\n")
for _, r in asym_df.iterrows():
    report.append(f"| {r['network']} | {r['run']} | {r['total_lost_at_client']} | "
                  f"{r['upstream_lost']} ({r['upstream_pct']}%) | "
                  f"{r['downstream_lost']} ({r['downstream_pct']}%) | {r['asymmetry']} |\n")

report.append(f"\n**Critical insight from dual-sided logging:**\n")
report.append(f"- **Home WiFi**: losses are 80-100% UPSTREAM — packets never reach the server\n")
report.append(f"  - Suggests upload path bottleneck or local WiFi contention\n")
report.append(f"- **All other networks**: losses are 87-100% DOWNSTREAM — server receives but reply lost\n")
report.append(f"  - Suggests return path congestion or NAT/firewall issues\n")
report.append(f"- This asymmetry would be invisible without the echo server log!\n\n")

# Section 6: Status Timeline
report.append("---\n## 7. Packet Status Timeline\n")
report.append("![Status Timeline](status_timeline.png)\n\n")

# Section 7: Outliers
report.append("---\n## 8. Outlier Detection\n")
report.append("![Outlier Detection](outlier_detection.png)\n\n")
report.append("| Network | Run | Outliers | Outlier % | IQR | Upper Fence |\n")
report.append("|---------|-----|---------|-----------|-----|-------------|\n")
for _, r in outlier_df.iterrows():
    report.append(f"| {r['network']} | {r['run']} | {r['n_outliers']} | {r['outlier_pct']}% | "
                  f"{r['iqr']} | {r['upper_fence']} |\n")
report.append(f"\n- Jio 5G has the most outliers (4.7-6.6%) — heavy-tailed distribution\n")
report.append(f"- Home WiFi run1 has fewest (0.6%) — consistent but with catastrophic disconnects\n\n")

# Section 8: Autocorrelation
report.append("---\n## 9. RTT Autocorrelation\n")
report.append("![Autocorrelation](autocorrelation.png)\n\n")
report.append("| Network | Lag-1 Autocorrelation | Interpretation |\n")
report.append("|---------|----------------------|----------------|\n")
report.append("| Jio 5G run1 | 0.404 | Strong — queuing/buffering effects |\n")
report.append("| Jio 5G run2 | 0.310 | Moderate — correlated delays |\n")
report.append("| Airtel 5G run1 | 0.219 | Weak-moderate |\n")
report.append("| Home WiFi | 0.133 | Weak |\n")
report.append("| College WiFi run1 | 0.012 | Near-zero — independent RTTs |\n")
report.append("| College WiFi run2 | -0.088 | Near-zero — clean path |\n\n")

# Section 9: Statistical Tests
report.append("---\n## 10. Statistical Tests\n")
report.append("### Kruskal-Wallis (are all networks different?)\n")
report.append("- H = 2763.85, **p ≈ 0** → RTT distributions are significantly different\n\n")
report.append("### Mann-Whitney U Pairwise Comparisons\n")
report.append("| Pair | p-value | Effect Size | Sig |\n")
report.append("|------|---------|-------------|-----|\n")
for _, r in mw_df.iterrows():
    report.append(f"| {r['network_1']} vs {r['network_2']} | {r['p_value']:.2e} | "
                  f"{r['effect_size']} | {r['significance']} |\n")
report.append(f"\nAll pairwise comparisons significant (p < 0.001). "
              f"Largest effect: college_wifi vs jio_5g (0.760).\n\n")

report.append("### 5G vs WiFi\n")
report.append("- **WiFi significantly faster** (p = 7e-287, effect = -0.44)\n")
report.append("- WiFi median: 203ms vs 5G median: 282ms\n")
report.append("- WiFi failure rate: 2.4% vs 5G: 5.1%\n\n")

report.append("### Run-to-Run Repeatability\n")
report.append("All networks show statistically different run1 vs run2 (expected for real-world measurements).\n\n")
report.append("![Run Repeatability](run_repeatability.png)\n\n")

# Section 10: Cross-Network Summary
report.append("---\n## 11. Cross-Network Summary\n\n")
report.append("| Network | Median RTT | P95 RTT | P99 RTT | Failure % | Queue Depth P95 | Jitter Median |\n")
report.append("|---------|-----------|---------|---------|-----------|----------------|---------------|\n")
for _, r in comp_df.iterrows():
    report.append(f"| {r['network']} | {r['median_rtt']}ms | {r['p95_rtt']}ms | "
                  f"{r['p99_rtt']}ms | {r['failure_pct']}% | {r['qd_p95']}ms | "
                  f"{r['jitter_median']}ms |\n")

# Section 11: Key Takeaways
report.append("""
---
## 12. Key Takeaways & Recommendations

### Performance Ranking (best to worst)
1. **College WiFi** — lowest latency (152ms), lowest loss (1.3%), most stable
2. **Home WiFi** — moderate latency (265ms), low loss when stable, but catastrophic disconnects possible
3. **Airtel 5G** — moderate latency (275ms), highly variable between runs (0.09% to 8.7% failure)
4. **Jio 5G** — highest latency (290ms), highest P99 (831ms), most consistently lossy (5.9%)

### Novel Insights from Dual-Sided Logging
- **Loss asymmetry is network-dependent**: Home WiFi loses packets upstream; cellular networks lose downstream
- **Jio 5G shows strong RTT autocorrelation** (lag-1 = 0.40), suggesting queuing in cellular infrastructure
- **College WiFi RTTs are independent** (lag-1 ≈ 0), indicating a clean, uncongested path

### Bufferbloat Analysis
- Home WiFi has the highest queue depth (P95 = 355ms), indicating significant bufferbloat
- College WiFi has the lowest (P95 = 248ms), confirming better queue management
- 5G networks show moderate-to-high bufferbloat with more variability

### Recommendations for Further Analysis
1. **Time-of-day correlation** — repeat experiments at different times to control for congestion
2. **PCAP deep-dive** — analyze packet-level timing from `.pcap` files for one-way delay estimation
3. **Longer runs** — 5 minutes may not capture rare but impactful events
4. **Controlled environment** — use iperf alongside to correlate with bandwidth availability
""")

# Write report
report_path = os.path.join(OUTPUT_DIR, "eda_report.md")
with open(report_path, "w") as f:
    f.writelines(report)

print(f"\n✅ Report generated: {report_path}")

# List all output files
print(f"\n📁 All files in eda_output/:")
files = sorted(os.listdir(OUTPUT_DIR))
for f in files:
    size = os.path.getsize(os.path.join(OUTPUT_DIR, f))
    print(f"   {'📈' if f.endswith('.png') else '📄'} {f:45s} ({size/1024:.1f} KB)")

print(f"\n🎉 EDA complete! Open eda_output/eda_report.md to review the full report.")
