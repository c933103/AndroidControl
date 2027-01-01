# Matched SwiftShader AAC decoder start, AndroidControl #32

Reanalysis of the synthetic API 35 installed test on macOS Intel HVF, not a new run or phone acceptance. [Run 52560420297](https://github.com/c933103/AndroidControl/actions/runs/52560420297), source 516e5d1d0c9cce1f91b5374256b6fa5bc5865a6d. The [earlier summary](https://github.com/c933103/AndroidControl/pull/32#issuecomment-8195114167) incorrectly put the failure before encoder EOS.

**Encoding completed on both guests.** report.json records input and output EOS, 48,000 frames and 46 media packets in both. The first AAC file has identical 3,926-byte mdat content, but different moov metadata; do not call the containers identical. The one-CPU decoder failed in configure with Released state, before input. The two-CPU run passed all 11 original cases. No app, emulator, watchdog, test limit or acceptance changes here.

| First decoder, ms | 1 vCPU | 2 vCPU |
|---|---:|---:|
| Allocation to component created | 808 | 215 |
| Component created to media type read | 245 | 44 |
| Media type to first query log | 2,278 | 569 |
| Allocation thread actually executing in that last interval | 36.631 | 26.516 |
| Matched wake to next scheduled execution | 871.546 | 210.682 |
| Observed runnable deschedule to next execution (prev_state zero only) | 93.185 | 29.624 |
| 45 outgoing Binder sends to corresponding transaction receipt | 1,166.860 | 245.871 |

Of the 1,709 ms difference in the last setup interval, 920.989 ms is in the 45 non-overlapping request-to-receipt intervals. For the first 44 only, a conservative thread/time pairing finds a single reply candidate for each. In total, request receipt to reply send accounts for 71.183 vs 10.765 ms, and reply send to caller receipt 999.543 vs 248.193 ms. Reply matching is inferred, not a cross-transaction ID link. Do not add those Binder times to the scheduler rows: the same waiting can appear in both. The service execution subtotal in results.json covers all threads attributed by process snapshot, not just these requests.

One-CPU watchdog log is 2,257 ms after media type and 21 ms before the query log. Request 44 spans offsets 2,161.281 to 2,261.826 ms before receipt. The log thus falls inside that delivery interval if the guest clocks align. Treat that ordering as suggestive: the log is millisecond resolution, independent ftrace/log alignment was not measured, and a service request is not itself a root cause. No attribution to a particular host driver or to the codec implementation.

**A wait is not proof of idle CPU.** The [precommand check](https://github.com/c933103/AndroidControl/blob/516e5d1d0c9cce1f91b5374256b6fa5bc5865a6d/verification/recorder32/20261228-scheduler-contrast/recorder-precommand-trace.py#L123-L137) measures elapsed guest uptime, distinct from the application's idle marker. The observed idle task occupied 0 of 10,350 CPU-ms and 135.012 of 20,460 CPU-ms, respectively. During the narrower type-to-query intervals neither guest showed an idle switch interval. Next comparison: record actual idle share and queue delays alongside the unchanged installed test, with matched tracing-on/off controls. Do not hide busy samples by excluding them or extend timeouts.

## Replay

Python 3.10+, standard library only. From here run:

    sha256sum -c SHA256SUMS
    python3 verify.py
    python3 compare.py 1cpu.zip 2cpu.zip > replay.json
    cmp results.json replay.json

The first two commands use the archived numeric evidence. The last two require original GitHub artifacts [18162739243](https://github.com/c933103/AndroidControl/actions/runs/52560420297/artifacts/18162739243) and [18163400373](https://github.com/c933103/AndroidControl/actions/runs/52560420297/artifacts/18163400373), in order, while retained. ZIP, CRC, trace and APK receipt digests, renderer and three topology readings are checked. The APK digests are recorded, not a new fetch of the binaries. No audio, account information, raw logs, binaries or trace payloads are republished.

This small reader handles this pair only, not arbitrary trace input. Field definitions: Perfetto [trace packet](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/trace_packet.proto), [bundles](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ftrace/ftrace_event_bundle.proto), [events](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ftrace/ftrace_event.proto), [process snapshot](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ps/process_tree.proto) and [Binder](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/ftrace/binder.proto). No ftrace bundle loss/error flag or nondefault clock was seen; that does not prove complete trace capture. The four columns in orderedHopsNs are nanosecond offsets from the media-type log: send, receipt, candidate reply send, candidate reply receipt. The last row has only two. Scheduler durations are clipped to the selected interval. Unattributed gaps and time before waking are not treated as proven Binder blocking.
