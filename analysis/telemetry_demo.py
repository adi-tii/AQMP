"""Model a gateway with one retry opportunity before its delivery deadline.

The cloud records receipt of each item once, even if it processes a duplicate
submission. Both policies receive the same feedback at the retry decision.
"""
from collections import Counter


def run(mode, scenario):
    counts = Counter()
    arrived = set()
    recent = 0
    for seq in range(100):
        counts["items"] += 1
        counts["initial_submissions"] += 1
        recent = (recent << 1) & 0xFFFFFFFF
        request_arrived = scenario != "mixed" or seq % 13 != 0
        reply_visible = request_arrived and (
            seq % 4 != 0 if scenario != "blackout" else not 20 <= seq < 60
        )
        if request_arrived:
            arrived.add(seq)
            recent |= 1

        if not reply_visible:
            # The next telemetry exchange can report positive receipt. Here it
            # arrives before the retry deadline except during a blackout.
            next_reply_visible = (
                seq != 99
                and (scenario != "mixed" or (seq + 1) % 13 != 0)
                and (scenario != "blackout" or not 20 <= seq + 1 < 60)
                and (scenario == "blackout" or (seq + 1) % 4 != 0)
            )
            if mode == "receipt_aware" and next_reply_visible and recent & 1:
                counts["retries_avoided"] += 1
            else:
                counts["retries"] += 1
                counts["duplicate_submissions"] += seq in arrived
                arrived.add(seq)  # Model a successful retry before the deadline.
    counts["timely_deliveries"] = len(arrived)
    return counts


def main():
    fields = ("timely_deliveries", "initial_submissions", "retries",
              "duplicate_submissions", "retries_avoided")
    print("scenario,policy," + ",".join(fields))
    for scenario in ("isolated_reply_loss", "mixed", "blackout"):
        ordinary = run("timeout_retry", scenario)
        aware = run("receipt_aware", scenario)
        assert aware["timely_deliveries"] == ordinary["timely_deliveries"]
        assert aware["duplicate_submissions"] <= ordinary["duplicate_submissions"]
        for mode, result in (("timeout_retry", ordinary), ("receipt_aware", aware)):
            print(f"{scenario},{mode}," + ",".join(str(result[field]) for field in fields))


if __name__ == "__main__":
    main()
