# AndroidControl #32: original failure scope and early-process identity diagnostic

Evidence from GitHub Actions run 52028876805 at diagnostic head
51090e314ba3abe4e43f1c3d312147eec5b6fc6b. Source artifacts privately retained
and verified in the preceding slot; no raw global logs included here.
The artifacts are from Android API 35 x86_64 Google APIs, emulator 37.3.10,
HVF; not a physical device. Neither one-vCPU run passed.

The first-1 original PID 4208's decoder allocation worker TID 4524 logged
media type at guest monotonic 1043.356 s, watchdog at 1045.737 s, later
configuration query at 1047.797 s, and subsequent configure in Released state.
The 4.441 s between the media-type and first query marker is compared with
0.445/0.985 s for first AAC decoder in the two two-vCPU controls. Its final
10-second machine-wide sampler interval overlapped the watchdog and accounted
43.36 ticks/guest-second. This was not per-thread observation; the last sample
was before the query marker, so it cannot localize what occupied the gap.
The caller scheduler accounted only 37.9 ms CPU and 264.9 ms ready-queue wait
in 6.2306 s, leaving 5.928 s of its window not attributed by those two counters.
Do not label that remainder Binder or a single worker wait.

In Android 15 initial release reference sources (not asserted exact
installed Codec2 module build), CCodec allocation initializes configuration and
queries it before reporting allocated; CCodecConfig::initialize follows the
media-type log with querySupportedParams, reflection, mapping/subscription setup,
then queryConfiguration issues a may-block query. CCodec watchdog applies fatal
error/release. Therefore the observed gap encompasses several different
operations, not necessarily one slow query.
References:
https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-15.0.0_r1/media/codec2/sfplugin/CCodec.cpp
SHA256 0328af54cc6292445dea7dcbec005e13076d25c5a121891202b423d5f94d6908
https://android.googlesource.com/platform/frameworks/av/+/refs/tags/android-15.0.0_r1/media/codec2/sfplugin/CCodecConfig.cpp
SHA256 56857c3bf4ec716e337423d67a92f2f6cf0b517aa9dcfcf575bff6a1ab00a603

The other one-vCPU original ends with Process crashed without application
runner PID or stage. No retrospective process identity is established.
recorder-premarker.py provides optional pre/post bounded exact-package
event-log identity capture for the disposable hosted API35 guest, only on the
existing diagnostic branch. It retains no raw event logs, exception messages,
paths, or unrelated process data. It checks unique target process start,
application identity, clock/boot continuity, original command nonce/times and
cleanup, and distinguishes observed process death from an explicit crash or
ANR event. A bounded log can omit events, and unique time-window binding is not
the same as the app's own nonce marker. Unknown stays unknown. The pre/post guest
query is opt-in and the original command and acceptance verdict are unchanged.
AOSP Android 15 startInstrumentation calls addAppLocked with the added-
application hosting type; API35 event schema confirms process start/bound/died
and crash fields:
https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android15-release/services/core/java/com/android/server/am/ActivityManagerService.java
https://android.googlesource.com/platform/prebuilts/fullsdk/sources/+/refs/heads/main/android-35/com/android/server/am/EventLogTags.java

Run python test_premarker.py. The exact previously failed command receipt and
instrumentation output are real; event-log rows in tests are synthetic.
No new hosted/emulator run or installed-test acceptance claimed; shell hook
checked by bash -n. Integrate only on diagnostic branch after review, run the
same APK comparisons with/without instrumentation capture and retain original
unmodified acceptance. Next distinct test: use a trace-on-original diagnostic
arm with matched untraced original controls to bind the actual allocation
worker and service wake/transaction intervals; the prior replay traced an
alternate encoder failure and is not evidence for this decoder event.
