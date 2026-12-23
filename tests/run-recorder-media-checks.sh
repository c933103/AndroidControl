#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
set -euo pipefail
package=org.androidcontrol.app
application_mode=${1:-manager}
media_mode=${2:-integration}
diagnostic_control=${4:-}
if [[ -n "$diagnostic_control" ]]; then
    [[ "$diagnostic_control" == kvm-control && "$media_mode" == integration \
      && "${3:-}" =~ ^[12]$ && "${RECORDER_EMULATOR_COMPARISON:-}" == "37.3.10-kvm${3}" \
      && "${RECORDER_DIAGNOSTIC_HOST_PRESSURE:-}" == 1 ]] || { echo 'Invalid isolated KVM control'; exit 1; }
    # The manager comparison remains unchanged. The settings-only Application
    # contrast is allowed solely on the existing scoped diagnostic branch.
    if [[ "$application_mode" != manager ]]; then
        [[ "$application_mode" == control && "${GITHUB_ACTIONS:-}" == true \
          && "${GITHUB_REPOSITORY:-}" == c933103/AndroidControl && "${GITHUB_EVENT_NAME:-}" == push \
          && "${GITHUB_REF:-}" == refs/heads/diagnostic/recorder32-kvm-scoped-acl \
          && "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${RUNNER_OS:-}" == Linux \
          && "${ImageOS:-}" == ubuntu24 && "${RUNNER_TEMP:-}" == /* \
          && "${RECORDER_KVM_ACL_SCOPE:-}" == recorder32-standard-ubuntu24 \
          && "${RECORDER_KVM_ACL_CPU:-}" == "${3:-}" && "${RECORDER_KVM_ACL_APPLICATION:-}" == control ]] \
            || { echo 'Invalid isolated KVM application contrast'; exit 1; }
    fi
fi
case "$media_mode" in
    integration) result_key=recorder_media ;;
    decoder-only) result_key=recorder_decoder_probe ;;
    *) echo 'Unsupported recorder media mode'; exit 1 ;;
esac
[[ "$media_mode" != decoder-only || "$application_mode" == manager ]] || { echo 'Decoder probe requires manager'; exit 1; }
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
python3 - "$sdk" "$media_mode" "$diagnostic_control" <<'ACCEL'
import json
from pathlib import Path
import sys
sdk, mode, *control_args = sys.argv[1:]
control = control_args[0] if control_args else ""
assert control in ("", "kvm-control") and len(control_args) <= 1
assert control != "kvm-control" or (mode == "integration" and sdk == "35")
assert mode in ('integration', 'decoder-only')
assert mode != 'decoder-only' or sdk == '35'
host, hypervisor = ('Linux', 'kvm') if mode == 'decoder-only' or control == 'kvm-control' else ('Darwin', 'hvf')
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
# Keep the unchanged install commands and failure status. The diagnostic
# lane now samples each install separately, before instrumentation can start.
# If installation fails, the media command must never launch or report PASS.
diagnostic_install() {
    local phase=$1 rc
    shift
    if python3 tests/recorder-host-pressure.py --out "$results/$phase-host-pressure.json" -- "$@"; then
        return 0
    else
        rc=$?
        python3 tests/recorder-install-witness.py "$phase" "$rc" "$results/$phase-witness.json" || true
        return "$rc"
    fi
}
if [[ "${RECORDER_DIAGNOSTIC_HOST_PRESSURE:-}" == 1 ]]; then
    diagnostic_install app-install adb install -r "${apps[0]}"
    diagnostic_install test-install adb install -r -t "${tests[0]}"
else
    adb install -r "${apps[0]}"
    adb install -r -t "${tests[0]}"
fi
adb shell pm list instrumentation | tee "$results/registered-instrumentation.txt"
grep -Fq "$runner" "$results/registered-instrumentation.txt"
status=0
# Explicit phase budgets: startup180s + execution180s, work360s/cleanup370s ceilings.
if [[ "${RECORDER_DIAGNOSTIC_HOST_PRESSURE:-}" == 1 ]]; then
    python3 tests/recorder-host-pressure.py --out "$results/host-pressure.json" -- \
        python3 tests/recorder-command.py "$package" "$media_mode" "$runner" || status=1
else
    python3 tests/recorder-command.py "$package" "$media_mode" "$runner" || status=1
fi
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
                valid = valid and cases[0].get('sha256') == 'a917896903bc7944cbb6b7c0eab6743c1fe6f99caefebd27d569ea79677d6bd1'
            else:
                expected_cases = [f'{codec}-{case}' for codec in ('aac', 'opus') for case in ('roundtrip-1', 'roundtrip-2', 'truncated', 'empty', 'mismatch')] + ['aac-unseekable-output-rejected']
                valid = valid and report.get('mode') == mode and report.get('passed') is True and [case.get('case') for case in report.get('cases', [])] == expected_cases
        else:
            assert (data.startswith(b'OggS') if name.endswith('.ogg') else data[4:8] == b'ftyp')
            if mode == 'decoder-only':
                assert len(data) == 7158 and hashlib.sha256(data).hexdigest() == 'a917896903bc7944cbb6b7c0eab6743c1fe6f99caefebd27d569ea79677d6bd1'
    except (OSError, ValueError, AssertionError):
        path.unlink(missing_ok=True)
        valid = False
raise SystemExit(0 if valid else 1)
VALIDATE
if [[ "$status" != 0 ]]; then
    # The original command status and media artifacts are already persisted.
    python3 tests/collect-recorder-anr.py "$runner_class" || true
fi
# Post-run only: do not change media acceptance or the measured timing window.
if [[ "$sdk" == 35 ]]; then
    if ! python3 tests/recorder-ccodec-identity.py "$results" > "$results/ccodec-identity.json.tmp"; then
        printf '{"schema":1,"status":"collector-failed"}\n' > "$results/ccodec-identity.json.tmp"
    fi
    mv "$results/ccodec-identity.json.tmp" "$results/ccodec-identity.json" || true
fi
exit "$status"

