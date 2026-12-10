#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
# Only the exact diagnostic workflow invokes this wrapper. A partial result
# remains a failure. Normal integration and existing KVM lanes are unchanged.
set -euo pipefail
[[ -d recorder-media-results && ! -e recorder-pair-results ]]
mkdir recorder-pair-results
cp recorder-media-results/acceleration.json recorder-pair-results/acceleration.json
run_arm() {
    local mode=$1 status=0
    mkdir -p recorder-media-results
    cp recorder-pair-results/acceleration.json recorder-media-results/acceleration.json
    RECORDER_HVF_DECODER_PROBE="$2" bash tests/run-recorder-media-checks.sh control "$mode" 1 || status=$?
    mv recorder-media-results "recorder-pair-results/$mode"
    local state pid_code=0
    state=$(adb shell pidof org.androidcontrol.app 2>&1) || pid_code=$?
    printf '%s\n' "$status" > "recorder-pair-results/$mode/status.txt"
    [[ "$pid_code" == 1 && -z "$state" ]] || { echo 'Cannot verify a fresh application process for the next arm'; return 1; }
}
run_arm decoder-only 1
run_arm integration 0
cmp recorder-pair-results/decoder-only/runtime-identity.json recorder-pair-results/integration/runtime-identity.json
test "$(cat recorder-pair-results/decoder-only/status.txt)" = 0
test "$(cat recorder-pair-results/integration/status.txt)" = 0
