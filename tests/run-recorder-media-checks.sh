#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
package=org.androidcontrol.app
application_mode=${1:-manager}
case "$application_mode" in
    manager) runner_class=RecorderMediaInstrumentation ;;
    control) runner_class=RecorderControlInstrumentation ;;
    *) echo 'Unsupported application control mode'; exit 1 ;;
esac
runner="$package.test/org.androidcontrol.app.regression.$runner_class"
results=recorder-media-results
mkdir -p "$results"
[[ "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" == 1 ]] || { echo 'Emulator required'; exit 1; }
sdk=$(adb shell getprop ro.build.version.sdk | tr -d '\r')
[[ "$sdk" == 33 || "$sdk" == 35 ]] || { echo "Unsupported test API: $sdk"; exit 1; }
python3 - "$sdk" <<'ACCEL'
import json
from pathlib import Path
import sys
capability = json.loads(Path('recorder-media-results/acceleration.json').read_text())
import os
import platform
linux = os.environ.get('RECORDER_LINUX_DIAGNOSTIC') == '1'
target = 'Linux' if linux else 'Darwin'
assert (capability.get('usable') is True and capability.get('required') is True
        and capability.get('requestedMode') == 'on' and capability.get('requestedApi') == sys.argv[1]
        and capability.get('hostSystem') == target and capability.get('hostArch') == 'x86_64'
        and (not linux or (sys.argv[1] == '35' and platform.system() == 'Linux'
                           and platform.machine() == 'x86_64'
                           and capability.get('diagnosticOnly') is True
                           and capability.get('expectedHypervisor') == 'KVM'))), 'Synthetic-media acceleration not verified for installed API'
ACCEL
shopt -s nullglob
apps=(manager/build/outputs/apk/debug/*.apk)
tests=(manager/build/outputs/apk/androidTest/debug/*.apk)
[[ ${#apps[@]} == 1 && ${#tests[@]} == 1 ]]
adb install -r "${apps[0]}"
adb install -r -t "${tests[0]}"
adb shell pm list instrumentation | tee "$results/registered-instrumentation.txt"
grep -Fq "$runner" "$results/registered-instrumentation.txt"
status=0
# Android can terminate the process before our runner reports a PID. Capture the
# guest clock only on the fresh API35 application-control lane.
startup_clock=
if [[ "$sdk" == 35 && "$application_mode" == control ]]; then
    startup_clock=$(adb shell date '+%s%z' | tr -d '\r') || startup_clock=
fi
if [[ "${RECORDER_QUEUE_TRACE:-0}" == 1 && "$sdk" == 35 ]]; then
    python3 tests/recorder-perfetto/collect.py "$results" adb shell am instrument -w "$runner" 2>&1 | tee "$results/instrumentation.txt" || status=1
else
python3 -c 'import subprocess, sys
try:
    result = subprocess.run(sys.argv[1:], timeout=180)
except subprocess.TimeoutExpired:
    code, timed_out = 124, True
else:
    code, timed_out = result.returncode, False
import json
from pathlib import Path
Path("recorder-media-results/media-command.json").write_text(json.dumps(dict(exitCode=code, timedOut=timed_out)) + "\n")
sys.exit(code)
' adb shell am instrument -w "$runner" 2>&1 | tee "$results/instrumentation.txt" || status=1
fi
grep -q '^INSTRUMENTATION_RESULT: recorder_media=PASS' "$results/instrumentation.txt" || status=1
if [[ "$application_mode" == control ]]; then expected_application=org.androidcontrol.app.regression.RecorderControlApplication
else expected_application=org.androidcontrol.app.ShizukuApplication; fi
grep -Fxq "INSTRUMENTATION_STATUS: recorder_application_class=$expected_application" "$results/instrumentation.txt" || status=1
if [[ "$status" != 0 ]]; then
    adb logcat -b crash -d -v brief -t 200 | python3 tests/filter-recorder-crash.py > "$results/app-crash.txt" || true
    pid=$(sed -n 's/^INSTRUMENTATION_STATUS: recorder_media_pid=//p' "$results/instrumentation.txt" | head -n 1 | tr -d '\r')
    started_ms=$(sed -n 's/^INSTRUMENTATION_STATUS: recorder_media_started_ms=//p' "$results/instrumentation.txt" | head -n 1 | tr -d '\r')
    if [[ "$pid" =~ ^[0-9]+$ ]]; then
        if [[ "$started_ms" =~ ^[0-9]+$ ]]; then
            python3 tests/recorder-exit-info.py "$pid" "$started_ms" > "$results/app-exit-info.json" || true
        fi
        adb logcat --pid="$pid" -d -v brief -t 300 -s MediaCodec CCodec CCodecConfig Codec2Client > "$results/app-codec.txt" || true
    elif [[ "$startup_clock" =~ ^[0-9]+[+-][0-9]{4}$ ]] &&
        grep -Fxq 'INSTRUMENTATION_RESULT: shortMsg=Process crashed.' "$results/instrumentation.txt"; then
        python3 tests/recorder-exit-info.py --startup "$startup_clock" > "$results/app-startup-exit-info.json" || true
    fi
fi
for name in report.json aac-1.m4a aac-2.m4a opus-1.ogg opus-2.ogg; do
    if ! adb exec-out run-as "$package" cat "cache/recorder-media/$name" > "$results/$name"; then
        rm -f "$results/$name"
        status=1
    fi
    [[ -s "$results/$name" ]] || status=1
done
# adb exec-out can return zero while remote cat prints an error: validate bytes,
# not only command status, so missing artifacts cannot masquerade as audio/JSON.
python3 - <<'VALIDATE' || status=1
import json
from pathlib import Path
root = Path('recorder-media-results')
valid = True
for name in ('report.json', 'aac-1.m4a', 'aac-2.m4a', 'opus-1.ogg', 'opus-2.ogg'):
    path = root / name
    try:
        data = path.read_bytes()
        if name == 'report.json':
            report = json.loads(data)
            valid = valid and report.get('passed') is True and len(report.get('cases', [])) == 11
        else:
            assert (data.startswith(b'OggS') if name.endswith('.ogg') else data[4:8] == b'ftyp')
    except (OSError, ValueError, AssertionError):
        path.unlink(missing_ok=True)
        valid = False
raise SystemExit(0 if valid else 1)
VALIDATE
if [[ "$status" != 0 ]]; then
    # The original command status and media artifacts are already persisted.
    python3 tests/collect-recorder-anr.py "$runner_class" || true
fi
exit "$status"
