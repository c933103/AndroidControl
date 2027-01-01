# What happened on the four Android 15 guests

[SwiftShader matrix 53129438046](https://github.com/c933103/AndroidControl/actions/runs/53129438046) at c4f59cc36ba5ba5a0eac18deaef49fc02ce28b92, macOS 26 Intel HVF, emulator 37.3.10, Android 15 image revision 9 build 12960925. Same integrated input 6f5d142ecfe6601a9f8f587c696be4cef63143f7, identical synthetic APKs (artifact 18017542988), media checks and time limits. This is a diagnostic manager run, not the unmodified acceptance workflow, separate control application, or physical-device approval.

| vCPUs | Tracing | Artifact | Elapsed / idle CPU before command (ms) | Result |
|---:|---|---:|---:|---|
| 1 | off | 18398243048 | 10,080 / 0 | Incomplete report; Android invalid start |
| 1 | on | 18397742955 | 10,310 / 0 | AAC encoder allocation watchdog, zero frames queued |
| 2 | off | 18398731149 | 10,220 / 0 | All 11 checks passed |
| 2 | on | 18398337251 | 10,200 / 0 | All 11 checks passed |

Replayed the four ZIPs against the [workflow](https://github.com/c933103/AndroidControl/blob/c4f59cc36ba5ba5a0eac18deaef49fc02ce28b92/.github/workflows/recorder-precommand-scheduler.yml). 188 archive entries, CRC and Actions SHA-256, both APK receipts, runtime, topology, renderer, trace state, install steps, PID/nonce binding, original exit and idle counters checked. The zero means no advance of the [centisecond aggregate guest idle counter](https://github.com/torvalds/linux/blob/v6.6/fs/proc/uptime.c#L19-L35); for the two traced arms, scheduler records also show zero time on idle tasks in that window. This does not identify host CPU use. An idle threshold would have discarded both passing cases.

**Different failure mechanisms.** Without tracing the one-CPU report stops at run-start after application-idle. No encoder observation, terminal result, or target codec log. The harness reports a process crash, but the matching Android exit record identifies reason/subreason 13/13, not a proven app exception. [Android 15 constants](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-15.0.0_r1/core/java/android/app/ApplicationExitInfo.java) and [ProcessList.isProcStartValidLocked](https://github.com/aosp-mirror/platform_frameworks_base/blob/android-15.0.0_r1/services/core/java/com/android/server/am/ProcessList.java) distinguish the category from the particular cause. The pinned collector omitted that predicate. No inference that an empty codec log proves no call occurred.

With tracing on one CPU, the AAC encoder logged allocation at 899.943 guest seconds, timeout at 903.459 and Released at 905.749. No decoder window. Neither failure was a host command timeout. The previous [decoder failure](../20270101-swiftshader-paired/HOPS.md) was a different run. With only one fresh guest per cell, the split does not establish a general CPU count fix or a causal effect of tracing. Keep all failures.

## Reproduce

From this directory use Python 3.10 or newer. Keep the adjacent prior evidence directory for its shared reader. Name the four original GitHub artifact ZIPs 10.zip, 11.zip, 20.zip, 21.zip (CPU then tracing). The scripts emit selected metrics only. Raw logs, audio and archives are not committed.

    sha256sum -c SHA256SUMS
    python3 verify.py
    for k in 10 11 20 21; do python3 review.py "$k" > "$k.replayed" && cmp "$k.json" "$k.replayed" || exit 1; done

Each decoder row gives case, allocation-to-creation ms, media-type-to-query ms, create call ms, configure return, queued inputs, watchdog observed, and caller [wall, CPU, run-queue ms]. Encoder rows give name, outcome, input/output EOS, frames and the same caller tuple. Null means unavailable, never a pass. Original ZIPs are subject to Actions retention.
