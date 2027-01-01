# AndroidControl #32: untraced allocation and status replay

[53136937651](https://github.com/c933103/AndroidControl/actions/runs/53136937651) at ef2dc83341dffec7e0af96263adb5413faccc891 installed the same API 35 revision-9 emulator image in 39.993 seconds. This was the fresh untraced single-vCPU diagnostic, not an app run on the new PR revision. APK identities, integration 6f5d142ecfe6601a9f8f587c696be4cef63143f7, emulator revision, CPU topology, renderer, package installation, instrumentation registration, time limits, identity and original status were checked. Both one-vCPU failure ZIPs were verified against Actions digests, sizes and all 96 CRCs. Only synthetic test input, no user media.

| Offset in ms after AAC encoder allocation log | New untraced (18401281902) | Prior traced (18397742955) |
|---|---:|---:|
| Component created | 1912 | 2294 |
| Read media type | 2036 | 2418 |
| Allocation watchdog | 3311 | 3516 |
| First BAD_INDEX query log | 3382 | 4451 |
| Released-state configure error | 5062 | 5806 |

The warning precedes that query log by 71 vs 935 ms. It is not evidence that BAD_INDEX caused the release. Neither queued audio or completed any media test. The untraced case excludes tracing as a necessary condition for this failure, not as a timing influence. The new guest recorded no aggregate idle-counter change over the observed 232.38 s sample span and separately during the 10.18 s pre-command observation. These intervals are not a single continuous recording. Neither has a matching invalid-start 13/13 record. Both show 10/21; this is not interpreted as a person stopping the app. The older 13/13 predicate remains unknown.

## Reproduction

With Python 3.10+, run from this directory. The four earlier GitHub ZIPs are from [53129438046](https://github.com/c933103/AndroidControl/actions/runs/53129438046); 18401281902 is the new fifth artifact. Save each as ARTIFACT_NUMBER.zip. Archives are subject to GitHub retention. Both readers are taken from the named immutable commits, not a mutable branch. No adb is used in the replay; it synchronously feeds the captured bytes through the actual supervisor with original test identity, a stand-in child and recorded cleanup result. This reproduces classification, not guest timing or a new install.

    sha256sum -c SHA256SUMS
    python3 verify.py
    git show dc8072a67a0cb07dffe546fc96f410d5de6564ca:tests/recorder-command.py > old.py
    git show 1d384cffd56a79bb387e8c7023b21354ad79941f:tests/recorder-command.py > fixed.py
    python3 reclassify.py > replay.txt && cmp result.txt replay.txt
    ln -s 18401281902.zip 10.zip
    ln -s 18397742955.zip 11.zip
    for k in 10 11; do python3 replay.py "$k" > "$k.replay" && cmp "$k.json" "$k.replay" || exit 1; done

Result columns are artifact, original outcome, corrected outcome and unchanged process exit. The corrected PR test-merge bba34af12eaab05ad263c84cfbd6964948e5b99a (tree d9a0e8338f2dfa468d0d4fc5cd940e916e353e0e) passed all nine local Python host suites. Its push workflow failed ordinary KVM access preflight before a decoder test. No change to the pass gate or claim of media acceptance.
