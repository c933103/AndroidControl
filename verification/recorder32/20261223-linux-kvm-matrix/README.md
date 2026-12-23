# Android 15 matched Linux KVM synthetic-media matrix, 2026-12-23

Exact diagnostic head: `72d872787b6d8fa330226c7d40c26ba6e2c713e6`, [run 51462550986](https://github.com/c933103/AndroidControl/actions/runs/51462550986). Eight ZIPs downloaded and SHA-256 compared to Actions artifact metadata before extraction. The eight genuine installed reports passed all 11 cases (88 total); the 32 decoded media cases reached input/output EOS, with AAC 47,104 and Opus 48,648 frames per file and file SHA-256 matching the reports. All eight had actual image revision 9, Android 15 build 12960925, emulator 37.3.10, requested guest CPU counts and original ACL restored with access revocation verified. The distinct manager/control runners and trace on/off each passed with both 1 and 2 guest CPUs. No actual call, production recorder service, physical handset or macOS HVF acceptance is implied.

| Guest CPUs | Lane | Trace | Full lifecycle ms | AAC encoder allocation ms |
|---:|---|---|---:|---:|
| 1 | control | off | 7778 | 85 |
| 1 | control | on | 2700 | 73 |
| 1 | manager | off | 6528 | 44 |
| 1 | manager | on | 6256 | 32 |
| 2 | control | off | 4713 | 73 |
| 2 | control | on | 3299 | 95 |
| 2 | manager | off | 1703 | 99 |
| 2 | manager | on | 3063 | 95 |

Four traces independently matched the reported SHA and contained scheduler data at all 16 decoder-create windows. AAC encoder allocation 32–99 ms on KVM does not reproduce the earlier HVF watchdog failure. The 1-CPU KVM lane works, so *one guest CPU by itself* is not a sufficient reproduction condition. Two CPUs improved three of four matched runtime comparisons; one sample per cell, host differences and trace perturbation preclude a causal speed claim. The 4 trace-on results support comparison, not attribution of the original host bottleneck. Decoder create durations 6.11–69.33 ms. For first AAC decoder creation, the 1-CPU traces show runnable wait ~5.47/8.76 ms, versus 0.10/5.63 ms with two CPUs (control/manager), with variable sleeping time rather than a uniform CPU-load effect. Preserve original wait budgets and acceptance criteria.

Next: isolate HVF versus KVM using corresponding pinned manager/control reports and phase-resolved guest scheduler data, rather than changing timeouts or asserting the application or host is conclusively at fault. Use repeated runs where needed. Evidence only; no release/merge.
