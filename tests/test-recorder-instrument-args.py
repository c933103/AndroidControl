#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Exercise shell arguments and the diagnostic workflow selection, without adb."""
from pathlib import Path
import runpy
import os
import subprocess

source = Path(__file__).with_name('run-recorder-media-checks.sh').read_text()
setup = source.split('results=recorder-media-results', 1)[0]
command = source.split('python3 tests/recorder-command.py ', 1)[1].split(' || status=1', 1)[0]
assert 'instrument_args' not in source  # Bash 3 nounset rejects empty-array expansion.
assert 'startup180s + execution180s' in source
for application, mode, expected in (
    ('manager', 'integration', 'RecorderMediaInstrumentation'),
    ('control', 'integration', 'RecorderControlInstrumentation'),
    ('manager', 'decoder-only', 'RecorderMediaInstrumentation'),
    ('control', 'decoder-only', None),
    ('manager', 'invalid', None),
    ('invalid', 'integration', None),
):
    script = setup + '\nobserve() { printf "%s\\0" "$@"; }\nobserve ' + command
    result = subprocess.run(['bash', '-c', script, 'argument-fixture', application, mode],
                            capture_output=True, timeout=10)
    if expected is None:
        assert result.returncode != 0, (application, mode)
    else:
        assert result.returncode == 0, result.stderr.decode()
        words = result.stdout.split(b'\0')
        assert words == [b'org.androidcontrol.app',
                         mode.encode(), ('org.androidcontrol.app.test/org.androidcontrol.app.regression.' + expected).encode(), b''], words
    print('PASS instrument arguments', application, mode)
for profile, application, mode, cores, control, valid in (
    ('37.3.10-kvm1', 'manager', 'integration', '1', 'kvm-control', True),
    ('37.3.10-kvm2', 'manager', 'integration', '2', 'kvm-control', True),
    ('37.3.10-kvm2', 'manager', 'integration', '1', 'kvm-control', False),
    ('37.3.10-kvm2', 'control', 'integration', '2', 'kvm-control', False),
    ('37.3.10-kvm2', 'manager', 'decoder-only', '2', 'kvm-control', False),
    ('37.3.10-kvm2', 'manager', 'integration', '2', 'unknown', False),
):
    env = dict(os.environ, RECORDER_EMULATOR_COMPARISON=profile, RECORDER_DIAGNOSTIC_HOST_PRESSURE='1')
    result = subprocess.run(['bash', '-c', setup + '\ntrue', 'argument-fixture', application, mode, cores, control],
                            env=env, capture_output=True, timeout=10)
    assert (result.returncode == 0) == valid, (profile, application, mode, cores, control)
print('PASS isolated diagnostic application, mode, CPU and profile controls')
print(subprocess.check_output(['bash', '--version'], text=True).splitlines()[0])

# Validate the workflow before building or starting an emulator. A changed host
# must not silently select a paid runner or change the normal integration gates.
root = Path(__file__).resolve().parents[1]
workflow = (root / '.github/workflows/recorder-media.yml').read_text()
contract = runpy.run_path(str(root / 'tests/recorder-workflow-matrix.py'))
contract['validate_workflow'](workflow)
contract['negative_controls'](workflow)
print('PASS exact diagnostic selectors, pins and unchanged normal matrix')
