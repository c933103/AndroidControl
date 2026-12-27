# Recorder #32: matched one/two-vCPU original-test crossover, 2026-12-27 09:10 UTC

Source exact diagnostic head 7a3f994439a614e900bc176e5abac74665281f73; original integration 6f5d142ecfe6601a9f8f587c696be4cef63143f7, hosted Intel macOS HVF, emulator 37.3.10, Google APIs API35 x86_64 rev9, same signed app/test APKs. Run [52076145401](https://github.com/c933103/AndroidControl/actions/runs/52076145401), actual artifact 17967155019, bytes 3050300, SHA256 c23171c5684d99f2a4ea36a20411c8c4f243d328905c522d2c4a0ac0f54191d0. Archive CRC and all extracted file bytes verified.

| Arm | vCPU | post-idle trace | original cases complete | Original result |
| --- | ---: | --- | ---: | --- |
| 1 | 1 | off | 5/11 | Opus encoder configure after component released; AAC completed |
| 2 | 2 | on | 11/11 | pass |
| 3 | 1 | on | 0/11 | AAC encoder loop timeout; 14400/48000 frames, 13 media packets, no EOS |
| 4 | 2 | off | 11/11 | pass |

The trace factor alone is insufficient to explain the result. Exact trace SHA, PID/nonce, guest BOOTTIME mapping, range and no reported loss/error counters were verified on arms 2/3. In the same lifecycle AAC encode window, arm 3 was 21.2 s, with 5.5256 CPU seconds scheduled to kswapd0, 8.5329 s Instrumentation runnable/preempted and 0.9376 s running; arm 2 was 11.703 s with zero kswapd CPU, 5.086 s caller runnable/preempted and 1.4734 s running. Arm 3 also ran kswapd 1.4552 s during create/configure and 0.9714 s in the next 10 s; arm 2 zero in all three observed windows. MediaCodec loop summed 6.691 s across 16 fully contained sync Binder transactions to media.swcodec (max 1.197 s) in failed arm vs 1.848 s across 52 (max 193 ms) in passing arm. Binder sums are not exclusive critical-path wall attribution. These observations suggest pressure-associated competition; they do not establish whether RAM capacity, guest CPU scheduling, trace overhead, or another factor is sufficient to cause failure. The old trace did not sample MemTotal/PSI/vmstat.

Next diagnostic: four fresh one-vCPU arms in default/4096 MB/4096 MB/default order, same trace ON post-idle, original test and 15s watchdog untouched. Memory is the changed treatment; guest MemTotal must positively distinguish both pairs (>512MiB gap and 3500–4096MiB usable expanded), and original 11 checks remain authoritative. Add only numeric proc memory/counters/PSI to existing 10-second read-only ADB sampler; preserve unavailable/empty/truncated signals. No host or app configuration other than emulator startup RAM. Android emulator command reference: https://developer.android.com/studio/run/emulator-commandline#common.

Reproduction: download exact original artifact into this folder as result.zip, check digest above, unzip into data/. Run python analysis.py and python pressure.py using Perfetto Python 0.60 and its trace processor. test_pair_sample.py exercises the exact embedded sampler retained here as pair-sample.py. Local 10 parser controls, YAML and shell/embedded Python syntax verified. New hosted evidence pending. No app release or physical device claim.
