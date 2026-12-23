# AndroidControl #32: guest scheduler/Binder qualification

Hosted push [51443639860](https://github.com/c933103/AndroidControl/actions/runs/51443639860) at exact
`3e3b0f49b8f7a225698a0be67c47ef81ad7a4608`, emulator 37.3.10.0 build
16970787, API35 r9 and API33 r17, macOS Intel HVF, one online CPU.
All original zip bytes verified against Actions artifact API SHA-256 and
CRC; preserved here before expiry:

| Artifact | identity | Result |
|---|---|---|
| 17713165159 | f2aadddadfcfd4dfc853675f99493c8d11658848ef62109385949201f91cb180 | API35 control trace off, 32 inputs/29 media packets, no EOS, encoder timeout |
| 17713116199 | ac76889b695d417ee92359ee983f08956507cbe986bb8340e5f46f73ac739b4d | API35 control trace on, allocation watchdog then Released-before-configure; zero PCM |
| 17711118684 | 554d111332f043d14bfdf61b407564640500cedde438eaddd4cd2e42ff6f1855 | API33 manager trace on, original gate passed |

Both API35 failure receipts preserve exit 1 and bounded non-timeout cleanup.
API33 positive is a different version and manager app, not an isolated
version-only comparison. Tracing may perturb timing; failures differ, so
do not infer it is harmless or causes the failure. Earlier same-image Linux
one-vCPU manager/control passed: [51376309647](https://github.com/c933103/AndroidControl/actions/runs/51376309647).
No change to original PR gate.

## Qualification
Official Perfetto Trace Processor v60.0-94182a3dc, release ZIP SHA-256
62c848fba22e66fb870e2832f697ba0a6a7ce91305b2b16454dadf20051d8e10.
Both extracted trace hashes match their own receipts:
API35 f34611c7641d178ae0afba6a081d24845962e11adac70ccec1111b9367102921,
API33 74c53b11fef1db87f7f26edc4f6969ece03dcefbddeeb4be4eb96f29fd9a85ac.
Trace bounds 801.701370–849.078543 and 639.512338–733.412487 seconds
cover allocation, BOOTTIME snapshots equal trace time; 56,515 and
106,350 sched slices. ftrace overrun/drop, trace-writer and sequence loss
counters report no nonzero values. Both emit config_write_into_file_no_flush
warning; no claim of all possible loss absence. Add a bounded flush period
in a subsequent diagnostic, verify traces independently.

API35 app PID 2752, codec loop TID 2933, watchdog TID 2936, software codec
PID 503, HIDL service PID 372. CCodec log allocation begins 831.720 s,
watchdog fires 835.081 s, Java create returns 836.125 s.
3,361 ms window: loop runnable R=1902.680 ms, R+=435.020 ms, Running 38.359
ms, Sleeping 984.941 ms; unambiguous **69.55% ready but not executing**,
1.14% executing. On this sole measured guest CPU, system_server used
863.881 ms, all app threads 43.073 ms, media.swcodec 27.209 ms,
traced_probes 52.122 ms and traced 7.369 ms. Never identify a host thread
as vCPU from these guest events.

58 completed synchronous transactions from that codec thread wholly inside
the window took 3098.814 ms elapsed; server receive-to-reply slices sum
14.751 ms (not server CPU). Subtotals: 35 software-codec transactions
2330.319 ms vs 11.171 ms service slices; 13 goldfish service 659.554 ms vs
1.921 ms; 10 hwservicemanager 108.941 vs 1.659 ms. These totals overlap
scheduler readiness measures and must not be added to them.
Slowest transaction id 7936: 319.335 ms, service slice 0.159 ms.
Before receive, server thread ready 80.271/80.403 ms; after reply,
client ready 238.641/238.773 ms. This localizes delay to dispatch and
resumption, not a single long-running codec computation.

API33 manager app PID2204, first MediaCodec_loop TID2374, 681.293–681.798 s
window (first scheduled loop event to Java creation return). 70 completed
sync calls 142.106 ms, server slices 44.838 ms; ready 351.094 ms, running
89.537 ms out of 505 ms. App total 161.617 ms, system_server 62.406 ms.
Not duration-matched; scope and CPU load differ. Both images show busy
guest core during those intervals. In failing trace, system/background
work receives much of the available CPU; codec and Binder threads wait
while runnable. Guest scheduler pressure is a demonstrated cause of
observed allocation delay, but host HVF mechanism and trace-off failure
phase are not identified.

## Next discriminating change
Keep watchdog, app and gate intact. On qualified disposable Linux runner,
collect the same guest trace from the exact pinned API35 settings-only control
(one and two vCPUs), with flush period and trace-off controls; compare
ready-time/receive/reply attribution, not merely host CPU. On macOS use
a bounded guest readiness observation of scheduler demand before the original
command and compare exact traced/untraced repeat; do not disable system
services or relax deadlines. Investigate normal test infrastructure routing
to the already-qualified scoped Linux KVM without claiming HVF support.
This is evidence only, no PR merge, release or acceptance override.
