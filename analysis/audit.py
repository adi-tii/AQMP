"""Reconstruct historical counts without changing the archived data."""
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUTS = {"LOST", "DISCONNECTED"}


def read_csv(path, server=False):
    with path.open(newline="") as stream:
        if server:
            stream = (line for line in stream if line.startswith("wall_time,") or line[:1].isdigit())
        return list(csv.DictReader(stream))


def records_for(run, client_rows):
    records = read_csv(next(run.glob("*echo_server.log")), server=True)
    start = float(client_rows[0]["wall_time"]) - 2
    end = float(client_rows[-1]["wall_time"]) + 2
    candidates = [row for row in records if start <= float(row["wall_time"]) <= end]
    ports = Counter(row["from_port"] for row in candidates)
    if not ports:
        raise ValueError(f"No reflector rows in client window for {run}")
    port = ports.most_common(1)[0][0]
    return {row["seq"] for row in candidates if row["from_port"] == port}


def score(file, server_sequences):
    rows = read_csv(file)
    checked = 0
    correct = 0
    for row in rows:
        if row["status"] in TIMEOUTS:
            checked += 1
            label = "downlink" if row["seq"] in server_sequences else "uplink"
            correct += label == row["direction"]
    return correct, checked


def main():
    print("Phase 1 directional decomposition (receiver-log rule)")
    phase_runs = sorted(ROOT.glob("phase1_v2/*/data.csv"))
    if not phase_runs:
        raise SystemExit("Historical audit needs the original phase1_v2 and Stage 3/4 directories.")
    total = 0
    for path in phase_runs:
        rows = read_csv(path)
        received = {row["seq"] for row in read_csv(path.with_name("echo_server.log"), server=True)}
        missing = [row for row in rows if row["status"] in TIMEOUTS]
        confirmed = sum(row["seq"] in received for row in missing)
        total += len(rows)
        print(f"{path.parent.name:<24} {len(rows):4} probes, "
              f"{confirmed:3} receiver-confirmed, {len(missing) - confirmed:3} unconfirmed")
    print(f"Total probes: {total}")

    print("\nClassification agreement with the historical receiver-log rule")
    for stage in ("stage3_experiment", "stage4_experiment"):
        files = sorted(ROOT.glob(f"{stage}/*/feedback/*_data.csv"))
        included_correct = included_checked = 0
        for path in files:
            rows = read_csv(path)
            correct, checked = score(path, records_for(path.parents[1], rows))
            extra = stage == "stage3_experiment" and path.parents[1].name == "home_wifi_new"
            if not extra:
                included_correct += correct
                included_checked += checked
            print(f"{path.stem:<30} {correct:2}/{checked:<2}" + (" (additional run)" if extra else ""))
        print(f"{stage} historical subset: {included_correct}/{included_checked}")

    print("\nStage 4 Jio nominal 300-second timely reply counts")
    starts = {}
    for mode in ("naive", "feedback"):
        path = ROOT / "stage4_experiment" / "jio_5g" / mode / f"jio_{mode}_data.csv"
        rows = read_csv(path)
        starts[mode] = float(rows[0]["wall_time"])
        replies = sum(row["status"] in {"WARMUP", "STEADY"} for row in rows)
        print(f"{mode:<8} {replies}/{len(rows)} probes, {replies / 300:.3f} replies/s")
    print(f"First logged rows separated by {starts['feedback'] - starts['naive']:.1f} s")


if __name__ == "__main__":
    main()
