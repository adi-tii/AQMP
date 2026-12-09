# AQMP

AQMP is a C and Linux UDP measurement prototype for studying a practical question: **when a request times out, did the receiver see it, and is that information available soon enough to change what the sender does?**

The client sends timed probes. The reflector replies with the probe sequence and a rolling history of received probes. A later reply can confirm receipt of an earlier request whose own reply missed the deadline. Missing evidence stays unknown.

AQMP is inspired by experimentation with transport behavior in user space. The wire protocol is AQMP-specific. [IRTT](https://www.mankier.com/1/irtt) is direct prior art for receipt windows and per-packet directional diagnosis. [Stateful STAMP](https://www.rfc-editor.org/rfc/rfc8762.html) also supports directional loss measurement. AQMP compares small request/reply pacing policies using this type of evidence.

## Build and run

Requirements are Linux, a C11-capable compiler, Make, and Python 3.

```sh
make
make test
make replay
make demo
make smoke
```

`make test` runs deterministic checks and writes `build/replay.csv`. `make replay` also displays the results. `make demo` runs a synthetic gateway retry example. `make smoke` opens UDP sockets on loopback and checks live reordered replies and all three sender modes. It requires UDP port 9003 to be free.

For a live run, start the reflector on a trusted test network and run the monitor against the reflector's IPv4 address.

```sh
./build/echo_server > build/reflector.csv
```

```sh
./build/monitor 127.0.0.1 --mode=feedback > build/client.csv
```

Stop the monitor with Ctrl-C. The reflector answers on UDP 9003. All three modes use the same versioned reflector and packet format.

| Mode | Pacing policy |
|---|---|
| `baseline` | Fixed interval of 250 ms. |
| `naive` | Back off on total request/reply timeouts or a rising receiver gap signal. |
| `feedback` | Exclude timeouts with positive receipt evidence from the backoff loss count. Back off conservatively when unknown outcomes cross the threshold or when the gap signal rises. |

## Evidence

The original field study sent **9,600 probes over eight five-minute sessions** across four access setups: campus Wi-Fi, home broadband, Jio 5G, and Airtel 5G. Several runs had missing timely replies even though the server logged the corresponding probes. The historical data was collected with earlier builds. See [historical results and reproduction notes](analysis/field-notes.md) for scope and corrections.

The current deterministic replay uses a 60-second simulated sending period. All modes use the same sequence-based loss mask or wall-clock background traffic schedule for a given scenario. Three illustrative cases from `make replay` are:

| Scenario | Fixed timely replies | Naive timely replies | Feedback timely replies |
|---|---:|---:|---:|
| Isolated reply drops | 180 | 54 | 180 |
| Feedback blackout | 200 | 60 | 60 |
| Finite reverse queue and background traffic | 234 | 234 | 234 |

The reply-drop difference is relative to the modeled naive pacer. The fixed rate matches feedback in that case. In the blackout, the fixed pacer completes more exchanges by sending more probes while the adaptive modes back off under uncertainty. The queue case models delayed replies and finite capacity, with six feedback drops in each mode at the selected load. These are reproducible examples of the policy and its tradeoffs. The replay uses the real C policy and bitmap merge code and models packet delivery rather than running the entire socket event loop. It does not model TCP fairness, cellular link dynamics, or application throughput.

The telemetry example models a gateway with one retry opportunity. Under isolated reply loss, receipt-aware retries eliminate 25 duplicate submissions out of 100 initial items in the model. During a feedback blackout, they eliminate only one of 40. The model assumes retries reach the cloud before the delivery deadline. Treat these numbers as illustrations of the retry rule, pending integration and validation with a real telemetry workload.

## Wire format and operating limits

All integers are big-endian. Each message begins with the four-byte magic `AQM2`.

| Message | Fields after magic, in wire order |
|---|---|
| 20-byte probe | Sequence (u32), sender monotonic time in ns (u64), nominal pacing interval in ms (u32). |
| 28-byte reply | Echoed sequence (u32), bitmap anchor (u32), receipt bitmap (u32), encoded receiver gap (u64), low 32 bits of the echoed sender timestamp (u32). |

Bit zero represents receipt of the anchor sequence. Bit *i* represents receipt of anchor minus *i*. A reordered probe can be echoed with a sequence older than the anchor. The sender merges positive evidence inside the active window. A missing bit and an expired window do not prove forward-path loss.

The receiver gap is the difference between the receive-time and send-time intervals for two advancing probes, encoded in microseconds plus 1,000,000,000. An all-ones value means there is no usable sample. The active probe deadline is 1,000 ms, and the controller uses rolling 20-outcome windows. Client CSV rows distinguish timely replies, timeouts, and pending probes at shutdown. Adaptive-mode timeout rows include the receipt snapshot available when the row enters the decision window. Compare them with the reflector's `reply_sent` and receipt records to investigate outcomes after the decision.

This is a bounded lab prototype. It has no authenticated sessions. Run it on a trusted test network. The reflector keeps at most eight peer entries, expiring them after 30 seconds idle, and identifies each peer by its IPv4 address and UDP port. The new wire format requires rebuilding both endpoints together. The archived executables and historical traces remain local.

## Repository contents

- `monitor.c`, `echo_server.c`, `protocol.h` contain the sender, reflector, and wire helpers.
- `tests/` contains the deterministic replay and loopback checks.
- `analysis/` contains the historical audit and gateway retry model.
- `eda_scripts/` contains the original exploratory workflow with updated input and output paths.

Raw captures, endpoint logs, exploratory artifacts, and the original PDF are excluded from the initial public repository. If you already have the original experiment folder, `make audit` regenerates the historical counts with Python's standard library. To run the full EDA workflow, install the packages in `requirements-eda.txt` and run `make eda`. New analysis output defaults to `build/eda` and does not overwrite the archived output.
