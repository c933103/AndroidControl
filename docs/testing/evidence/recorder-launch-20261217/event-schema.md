# AndroidControl #32: reject malformed startup event records

Evidence only; no PR, application, or workflow change. Prior diagnostic prototype: `ffe26c61933bc54e3266a586f682ccb97366c214`, parser blob `8d74c247229e5eb523e679cb593966e56c5c5e89`. Replay input: synthetic rows shaped according to Android 13 and 15 source. Original `am_proc_died` accepted missing, non-numeric, or surplus fields, and `am_kill` accepted absent or non-numeric Android 15 RSS and empty reasons. Malformed but newline-terminated rows could be wrongly attributed to a candidate pre-cleanup death. They are not evidence that this occurred in the historical capture.

[Android 13 event schemas](https://android.googlesource.com/platform/frameworks/base/+/android-13.0.0_r1/services/core/java/com/android/server/am/EventLogTags.logtags) and [Android 15 event schemas](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/android15-release/services/core/java/com/android/server/am/EventLogTags.logtags). Both versions have five death fields, including signed OOM adjustment and process state; API 35 adds trailing RSS to kill records. Reasons may contain commas as allowed by the rendered event string. Exact downloaded schema SHA256s: API 33 e3610a85fd593ee6c0e7446ec73e887e6d0741bbbde2654832968c17b2e50c91; API 35 a6b43a4333185676586a997f2caa0d2c6dade4e673aebba1d2f009a3b59e0d96.

Candidate passed 11 schema trials (original 4/11) and all 10 original fixture tests. API 33 callers must pass SDK 33; the evidence prototype defaults to 35 for old synthetic tests. Plain-text validation is not proof of complete Logcat capture, causal attribution, or that the recorder initialized. Live API 33 positive-control and API 35 startup capture remain required; no hosted run started.

Save the Python below as schema-replay.py next to the parser. Run python3 schema-replay.py with the old parser (expects failure), then apply the patch and rerun (expects pass). Existing fixture: python3 test-recorder-launch-events.py.

```diff
--- a/recorder-launch-events.py
+++ b/recorder-launch-events.py
@@ -13,12 +13,12 @@
 TAGS = ('am_proc_start', 'am_proc_died', 'am_kill')
 
 
-def correlate(data, *, begin_us, before_cleanup_us, user, uid, runner, capture_complete):
+def correlate(data, *, begin_us, before_cleanup_us, user, uid, runner, capture_complete, sdk=35):
     """Time bounds measured on guest, before launch and before any force-stop."""
     def result(status, **values):
         return dict(schema=1, status=status, **values)
 
-    if (capture_complete is not True or not isinstance(data, str) or len(data) > 524288
+    if (capture_complete is not True or not isinstance(data, str) or len(data) > 524288 or sdk not in (33, 35)
             or not data.endswith('\n') or runner not in RUNNERS or user < 0
             or uid // 100000 != user or not 0 < before_cleanup_us - begin_us <= 370_000_000):
         return result('incomplete')
@@ -38,12 +38,32 @@
         # Edges have uncertain order relative to the separate guest clock sample.
         if not begin_us <= tick <= before_cleanup_us:
             continue
-        fields = payload.split(',', 5)
-        name_index = 3 if tag == 'am_proc_start' else 2
-        minimum_fields = 6 if tag == 'am_proc_start' else 4
-        if len(fields) < minimum_fields:
-            return result('unparsed')
-        if not all(re.fullmatch(r'\d{1,9}', field) for field in fields[:name_index]):
+        # Unlike start/death, the kill reason is free-form and can
+        # contain commas. API 35 appends RSS; API 33 does not.
+        signed = r'-?\d+'
+        if tag == 'am_proc_start':
+            fields = payload.split(',', 5)
+            name_index = 3
+            valid = len(fields) == 6 and all(fields[3:])
+        elif tag == 'am_proc_died':
+            fields = payload.split(',')
+            name_index = 2
+            valid = (len(fields) == 5 and bool(fields[2])
+                     and all(re.fullmatch(signed, value) for value in fields[3:]))
+        else:
+            fields = payload.split(',', 4)
+            name_index = 2
+            valid = (len(fields) == 5 and bool(fields[2])
+                     and re.fullmatch(signed, fields[3]) is not None)
+            if valid and sdk == 35:
+                suffix = fields[4].rsplit(',', 1)
+                valid = (len(suffix) == 2 and bool(suffix[0].strip())
+                         and re.fullmatch(signed, suffix[1]) is not None)
+                if valid:
+                    fields[4:] = suffix
+            elif valid:
+                valid = bool(fields[4].strip())
+        if not valid or not all(re.fullmatch(r'\d{1,9}', field) for field in fields[:name_index]):
             return result('unparsed')
         events.append((tick, tag, int(fields[0]), int(fields[1]), fields[name_index], fields))
     starts = [e for e in events if e[2] == user and e[1] == 'am_proc_start'
```

```python
#!/usr/bin/env python3
from pathlib import Path
import runpy
import sys
base = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name('recorder-launch-events.py')
ref = runpy.run_path(str(base))
START = '1760000000.100000  700  701 I am_proc_start: [0,44,10213,org.androidcontrol.app,added application,org.androidcontrol.app]\n'
DEATH = '1760000000.200000  700  701 I am_proc_died: [0,44,org.androidcontrol.app,-700,2]\n'
KILL = '1760000000.170000  700  701 I am_kill: [0,44,org.androidcontrol.app,-700,reclaim, memory pressure'
good = 'candidate-died-before-cleanup'
cases = [
 (33,'correct died with negative oomAdj', DEATH,good),
 (35,'correct died with negative oomAdj', DEATH,good),
 (35,'truncated died',DEATH.replace(',-700,2',',-700'),'unparsed'),
 (33,'empty died OomAdj',DEATH.replace('-700',''),'unparsed'),
 (35,'bad died ProcState',DEATH.replace(',2]',',bad]'),'unparsed'),
 (35,'overlong died',DEATH.replace(',2]',',2,4]'),'unparsed'),
 (33,'API 33 kill with comma in reason',KILL+']\n'+DEATH,good),
 (35,'API 35 kill with comma in reason',KILL+',1200]\n'+DEATH,good),
 (35,'API 35 kill missing RSS suffix',KILL+']\n'+DEATH,'unparsed'),
 (35,'API 35 kill malformed RSS',KILL+',bad]\n'+DEATH,'unparsed'),
 (35,'API 35 kill empty reason',KILL.split(',reclaim')[0]+',,1200]\n'+DEATH,'unparsed'),
]
fail=0
for sdk, title, msg, expect in cases:
    kwargs=dict(begin_us=1760000000010000,before_cleanup_us=1760000000300000,user=0,uid=10213,runner=ref['RUNNERS'][0],capture_complete=True)
    if 'sdk' in (ref['correlate'].__kwdefaults__ or {}):
        kwargs['sdk'] = sdk
    x=ref['correlate'](START+msg,**kwargs)['status']
    print(f'API {sdk}: {title}: {x} (expected {expect})')
    fail += (x != expect)
print(f'{len(cases)-fail}/{len(cases)} conform')
raise SystemExit(bool(fail))
```

```text
Before:
API 33: correct died with negative oomAdj: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: correct died with negative oomAdj: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: truncated died: candidate-died-before-cleanup (expected unparsed)
API 33: empty died OomAdj: candidate-died-before-cleanup (expected unparsed)
API 35: bad died ProcState: candidate-died-before-cleanup (expected unparsed)
API 35: overlong died: candidate-died-before-cleanup (expected unparsed)
API 33: API 33 kill with comma in reason: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: API 35 kill with comma in reason: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: API 35 kill missing RSS suffix: candidate-died-before-cleanup (expected unparsed)
API 35: API 35 kill malformed RSS: candidate-died-before-cleanup (expected unparsed)
API 35: API 35 kill empty reason: candidate-died-before-cleanup (expected unparsed)
4/11 conform

After:
API 33: correct died with negative oomAdj: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: correct died with negative oomAdj: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: truncated died: unparsed (expected unparsed)
API 33: empty died OomAdj: unparsed (expected unparsed)
API 35: bad died ProcState: unparsed (expected unparsed)
API 35: overlong died: unparsed (expected unparsed)
API 33: API 33 kill with comma in reason: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: API 35 kill with comma in reason: candidate-died-before-cleanup (expected candidate-died-before-cleanup)
API 35: API 35 kill missing RSS suffix: unparsed (expected unparsed)
API 35: API 35 kill malformed RSS: unparsed (expected unparsed)
API 35: API 35 kill empty reason: unparsed (expected unparsed)
11/11 conform
```
