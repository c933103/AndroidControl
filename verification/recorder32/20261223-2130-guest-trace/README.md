# Guest scheduler/Binder attribution (isolated AndroidControl #32 diagnostic)

This addresses the exact remaining question from the matched HVF run 51412893566:
API35 manager and settings-only control spend 93.18% / 95.34% of the failed
encoder loop in codec queue/dequeue/release calls but only 1.29% / 1.12%
of loop wall time as measured caller CPU. Anonymous host thread CPU cannot
identify a guest vCPU or locate the actual wait.

Three independent hosted macOS Intel jobs retain the exact emulator 37.3.10
build 16970787, API35 r9 / API33 r17 images and observed one online vCPU:
API35 settings-only control with trace, same control without trace, API33
manager with trace as positive control. The API35 control was selected because
earlier matched analysis found the same failure without manager Application.
Trace overhead is an independent change: do not infer a root cause if
the traced and untraced gate results/timing differ materially.

After exact normal installs, the diagnostic-only copy of the original runner
wraps *only* either alternative recorder-command call site in a bounded
guest Perfetto collector. The original file, package/class, instrumentation
command, acceptance body, watchdog/deadline settings, APK sources, arguments,
and host-pressure measurement code are unchanged. Verify the original
runner's Git blob and byte-identical reverse splice before running.
In traced jobs `recorder-command.py` is executed exactly once even when the
capture cannot start; it runs with its original arguments and exit recorded.
The new wrapper adds 32 MiB + 4 MiB bounded trace buffers, a 64 MiB file cap,
390 s duration and only scheduler/Binder metadata/process identity.
It runs on the existing disposable synthetic guest via ordinary adb shell,
not a user device: no adb root, no config/property or permission changes.
A verified owned Perfetto daemon is stopped; ambiguous/failed trace does
not silently qualify. Host replay tests cover success, nonzero original
exit, invalid or mismatched PID, start/stop/pull failure and scope rejection.

After the actual run, use Perfetto Trace Processor and actual lifecycle times
in report.json (Android elapsed realtime / boot time, cross-check trace clock
snapshots and receipt anchors). Check trace bounds encompass the precise
codec loop and loss counters before using them; ensure relevant ftrace events
are present, resolve process/thread lifetimes and caller/service PID (do not
guess from names), measure caller RUNNING / runnable waiting / blocked and
match outgoing Binder transactions to their receive/reply events if recorded.
Compare matched traced/untraced case timing, service scheduling and CPU busy
fractions. Lack of events/partial trace is not negative evidence. Only
original installed-media result satisfies the unchanged acceptance; this
instrumentation diagnoses and cannot show physical-device acceptance.

Source documentation: https://perfetto.dev/docs/learning-more/tracing-in-background
and https://perfetto.dev/docs/data-sources/cpu-scheduling .
The local host replay checks commands and exit handling; no claim of a
collected trace/hosted success or fixed defect until results are inspected.

## Matched HVF continuation after Linux KVM success

The eight installed KVM cells passed; [evidence](https://github.com/c933103/AndroidControl/tree/b6330c48e7148a7bab76471d013ebb27e71f7e66/verification/recorder32/20261223-linux-kvm-matrix). This follow-up retains the same pinned API35 HVF guest, one actual online CPU and original media command, and replaces the prior API33 positive control with both API35 manager trace modes; control trace on/off repeat alongside them. Explicit trace flush period matches the Linux experiment. Full ordinary base and exact four-file continuation are checked in CI. No application code, timeout, watchdog, normal workflow, host or guest permission change. Compare allocation and scheduler windows; do not claim that a successful rerun alone identifies the original cause.
