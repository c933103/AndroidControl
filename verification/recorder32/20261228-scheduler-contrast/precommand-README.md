# Matched pre-command scheduler contrast, December 28 2026
Diagnostic run: https://github.com/c933103/AndroidControl/actions/runs/52240365848
Diagnostic source commit 4590efad23e1f50c956912e7287e941c6e0dd243.
Original APK pair artifact 18017542988; eight original artifacts and their
SHA-256 digests are listed in precommand-artifacts.sha256. Both modes used
the original instrumentation command, API 35 image revision 9 and emulator
37.3.10. All eight receipts qualified the observed guest-clock interval.
Four KVM and two HVF 2-vCPU arms passed all eleven checks; both HVF 1-vCPU
arms failed the initial AAC configure at RecorderMediaChecks.kt:198
(Initialized required, Released observed), before any inputs or the
caller scheduler loop. Tracing is not necessary for this observed failure.

## Actual Perfetto v60 analysis
Unpack the original artifact ZIPs into ROOT/<artifact ID>/ and run:
```
python compare_precommand.py --tp /path/to/trace_processor --root ROOT --out replay.json
```
Trace receipt hashes match; exact pre-command guest BOOTTIME intervals are
covered on every guest CPU and no non-info trace stats with nonzero values
were recorded. Pre-command actual scheduler CPU idle fraction:
- HVF 1: 0/10100 ms
- HVF 2: 0/20200 ms
- KVM 1: 9202.705/10010 ms (91.94%)
- KVM 2: 19375.612/20020 ms (96.78%)

AAC caller configure lifecycle:
| Arm | Duration (ms) | runnable R+R+ (ms) | Running (ms) | binder slice overlap (ms) |
| --- | ---: | ---: | ---: | ---: |
| HVF1 failed | 3846 | 3174.492 | 72.434 | 19.817 |
| HVF2 passed | 640 | 207.266 | 42.001 | 100.625 |
| KVM1 passed | 25 | 6.890 | 4.359 | 0.275 |
| KVM2 passed | 18 | 4.219 | 4.245 | 0.629 |

Both HVF guests were fully scheduled before instrumentation, when system_server
accounted for roughly one third of cumulative CPU time. Top processes differ
between guests and across test phases, so this does not isolate a single
service or prove excessive host CPU demand by itself. The failed caller
spent 82.5% of configure time runnable rather than executing; synchronous
Binder slice overlap was only 19.817 ms. HVF2 also fully busy in the prior
window yet passed. Next: inspect system-server thread workload, guest clock/
host acceleration, and watchdog causal order; perform controlled host-matched
experiments that preserve the actual media assertions. No app or release
change, no new timeout, and no claim the issue is resolved.
