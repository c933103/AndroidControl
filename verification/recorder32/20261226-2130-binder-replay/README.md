# Hosted recorder #32 isolated post-replay scheduler/Binder analysis (2026-12-26)

[Run 52005020356](https://github.com/c933103/AndroidControl/actions/runs/52005020356), diagnostic head `868276a92484f9b4b07ace9bb8a05aa5a455fba7`, pinned integration `6f5d142ecfe6601a9f8f587c696be4cef63143f7`. [Artifact 17935483825](https://github.com/c933103/AndroidControl/actions/runs/52005020356/artifacts/17935483825), 3,896,290 bytes, SHA-256 `58cd9b1725bb99deda190913db2042beed6ea93cac1667f7eea826403843c808`. Raw artifact expires 2027-03-26; compact replay and receipt retained here, raw bytes separately preserved. Only the 2→1 arm uploaded evidence; 1→2 failed during build before installed tests. Do not count it as an observed media fail.

Both guests use the same app/test APK hashes in analysis.json. Original untraced gate failed both: 2 vCPU AAC encoded with EOS, then process exit record matched an ANR, before any completed case; 1 vCPU AAC configure found Released state before any queued input. Original exit 1 both. Separate fresh-nonce traced replay passed 11 checks on 2 vCPU, failed AAC encoding on 1 vCPU after 41,280/48,000 frames, no EOS. The 15-second encoder deadline retains its original value. A successful replay does not supersede either original failure.

Perfetto v60.0 clock snapshot is BOOTTIME; report elapsed milliseconds are within trace bounds and caller PID/TID match. Trace hashes, byte counts, nonce binding and complete coverage of the caller-state interval verified. No nonzero trace error/loss/overrun counters reported. The interval spans the encoder-started lifecycle marker to output/failure-progress, **not** the narrower in-app scheduler loop.

| AAC lifecycle interval | 1 vCPU failed replay | 2 vCPU passed replay |
| --- | ---: | ---: |
| Interval | 17.291 s | 12.653 s |
| Caller running | 0.864 s | 1.272 s |
| Caller runnable/preempted | 6.152 s | 7.930 s |
| Caller sleeping | 10.275 s | 3.451 s |
| Active app MediaCodec_loop runnable/preempted | 8.012 s | 2.991 s |
| Active app MediaCodec_loop CPU | 0.188 s | 0.339 s |
| Matched MediaCodec_loop synchronous Binder calls to media.swcodec | 44 | 52 |
| Total client Binder duration | 4.162 s | 1.061 s |
| Total server Binder duration | 1.222 s | 0.203 s |

Instrumentation caller makes no matched synchronous Binder transaction in these intervals; the app-side MediaCodec_loop does. Binder durations and runnable/sleep intervals **overlap**, are not additive, and missing blocked-function fields mean caller sleeping is not proven to be solely Binder wait. Service-side AAC encoder thread runnable/preempted time was 1.898 s vs 1.098 s. The one-vCPU replay shows substantial app codec looper scheduling delay, higher synchronous Binder roundtrip cost and longer caller sleep; caller runqueue delay alone does not explain the difference. Different replay outcomes, only one ordering, no trace for the original ANR/allocation failure, and no physical device acceptance remain. Do not relax the gate or merge/release #32. Next: matched-order original/isolated runs, use these stage/state/IPC metrics to distinguish host/guest scheduling from service-processing delay and original ANR; preserve unchanged acceptance.

Replay: install pinned Python package perfetto==0.60.0; run `python analyze.py recorder32-52005020356.zip > analysis.json`. The script verifies original and replay identities, trace clock and integrity, then queries exact lifecycle intervals. The report includes CPU2 Opus and in-app loop measurements as additional controls.
