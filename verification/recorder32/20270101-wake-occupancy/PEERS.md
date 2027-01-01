# Did the whole guest stop during the codec waits?

No, **not for the entire duration of at least 25 of the 37 long waits** in the one-vCPU guest. This companion to the [exact receiver windows](README.md) demonstrates simultaneous unrelated progress, not a root cause or a newly passing media test.

The [same two original synthetic runs](https://github.com/c933103/AndroidControl/actions/runs/53129438046) cover the first AAC encoder attempt. Look only up to software-codec reply 30. The one-CPU watchdog marker is later than that reply. The two-CPU control passed. Of 78 common delivery directions with an isolated wake in each trace, 37 versus 5 had at least 20 ms between observed wake and receiver dispatch (descriptive cutoff, not an acceptance rule).

| Inside the long waits | One vCPU | Two vCPUs |
| --- | ---: | ---: |
| Distinct waits containing a SensorService wake **and** dispatch | 25 of 37 | 2 of 5 |
| Contained SensorService pairs | 30 | 2 |
| Longest contained SensorService interval | 0.241 ms | 0.520 ms |
| Distinct waits containing an android.ui pair | 23 of 37 | 2 of 5 |

These rows overlap. On the one-CPU guest all work shares the same virtual CPU. In the two-CPU guest a peer may run on a different vCPU. Times are guest scheduling events; no physical CPU or host stall duration is inferred.

For example, the receiver of the third early reply waited from +436.370 to +576.442 ms relative to encoder-create request. SensorService woke at +478.122 and was scheduled by +478.309 ms. The 0.187 ms interval is strictly inside a 140.072 ms delay. This does not rule out shorter stalls, prove continuous runnable status, or implicate the sensor service in causing a timeout. In the last ten pre-command seconds, SensorService in each guest had 150 wakes, 149 unambiguous within-window pairs; p95 was 0.530 and 0.583 ms respectively. It is not a proxy for codec responsiveness.

The reducer requires a stable exact thread label and unique system_server ownership. For the main thread it also requires TID equal to PID. Require a non-runnable-coded previous switch-out, one wake, and the subsequent switch-in inside the same window. Times in precommand.json are offsets within the indicated interval. Initially an index-based verifier incorrectly assumed all earlier legs qualified; the corrected verifier selects the actual third reply by call ordinal and direction. No raw traces, message payloads, or guest logs are included.

    sha256sum -c PEERS-SHA256SUMS
    python3 -B verify-peers.py
    python3 -B precommand.py 11.zip 21.zip > peer-replay.json
    cmp peer-replay.json precommand.json

Use the ZIPs and prerequisite checks in README.md. Run verify.py as well as verify-peers.py. The latter includes seven negative controls. The next distinguishing measurement is scheduler class and runnable status of the actual receiver at each wake versus the peer, not a longer codec timeout or a blanket wait for idle.
