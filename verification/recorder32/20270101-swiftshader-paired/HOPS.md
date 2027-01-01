# AndroidControl #32: when the receiving thread could run

This is an offline reanalysis of **[run 52560420297](https://github.com/c933103/AndroidControl/actions/runs/52560420297)**. It is not a new device test. The AAC decoder took 2,278 vs 569 ms between the media type and first query log (one vs two vCPUs). The first 44 round trips had the same ordered request codes and flags on both guests, and a unique plausible reply each. Request 45 did not have a matching reply inside this interval, so it is excluded. This leaves 88 directions of travel.

For each delivery, find the Binder destination TID by the actual receive event, then the scheduler interval that contains the receipt. Require a single sched_waking for that same TID **after both the request/reply send and its previous switch-out**, before the switch-in containing receipt. Compare the same request ordinal and direction only when both traces meet those conditions. This counts a subset of the wait inside the delivery, not extra time to add to it. No application or transaction payloads were inspected for this step.

| Same ordinal and direction | Qualified / 44 | 1 CPU (ms) | 2 CPUs (ms) | Difference (ms) |
|---|---:|---:|---:|---:|
| Request to software codec service | 38 | 894.139 | 218.651 | 675.488 |
| Reply back to MediaCodec loop | 39 | 743.668 | 161.854 | 581.814 |
| Total | 77 / 88 | 1,637.807 | 380.505 | 1,257.302 |

The measured difference is 73.6% of the 1,709 ms window difference. In request 44, the one-vCPU receiver took **100.409 ms** between wake and dispatch within a 100.545 ms delivery (two vCPUs: 0.108 of 0.210 ms). Both directions matter. Do not add the previous scheduler or Binder totals to these intervals. The 11 other legs are not assigned zero delay or included in this comparison.

This is descriptive, not causal. Waking starts before the runnable transition is necessarily complete. The scheduler interval includes possible host descheduling of the VM. Wakes don't carry Binder transaction IDs. A request and a candidate reply have separate transaction IDs, paired here by endpoints, temporal order and uniqueness before the next request. Equal code/flags do not prove equal arguments. The analysis does not assign the wait uniquely to a specific host process, vendor, driver, watchdog or app thread. It does not measure a handset.

Run `sha256sum -c HOPS-SHA256SUMS && python3 verify-hops.py` here (Python 3.10+). For raw replay, supply the two original action ZIPs described in README.md, not the similarly named later rerun:

    python3 hops.py 1cpu.zip d835cfddf78f261b02a62af304ae2aecbcdb0d068d2274aabdda80907a18a6b3 > replay-1.json
    python3 hops.py 2cpu.zip 6dbb3db817ea08044fc2c0dde3a6faf6a6ce2997ec1be27238464abf314b989a > replay-2.json
    cmp hops-1.json replay-1.json && cmp hops-2.json replay-2.json

Ordered rows: ordinal; send, received, reply send, reply received in ns relative to the type log; request wake delay, previous-state-zero delay, class; reply wake delay, previous-state-zero delay, class. The previous-state-zero column is a separate observation, not part of the common-wake totals. Definitions: [Perfetto Binder events](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ftrace/binder.proto) and [compact scheduler fields](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ftrace/ftrace_event_bundle.proto). Raw archive availability depends on GitHub retention.
