#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
package=org.androidcontrol.app
application_mode=${1:-manager}
media_mode=${2:-integration}
case "$media_mode" in
    integration) result_key=recorder_media ;;
    decoder-only) result_key=recorder_decoder_probe ;;
    *) echo 'Unsupported recorder media mode'; exit 1 ;;
esac
hvf_probe=${RECORDER_HVF_DECODER_PROBE:-0}
[[ "$hvf_probe" == 0 || ( "$hvf_probe" == 1 && "$media_mode" == decoder-only && "$application_mode" == control ) ]] || { echo 'Invalid HVF decoder diagnostic mode'; exit 1; }
[[ "$media_mode" != decoder-only || "$application_mode" == manager || "$hvf_probe" == 1 ]] || { echo 'Decoder probe requires manager'; exit 1; }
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
python3 - "$sdk" "$media_mode" "$hvf_probe" <<'ACCEL'
import json
from pathlib import Path
import sys
sdk, mode, hvf_probe = sys.argv[1:]
assert mode in ('integration', 'decoder-only')
assert mode != 'decoder-only' or sdk == '35'
host, hypervisor = ('Linux', 'kvm') if mode == 'decoder-only' and hvf_probe == '0' else ('Darwin', 'hvf')
capability = json.loads(Path('recorder-media-results/acceleration.json').read_text())
assert (capability.get('usable') is True and capability.get('required') is True
        and capability.get('requestedMode') == 'on' and capability.get('requestedApi') == sdk
        and capability.get('hostSystem') == host and capability.get('hypervisor') == hypervisor
        and capability.get('hostArch') == 'x86_64'), 'Synthetic-media acceleration not verified for installed API'
ACCEL
# Fail closed before media if exact package/guest identity cannot be retained.
python3 tests/recorder-runtime-identity.py "$sdk" "${3:-1}"
shopt -s nullglob
apps=(manager/build/outputs/apk/debug/*.apk)
tests=(manager/build/outputs/apk/androidTest/debug/*.apk)
[[ ${#apps[@]} == 1 && ${#tests[@]} == 1 ]]
adb install -r "${apps[0]}"
adb install -r -t "${tests[0]}"
adb shell pm list instrumentation | tee "$results/registered-instrumentation.txt"
grep -Fq "$runner" "$results/registered-instrumentation.txt"
status=0
# Explicit phase budgets: startup180s + execution180s, work360s/cleanup370s ceilings.
python3 tests/recorder-command.py "$package" "$media_mode" "$runner" || status=1
grep -Fxq "INSTRUMENTATION_RESULT: $result_key=PASS" "$results/instrumentation.txt" || status=1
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
        adb logcat --pid="$pid" -d -v threadtime -v monotonic -t 300 -s MediaCodec CCodec CCodecConfig Codec2Client > "$results/app-codec.txt" || true
    fi
fi
names=(report.json aac-1.m4a aac-2.m4a opus-1.ogg opus-2.ogg)
if [[ "$media_mode" == decoder-only ]]; then names=(report.json decoder-input.m4a); fi
for name in "${names[@]}"; do
    if ! adb exec-out run-as "$package" cat "cache/recorder-media/$name" > "$results/$name"; then
        rm -f "$results/$name"
        status=1
    fi
    [[ -s "$results/$name" ]] || status=1
done
# adb exec-out can return zero while remote cat prints an error: validate bytes,
# not only command status, so missing artifacts cannot masquerade as audio/JSON.
python3 - "$media_mode" <<'VALIDATE' || status=1
import json
import hashlib
import sys
from pathlib import Path
mode = sys.argv[1]
assert mode in ('integration', 'decoder-only')
root = Path('recorder-media-results')
valid = True
names = ('report.json', 'decoder-input.m4a') if mode == 'decoder-only' else ('report.json', 'aac-1.m4a', 'aac-2.m4a', 'opus-1.ogg', 'opus-2.ogg')
for name in names:
    path = root / name
    try:
        data = path.read_bytes()
        if name == 'report.json':
            report = json.loads(data)
            # Acceptance failure is not malformed-artifact handling. Keep valid
            # failure/partial/stale reports as evidence, while failing the lane.
            try:
                receipt = json.loads((root / 'media-command.json').read_text())
                accepted = (receipt.get('exitCode') == 0 and receipt.get('finalPassVerified') is True
                    and receipt.get('cleanup') == 'stopped-and-absent' and receipt.get('totalCeilingAdhered') is True
                    and report.get('runNonce') == receipt['nonce'] and report.get('pid') == receipt['pid'])
            except (OSError, ValueError, KeyError, AttributeError, TypeError):
                accepted = False
            valid = valid and accepted
            if mode == 'decoder-only':
                valid = valid and report.get('mode') == mode and report.get('probePassed') is True and 'passed' not in report
                cases = report.get('cases', [])
                valid = valid and len(cases) == 1 and cases[0].get('case') == 'aac-decoder-probe'
                valid = valid and cases[0].get('sha256') == '9c823a7941ede011648f06c9646154c7e2c5d617e076766b22675ad50f73c059'
            else:
                expected_cases = [f'{codec}-{case}' for codec in ('aac', 'opus') for case in ('roundtrip-1', 'roundtrip-2', 'truncated', 'empty', 'mismatch')] + ['aac-unseekable-output-rejected']
                valid = valid and report.get('mode') == mode and report.get('passed') is True and [case.get('case') for case in report.get('cases', [])] == expected_cases
        else:
            assert (data.startswith(b'OggS') if name.endswith('.ogg') else data[4:8] == b'ftyp')
            if mode == 'decoder-only':
                assert len(data) == 7158 and hashlib.sha256(data).hexdigest() == '9c823a7941ede011648f06c9646154c7e2c5d617e076766b22675ad50f73c059'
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

