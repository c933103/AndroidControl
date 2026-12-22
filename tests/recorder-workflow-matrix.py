# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""One exact structural contract for the recorder's diagnostic and normal lanes."""
import json
import re


def row(api, runner, application, mode, suffix=''):
    return dict(api=api, runner=runner, application=application, mode=mode,
                **{'acceleration-options': '-accel on', 'artifact-suffix': suffix})


HVF = 'refs/heads/diagnostic/recorder32-hvf-ccodec-identity'
KVM = 'refs/heads/diagnostic/recorder-aac-decode-832ac432'
NORMAL = [row(33, 'macos-15-intel', 'manager', 'integration'),
          row(35, 'macos-15-intel', 'manager', 'integration'),
          row(35, 'macos-15-intel', 'control', 'integration', '-application-control')]
DIAGNOSTICS = [
    (HVF, [row(35, 'macos-26-intel', 'manager', 'integration', '-ccodec-identity-macos26')]),
    (KVM, [row(35, 'ubuntu-26.04', 'manager', 'decoder-only', '-decoder-only-ubuntu-26.04')]),
]


def validate_workflow(workflow):
    matrix = workflow.split('include: >-', 1)[1].split('    runs-on:', 1)[0].strip()
    expression = re.fullmatch(
        r"\$\{\{\s*fromJSON\((.*?)\)\s*\}\}", matrix, re.S)
    assert expression, 'unexpected matrix expression'
    remaining = expression[1].strip()
    for branch, expected in DIAGNOSTICS:
        match = re.match(r"github\.ref == '([^']+)'\s*&&\s*'(\[.*?\])'\s*\|\|\s*", remaining, re.S)
        assert match and match[1] == branch, 'unexpected diagnostic selector or order'
        assert json.loads(match[2]) == expected, 'unexpected diagnostic matrix'
        remaining = remaining[match.end():]
    final = re.fullmatch(r"'(\[.*?\])'", remaining, re.S)
    assert final and json.loads(final[1]) == NORMAL, 'unexpected normal matrix'
    assert ("emulator-build: ${{ github.ref == '" + HVF + "' && '16970787' || github.ref == '"
            + KVM + "' && '16428233' || '' }}") in workflow
    assert ("RECORDER_EMULATOR_COMPARISON: ${{ github.ref == '" + KVM
            + "' && '37.2.12-kvm2' || '' }}") in workflow
    assert 'timeout-minutes: 45' in workflow
    assert 'target: google_apis' in workflow and 'arch: x86_64' in workflow
    assert 'runs-on: ${{ matrix.runner }}' in workflow
    assert "disable-linux-hw-accel: ${{ matrix.mode != 'decoder-only' || runner.os != 'Linux' }}" in workflow
    assert "tests/check-recorder-acceleration.py ${{ matrix.api }}" in workflow
    assert 'diagnostic/recorder32-hvf-ccodec-identity' in workflow.split('pull_request:', 1)[0]
    return NORMAL


def negative_controls(workflow):
    # Test actual complete expressions, not extracted arrays alone.
    changes = [
        (HVF, HVF + '-wrong'),
        ('macos-26-intel', 'macos-latest-large'),
        ('-ccodec-identity-macos26', '-ccodec-identity'),
        ('16970787', '16970788'),
        ('16428233', '16428234'),
        ('37.2.12-kvm2', '37.2.12-kvm4'),
        ('"api":33', '"api":34'),
        ('"acceleration-options":"-accel on"', '"acceleration-options":"-accel off"'),
        ('timeout-minutes: 45', 'timeout-minutes: 60'),
    ]
    for old, new in changes:
        mutated = workflow.replace(old, new, 1)
        assert mutated != workflow
        try:
            validate_workflow(mutated)
        except (AssertionError, ValueError, IndexError):
            pass
        else:
            raise AssertionError('accepted changed workflow: ' + old)
    print('PASS 9 negative workflow controls')
