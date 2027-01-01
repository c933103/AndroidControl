# AndroidControl #32: locating the first AAC encoder timeout

This is a replay of [53129438046](https://github.com/c933103/AndroidControl/actions/runs/53129438046), not a new guest or an acceptance pass. The [four test outcomes](../20270101-idle-contrast/README.md) establish the original inputs. The traced guests had the same synthetic APKs, API 35 rev 9, emulator 37.3.10 and SwiftShader. On one vCPU the encoder was released before it received any audio. On two vCPUs all eleven checks passed. Do not conflate this with the separate decoder failure from an earlier run, or the untraced invalid start.

The failed guest logged the **allocation watchdog between software-codec requests 30 and 31**, not during one long synchronous codec-service reply. There were 47 uniquely paired loop-to-software-codec calls in each creation window with the same sequence of Binder request codes and flags. The window runs from the app's first encoder-create request to its encoder-created marker, not just time inside CCodec or the watchdog interval.

| Time in guest ms | 1 vCPU | 2 vCPUs | Difference |
|---|---:|---:|---:|
| Before first loop-to-software-codec send | 1,646.539 | 489.667 | +1,156.872 |
| Delivery both ways, calls 1–30 | 1,961.606 | 464.591 | +1,497.015 |
| Service receipt to reply send, calls 1–30 | 12.337 | 1,080.038 | −1,067.701 |
| Between calls through 30 | 27.788 | 82.220 | −54.432 |
| **Through reply 30** | **3,648.270** | **2,116.516** | **+1,531.754** |
| Complete app creation window including time after the warning | 5,068 | 2,574 | +2,494 |

In the 50 out of 60 directions with one unambiguous receiver wake on **both** guests, wake to dispatch took 1,358.101 vs 212.183 ms. That 1,145.918 ms difference is **inside**, not in addition to, the 1,497.015 ms delivery difference. For all 47 calls (including those after the warning), 81/94 such directions total 1,959.572 vs 398.613 ms. The full-window series must not be called the cause of an earlier timeout. The longer receipt-to-reply-send interval on the passing guest is elapsed time, not pure service CPU.

## Before contacting the software codec

Another 23 paired calls from the loop precede the first software-codec request. Both traces have the same order, destinations, request codes and flags. Ten target hwservicemanager (H) and thirteen target the emulator Goldfish Codec2 service (G). For H the sum of round trips is 1,000.748 vs 179.749 ms. For G it is 404.836 vs 55.418 ms. The sum *inside* both receivers between receipt and sending the reply is just 5.548 vs 4.098 ms. **Returning** the 23 replies takes 1,020.917 vs 104.649 ms. For 28/46 comparable single-wake legs the wake-to-dispatch sum is 835.487 vs 74.161 ms. These are overlapping breakdowns of the first table row, not additional time. The early delay is not simply an encoder spending over a second processing audio.

## Where the warning landed

On the failing guest, first create request at 899.713 s, CCodec allocation log at 899.943 s. Reply 30 reached the loop at 903.361270 s. The next send was at 903.552053 s, **190.783 ms later**. The watchdog log at 903.459 s is inside that gap, consistent with the watchdog thread on CPU at 903.459610 s. Across that gap the codec loop was on CPU for only 0.307 + 0.241 + 0.725 = 1.273 ms. Its single recorded wake at 903.460575 s preceded dispatch at 903.551328 s by 90.753 ms. This last wait began **after** the warning and cannot explain why it fired. No other outgoing Binder send from this loop was recorded in the gap. This does not rule out other IPC, locks, delays before the first send, or a host pause.

These are comparisons of two particular executions. Receipt scheduling is a plausible contributor to the cumulative delay, not proof of an app bug, a causal effect of tracing, or a cure by changing the core count. The first 30 calls are a retrospective cutoff defined by the failure, not an independent threshold. An app-only change aimed at a single slow encoder routine would not address the observed repeated scheduling delays across services. Do not relax the one-vCPU baseline, watchdog, case count or command deadline.

## Reproduce

Python 3.10+ from this directory with both adjacent directories present. No network, raw trace or APK is needed for the saved measurements. The numeric JSON contains relative event times and scheduler classifications only, no payloads. For a fresh replay, supply Actions artifacts **18397742955** and **18398337251** as 11.zip and 21.zip, respectively, subject to GitHub retention.

    sha256sum -c SHA256SUMS
    python3 verify.py
    python3 encoder.py 11.zip 21.zip > reproduced.json
    cmp observed.json reproduced.json

Uses the [earlier decoder analysis method and schema](../20270101-swiftshader-paired/HOPS.md), now selecting the only app MediaCodec_loop sender to media.swcodec in the first encoder window. Transaction IDs join send to receipt. A reply is matched by process/thread pair and uniqueness before the next request; matching codes and flags do not prove equal arguments. Event data use the trace guest clock; lifecycle and log markers have millisecond resolution. The wake may precede runnable status, may be unrelated to the transaction, and includes possible VM descheduling. Ambiguous legs are excluded from both wake totals, not assigned zero. All 47 ordered pairs must be non-overlapping. The replay cross-checks hashes, PID/nonce, both APK identities, CPU topology, trace and result before reducing the timelines. The ledger verifier also has eight rejection controls.
