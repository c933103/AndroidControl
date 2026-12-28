# AndroidControl #32 — matched KVM/HVF trace contrast, 2026-12-28

## Source and method

- HVF run [52213925584](https://github.com/c933103/AndroidControl/actions/runs/52213925584), raw results artifact 18020778306 (SHA-256 caa3bf38bfad94db6c03a7f73c7e5c9c39c65019373526b6f5f1ea5766b47cba).
- KVM run [52228282674](https://github.com/c933103/AndroidControl/actions/runs/52228282674), traced 1-vCPU artifact 18023736260 (304b9ac4f8e7689dbb7c4dcbf1347588e0f59aee3bfe3332cd9bb2d27870d2a5), traced 2-vCPU artifact 18023297638 (242e2eb3c97dbb302b4ca7ccc64fd1c3f1222bbcb44b1f87ed549ec37f46a1e9). Same app/test APKs, emulator 37.3.10 and API35 image revision 9. All are disposable synthetic test guests; no user-device data.
- Perfetto v60.0-94182a3dc Linux x86_64 official trace_processor_shell SHA-256 57f1f64decc7be0b8251d9ad15e2917efbb737c0ca7b320ad3211a419f3f20cf, from the package manifest at https://get.perfetto.dev/trace_processor. Query source and result attached; independent file digests are checked against original trace receipt before any analysis.
- Reproduce after extracting the artifact ZIPs:
  `python compare_scheduler.py --tp /path/to/trace_processor_shell --hvf /path/to/extracted/hvf --kvm1 /path/to/extracted/kvm1/arm --kvm2 /path/to/extracted/kvm2/arm --out /path/to/output`
- Clip scheduler/thread-state durations to exact original app elapsedRealtime markers (millisecond resolution). Confirm coverage against trace_bounds and positive-duration ftrace slices, inspect non-info stats; no parse error stats observed. Also show broader lifecycle windows separately. Trace begins late on KVM, so AAC configure/encode aren't comparable in the recorded KVM traces.

## Evidence

Second Opus decoder exact original loop (no caller binder slice overlapping **this loop**, not absence of asynchronous codec-service Binder IPC):

| Trace | Loop | Caller running | Runnable R/R+ | Sleeping S | Codec decoder thread runnable |
|---|---:|---:|---:|---:|---:|
| HVF,2 vCPU failed | 15,361 ms | 249.1 ms | 7,431.5 ms | 7,680.5 ms | 1,765.8 ms |
| KVM,1 vCPU passed | 117 ms | 95.6 ms | 18.88 ms | 2.48 ms | 6.72 ms |
| KVM,2 vCPU passed | 17 ms | 9.13 ms | 2.55 ms | 5.32 ms | 1.81 ms |

HVF reports 46,728 decoded frames with no output EOS after original 15s watchdog. App thread's 7.43 s traced runnable time agrees with report schedstat (7.37 s; boundaries differ). One HVF AAC configure failure has 3,036-ms configure→failure window: 2,423.4 ms runnable, 367.5 ms uninterruptible and 35.6 ms actually running; the repeated 1-vCPU encoder timeout's lifecycle window has 5,911.5 ms runnable. No reclassification of gate failures.

HVF two-vCPU Opus window accounts for full 30,722 guest CPU-ms including only 0.451 ms idle. Sensors HAL 6,278 ms (20.4% of combined guest CPU), system_server 4,410 ms (14.4%), graphics composer HAL 2,478 ms (8.1%); instrumentation process 631 ms and software-codec service 313 ms. KVM one-vCPU is likewise busy but app/codec account for 97.8% of its 117 ms; KVM two-vCPU has idle capacity and app/codec account for 64.3%. These are guest scheduling measurements, not physical host utilization; comparison windows are different lengths because actual tests run at different speeds.

This establishes severe guest scheduling contention and delivery delay in **both caller and Opus decoder service thread** on HVF; single-vCPU count, tracing alone, file payload, or a long synchronous caller Binder operation during exact Opus loop are not sufficient explanations. Separate background services are competing during the failure; they aren't proven a single root cause and differences in hypervisor/host and runtime background load are confounded. The trace starts too late for early KVM AAC stages and cannot establish clean pre-command load. No application change, deadline increase, physical-device or service/call qualification inferred.

## Next controlled action

Capture a bounded pre-command idle plus full original media trace under identical matched KVM/HVF conditions: trace must be ready before the unmodified instrumentation command, record a minimum actual guest-clock idle window, verify both APKs/image/emulator and terminal identity, keep original deadlines. Compare before vs during per-thread CPU allocations and scheduler state, including HAL and system_server, without disabling services or changing acceptance. An untraced control is needed to assess trace observer effects separately. Only then test isolated background-load treatments as diagnostic-only arms; do not use them as an acceptance substitute.
