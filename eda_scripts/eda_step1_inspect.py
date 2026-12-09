#!/usr/bin/env python3
"""
EDA Step 1: Import & Inspect Data
- Load all 8 runs (4 networks × 2 runs)
- Inspect schema, shape, dtypes
- Check for missing values, duplicates
- Print summary of each run
"""

import os
import pandas as pd
import numpy as np

# ── Config ──────────────────────────────────────────────────────────────
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "phase1_v2")
OUTPUT_DIR = os.environ.get("AQMP_EDA_OUTPUT", os.path.join(os.path.dirname(__file__), "..", "build", "eda"))
os.makedirs(OUTPUT_DIR, exist_ok=True)

RUNS = [
    ("airtel_5g",    "run1"), ("airtel_5g",    "run2"),
    ("jio_5g",       "run1"), ("jio_5g",       "run2"),
    ("college_wifi", "run1"), ("college_wifi", "run2"),
    ("home_wifi",    "run1"), ("home_wifi",    "run2"),
]

# ── 1. Load all data.csv files ──────────────────────────────────────────
def load_all_runs():
    """Load all data.csv files into a single DataFrame with network/run labels."""
    frames = []
    for network, run in RUNS:
        path = os.path.join(DATA_DIR, f"{network}_{run}", "data.csv")
        if not os.path.exists(path):
            print(f"  ⚠ MISSING: {path}")
            continue
        df = pd.read_csv(path)
        df["network"] = network
        df["run"] = run
        df["network_type"] = "5g" if "5g" in network else "wifi"
        frames.append(df)
        print(f"  ✓ Loaded {network}_{run}: {len(df)} rows")

    combined = pd.concat(frames, ignore_index=True)
    # Convert wall_time to datetime
    combined["datetime"] = pd.to_datetime(combined["wall_time"], unit="s")
    return combined

# ── 2. Load all echo_server.log files ───────────────────────────────────
def load_all_echo_logs():
    """Load echo_server.log files, skipping header lines."""
    frames = []
    for network, run in RUNS:
        path = os.path.join(DATA_DIR, f"{network}_{run}", "echo_server.log")
        if not os.path.exists(path):
            print(f"  ⚠ MISSING echo log: {path}")
            continue
        # Skip non-CSV header lines
        lines = open(path).readlines()
        header_idx = None
        for i, line in enumerate(lines):
            if line.startswith("wall_time,"):
                header_idx = i
                break
        if header_idx is None:
            print(f"  ⚠ No CSV header in: {path}")
            continue
        df = pd.read_csv(path, skiprows=header_idx)
        df["network"] = network
        df["run"] = run
        frames.append(df)
        print(f"  ✓ Echo log {network}_{run}: {len(df)} rows")

    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

# ── 3. Inspection functions ─────────────────────────────────────────────
def inspect_data(df):
    """Print comprehensive data inspection."""
    print("\n" + "="*70)
    print("DATA INSPECTION")
    print("="*70)

    # Shape & dtypes
    print(f"\n📊 Shape: {df.shape[0]} rows × {df.shape[1]} columns")
    print(f"\n📋 Columns & Types:")
    for col in df.columns:
        print(f"   {col:20s} → {str(df[col].dtype):10s}  (nunique={df[col].nunique()})")

    # First few rows
    print(f"\n🔍 First 5 rows:")
    print(df.head().to_string(index=False))

    # Missing values
    print(f"\n❓ Missing values per column:")
    missing = df.isnull().sum()
    for col, count in missing.items():
        if count > 0:
            print(f"   {col}: {count} ({100*count/len(df):.2f}%)")
    if missing.sum() == 0:
        print("   None — all columns fully populated ✓")

    # Per-run summary
    print(f"\n📈 Per-Run Summary:")
    print("-"*70)
    summary_rows = []
    for (net, run), grp in df.groupby(["network", "run"]):
        steady = grp[grp["status"] == "STEADY"]
        valid_rtt = steady[steady["rtt_ms"] > 0]["rtt_ms"]
        row = {
            "network": net,
            "run": run,
            "total_rows": len(grp),
            "seq_range": f"{grp['seq'].min()}-{grp['seq'].max()}",
            "duration_s": f"{grp['elapsed_ms'].max()/1000:.1f}",
            "statuses": dict(grp["status"].value_counts()),
            "dup_seqs": grp["seq"].duplicated().sum(),
            "median_rtt": f"{valid_rtt.median():.1f}" if len(valid_rtt) > 0 else "N/A",
        }
        summary_rows.append(row)
        print(f"  {net:15s} {run}: {row['total_rows']} rows | "
              f"seq {row['seq_range']} | {row['duration_s']}s | "
              f"dup_seqs={row['dup_seqs']} | median_rtt={row['median_rtt']}ms")
        # Status breakdown
        for status, count in sorted(grp["status"].value_counts().items()):
            pct = 100 * count / len(grp)
            print(f"      {status:15s}: {count:5d} ({pct:5.1f}%)")

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv(os.path.join(OUTPUT_DIR, "step1_run_summary.csv"), index=False)
    print(f"\n  → Saved run summary to eda_output/step1_run_summary.csv")

    # Check seq continuity
    print(f"\n🔢 Sequence Continuity Check:")
    for (net, run), grp in df.groupby(["network", "run"]):
        seqs = sorted(grp["seq"].values)
        expected = list(range(seqs[0], seqs[-1]+1))
        missing_seqs = set(expected) - set(seqs)
        if missing_seqs:
            print(f"  ⚠ {net}_{run}: missing seq numbers: {sorted(missing_seqs)}")
        else:
            print(f"  ✓ {net}_{run}: seq {seqs[0]}-{seqs[-1]} continuous")

def inspect_echo_logs(echo_df, client_df):
    """Inspect echo server logs and compare with client data."""
    print("\n" + "="*70)
    print("ECHO SERVER LOG INSPECTION")
    print("="*70)

    if echo_df.empty:
        print("  No echo log data loaded.")
        return

    print(f"\n📊 Shape: {echo_df.shape[0]} rows × {echo_df.shape[1]} columns")
    print(f"\n📋 Columns: {list(echo_df.columns)}")
    print(f"\n🔍 First 3 rows:")
    print(echo_df.head(3).to_string(index=False))

    print(f"\n📡 Per-Run Echo Log vs Client Comparison:")
    print("-"*70)
    for (net, run), egrp in echo_df.groupby(["network", "run"]):
        client_grp = client_df[(client_df["network"]==net) & (client_df["run"]==run)]
        client_seqs = set(client_grp["seq"].values)
        echo_seqs = set(egrp["seq"].values)

        # Client sent but server never received = upstream loss
        upstream_lost = client_seqs - echo_seqs
        # Server received but client says LOST = downstream loss
        lost_at_client = set(client_grp[client_grp["status"].isin(["LOST","DISCONNECTED"])]["seq"])
        downstream_lost = echo_seqs & lost_at_client

        print(f"  {net:15s} {run}: client={len(client_seqs)} | "
              f"server_rx={len(echo_seqs)} | "
              f"upstream_lost={len(upstream_lost)} | "
              f"downstream_lost={len(downstream_lost)}")


# ── Main ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("╔══════════════════════════════════════════════════════════════╗")
    print("║  EDA Step 1: Import & Inspect Data                         ║")
    print("╚══════════════════════════════════════════════════════════════╝")

    print("\n📂 Loading client data (data.csv)...")
    client_df = load_all_runs()

    print(f"\n📂 Loading echo server logs...")
    echo_df = load_all_echo_logs()

    inspect_data(client_df)
    inspect_echo_logs(echo_df, client_df)

    # Save combined data for next steps
    client_df.to_pickle(os.path.join(OUTPUT_DIR, "client_data.pkl"))
    echo_df.to_pickle(os.path.join(OUTPUT_DIR, "echo_data.pkl"))
    print(f"\n💾 Saved pickled DataFrames to eda_output/ for next steps.")
    print("\n✅ Step 1 complete. Review output above, then proceed to Step 2.")
