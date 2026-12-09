# Historical field study

These results describe original runs with earlier builds. They are distinct from the results of the current replay harness.

## Phase 1

Each session logged 1,200 probes. A receiver-confirmed timeout is a client row classified LOST or DISCONNECTED whose sequence occurs in that session's receiver log. Other timeouts are unconfirmed. This rule does not distinguish a late reply from a dropped reply or prove network congestion. Capture-level reconciliation and independent repeated sessions would strengthen the evidence.

| Access setup | Receiver-confirmed timeouts, run 1 / run 2 | Unconfirmed timeouts, run 1 / run 2 |
|---|---:|---:|
| Airtel 5G | 100 / 0 | 1 / 0 |
| Campus Wi-Fi | 23 / 7 | 0 / 1 |
| Home broadband | 16 / 0 | 65 / 1 |
| Jio 5G | 70 / 55 | 7 / 3 |

## Classifier provenance

The original report attributes 75 correct classifications out of 75 to Phase 1. That archive contains no online direction labels. Matching the historical count uses seven Stage 3 feedback runs, excluding the `home_wifi_new` run. The available records do not establish why that extra run was excluded. It adds 15 agreements out of 15 using the same rule. For Stage 4 feedback runs, the audit reproduces Jio 15/15 and Home Wi-Fi 6/8. These are agreement counts against a receiver-log proxy. Unknown directions in the new implementation need a different evaluation that reports both accuracy on classified cases and coverage.

## Jio comparison

Feedback received 1,185 timely replies out of 1,200 sends. Naive received 1,011 out of 1,021. Using a common nominal duration of 300 seconds gives 3.950 versus 3.370 timely replies per second. The relative difference rounds to 17.2%. The first logged rows are about 303 seconds apart, so the two runs were sequential. The naive log records interval increases from 250 to 375 to 562 ms. This is an observed field case and the larger reply count largely reflects a larger number of sends. A causal field estimate would need repeated, randomized comparisons.

## Reproduction

`make audit` expects the original `phase1_v2`, `stage3_experiment`, and `stage4_experiment` directories next to the Makefile. The Phase 1 comparison uses session-local sequence membership. For the adaptive sessions, the audit selects the dominant source port within the client wall-time range plus a two-second margin and compares sequence membership. It excludes incomplete and matched rows for direction scoring, and counts both warmup and steady matches for the nominal reply rate. This heuristic matches the archived run layout. New experiments should join on an explicit run identifier and retain receipt and transmission timestamps.
