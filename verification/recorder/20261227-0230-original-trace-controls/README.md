# Android 15 HVF original trace and untraced paired controls

Exact diagnostic head: a98b49b03b534c2c051444ca9c7d5c8d1418ee88. [Run 52038993118](https://github.com/c933103/AndroidControl/actions/runs/52038993118). This is synthetic installed media only, not call/microphone/service/physical-device acceptance. All three hosted artifact digests match GitHub. Extract each ZIP into its same-basename directory beside replay.py. Install perfetto==0.60.0 and run python replay.py > analysis-replay.json; compare with analysis.json. File-by-file extracted ZIP matching, report PID/nonce and command exit binding, exact in-pair APK identity, trace byte/hash/boot clock/coverage/loss checks. Receipt archive names and SHA-256 are in replay.py.

| Arm | CPU 1 | CPU 2 |
|---|---|---|
| untraced 1→2 artifact 17949465816 | 0/11, AAC encode timeout, 32,640 frames queued | 11/11 |
| untraced 2→1 artifact 17949817237 | 0/11, AAC encode timeout, 35,520 frames queued | 5/11, Opus decoder allocation watchdog |
| traced original 1→2 artifact 17949097387 | 11/11 | 11/11 |

Both untraced CPU1 encoders configured and started successfully, then failed to feed a complete 48,000-frame fixture; neither queued input nor output EOS. Caller scheduler loop 16.048/17.579s wall, caller CPU 0.487/0.535s, runqueue wait 5.390/5.344s. Input queue operation 7.188s/34 and 7.254s/37 calls, versus 1.768s/51 in the successful CPU1 trace arm. This is evidence of substantial scheduling and operation latency, not missing/corrupt codec or absent output.

CPU2 untraced 2-first Opus decoder: watchdog at guest elapsed 825404ms, before first query 826954ms (media type 824793ms), create returned, configure failed Released, zero queued input. Caller init 4.719s included 1.163s runqueue wait and 0.056s CPU. This demonstrates the allocation-watchdog failure is not exclusive to 1 vCPU. It does not prove which individual service operation delayed allocation.

Original trace-on both arms passed all eleven; trace boot clock and all four encoder windows qualified, no reported loss/error counters. CPU1 AAC window 5.878s; 2.630s R/R+ ready, 0.685s running, 2.564s sleeping; two media.swcodec synchronous client-thread groups total ~1.012s. Opus window 8.338s; 2.097s ready, 0.265s running, 5.975s sleeping; groups ~2.375s. CPU2 AAC 5.813s/2.917s ready/0.898s running/1.998s sleeping; Opus 4.632s/1.317s ready/0.175s running/3.139s sleeping. These are successful traces and cannot establish failing-path blocking.

Confounds: APK identity is exact between CPU arms within each job but three jobs built different bytes (same source head and image fingerprint). Different hosted sessions and order also affect results. Trace itself may perturb timing; no causal claim or acceptance promotion. Next experiment: build once, use fresh equal 1-vCPU VMs on one hosted job with trace OFF/ON/ON/OFF or counterbalanced orders, same APK SHA, same image and watchdog, report independent outcomes and retain all artifacts; capture a failing original without lengthening acceptance timeout. If tracing masks the failure again, measure bounded app/guest scheduler and Binder/call information separately with no ftrace. Keep original PR acceptance open.
