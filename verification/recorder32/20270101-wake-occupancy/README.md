# First AAC encoder: what was scheduled during delivery waits?

This is a new analysis of the same synthetic [paired guests](https://github.com/c933103/AndroidControl/actions/runs/53129438046) in the [encoder ledger](../20270101-encoder/README.md), not another emulator run. The one-vCPU guest failed before queuing audio, the two-vCPU guest passed 11 of 11. The CPU accounting below is **inside** the earlier delivery intervals, not extra time.

| Both guests have one observed receiver wake | Directions | One vCPU, ms | Two vCPUs, ms |
| --- | ---: | ---: | ---: |
| First 23 hardware/service-manager calls | 28 of 46 | 835.487 | 74.161 |
| Software codec calls 1 through 30 | 50 of 60 | 1,358.101 | 212.183 |
| Total | 78 of 106 | 2,193.588 | 286.344 |

We account for only the vCPU on which the woken thread next ran. In the one-vCPU trace, 621.095 ms of the 2,193.588 ms was assigned to system_server and 614.019 ms to other platform services. The recording app (all its other threads) accounted for 46.605 ms and media.swcodec 5.670 ms. Another 521.416 ms could not be assigned to a unique process name. Equivalent values for the successful trial are 94.762, 48.869, 10.548, 5.864 and 5.044 ms respectively. Neither trace shows idle task time on the selected CPU during the chosen intervals. The two-CPU ledger keeps its other core separate: never add that time to stopwatch time.

The recorder and codec processes were not the main occupants of the failing guest during these waits. This does not identify a culprit, prove all 78 wakes came from the matched delivery, establish that a thread was continuously runnable, or turn guest time into host utilization. Other intervals (including service execution), ambiguous wakes, guest descheduling and missing identities matter. The longest matched individual interval on one vCPU was 140.072 ms, not the whole timeout. Do not suppress system processes or relax the original watchdog.

## Reproduction

Run with Python 3.10+ on an ordinary checkout containing the sibling ledgers. The offline checks require no APK, emulator or network. Seven negative controls cover missing, reordered and direction-mismatched records, changed CPU attribution or intervals, and dropped second-core accounting.

    sha256sum -c SHA256SUMS
    python3 -B verify.py

For full regeneration provide original Actions artifacts 18397742955 and 18398337251 as 11.zip and 21.zip in that order, subject to retention:

    python3 -B occupancy.py 11.zip 21.zip > replay.json
    cmp observed.json replay.json

The parent checks archive and trace hashes, APK identity, guest topology and outcome before this reducer reproduces its ordered ledger byte for byte. For each common leg, join send and receive timestamps to exactly one target thread. Recover its dispatch timestamp covering the receive marker; subtract only the matched wake interval and check that wake in the trace. Intersect every scheduled slice of the next dispatch CPU with that interval. Check the receiver did not itself run there in the meantime, interval coverage is exact, and the windows never overlap. Multiprocess conflicts and missing identities are not promoted to named owners. Grouping is descriptive. The recorder app and codec are identified by the earlier ledger, using process identity rather than thread-name substrings. No message payloads, original traces or audio are redistributed.
