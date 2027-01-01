# Scheduling control: is the priority recorded for the receiver different?

Not in this pair. For **all 50 matched deliveries** involving the first 30 software-codec calls, both traces record priority 110 at wake and at the next dispatch. Yet these intervals add up to 1,358.101 vs 212.183 ms. All 28 earlier matched directions also have matching values across guests (22 at 110, six at 120). These are raw trace values, not evidence of scheduler class, priority history throughout the wait or specific task-group settings.

The [SensorService comparison](PEERS.md) proves other work ran, not equal-priority responsiveness: that thread had a different priority, 89. To check that this was not only a special property of the fast sensor thread, count other distinct-thread wake→dispatch pairs with a numerically **larger** value than 110 at both endpoints, unchanged between those endpoints. Require exactly one wake since the last sleeping switch-out (state 1), within a matched long receiver interval, and dispatch on the same CPU on which the original receiver next ran. Require unique process ownership but do not publish thread names or IDs for these pairs.

| First 30 software-codec calls only | One vCPU | Two vCPUs |
| --- | ---: | ---: |
| Matched receiver intervals ≥20 ms | 26 | 5 |
| Of those, intervals containing at least one such peer dispatched in <1 ms | 26 | 5 |
| Those sub-ms peer events (not unique threads) | 273 | 31 |
| Previous switch-in priority >110 as share of the selected CPU time in all 50 waits | 84.8% | 84.4% |
| Receiver woke with a different target CPU from its next actual dispatch | 0 | 4 |

This narrows the diagnosis: a simple difference in the recorded receiver priority, or a continuous pause for a whole long interval, does not explain the measured difference. It does **not** establish unfair scheduling. A wake can precede runnable status; priority alone does not identify eligibility, policies, CPU budget or host execution. The 26 and 5 refer to the software-codec subset, not all 37 and 5 waits in PEERS.md. Do not change scheduling policy, media deadlines or sign-off criteria on this evidence.

## Reproduction

Same trace identities and restrictions as README.md. [Perfetto compact scheduler fields](https://github.com/google/perfetto/blob/v60.0/protos/perfetto/trace/ftrace/ftrace_event_bundle.proto#L42-L59). Each recorded array is [waking priority, switch-in priority, waking target CPU, next observed CPU, interval in ns]. The occupancy split uses only the next dispatch CPU, and the previous switch-in value of each occupant. Timestamps use each original guest clock.

    sha256sum -c PRIORITY-SHA256SUMS
    python3 -B verify.py
    python3 -B verify-peers.py
    python3 -B verify-priority.py
    python3 -B priority.py 11.zip 21.zip > priority-replay.json
    cmp priority-replay.json priorities.json
