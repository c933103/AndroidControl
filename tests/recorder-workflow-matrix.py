# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""One exact structural contract for the recorder's diagnostic and normal lanes."""
import json
import re


def row(api, runner, application, mode, suffix='', cpus=None):
    result = dict(api=api, runner=runner, application=application, mode=mode,
                  **{'acceleration-options': '-accel on', 'artifact-suffix': suffix})
    if cpus is not None:
        result['guest-cpus'] = cpus
    return result


HVF = 'refs/heads/diagnostic/recorder32-hvf-ccodec-identity'
KVM = 'refs/heads/diagnostic/recorder-aac-decode-832ac432'
NORMAL = [row(33, 'macos-15-intel', 'manager', 'integration'),
          row(35, 'macos-15-intel', 'manager', 'integration'),
          row(35, 'macos-15-intel', 'control', 'integration', '-application-control')]
DIAGNOSTICS = [
    (HVF, [row(35, 'macos-26-intel', 'manager', 'integration', '-ccodec-identity-macos26'),
           row(35, 'ubuntu-24.04', 'manager', 'integration', '-kvm-control-ubuntu24-1cpu', 1),
           row(35, 'ubuntu-24.04', 'manager', 'integration', '-kvm-control-ubuntu24-2cpu', 2)]),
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
    assert ("RECORDER_EMULATOR_COMPARISON: ${{ github.ref == '" + HVF
            + "' && runner.os == 'Linux' && format('37.3.10-kvm{0}', matrix.guest-cpus) || github.ref == '" + KVM
            + "' && '37.2.12-kvm2' || '' }}") in workflow
    assert 'timeout-minutes: 45' in workflow
    assert 'target: google_apis' in workflow and 'arch: x86_64' in workflow
    assert 'runs-on: ${{ matrix.runner }}' in workflow
    isolated = "(github.ref == '" + HVF + "' && matrix.guest-cpus)"
    assert "cores: ${{ matrix.guest-cpus || 2 }}" in workflow
    assert ("disable-linux-hw-accel: ${{ runner.os != 'Linux' || (matrix.mode != 'decoder-only' && !"
            + isolated + ") }}") in workflow
    assert ("if: runner.os == 'Linux' && (matrix.mode == 'decoder-only' || " + isolated + ")") in workflow
    assert ("pre-emulator-launch-script: python3 tests/check-recorder-acceleration.py ${{ matrix.api }} "
            + "${{ runner.os == 'Linux' && (matrix.mode == 'decoder-only' || " + isolated + ") && 'kvm' || '' }}") in workflow
    assert ("script: bash tests/run-recorder-media-checks.sh ${{ matrix.application }} ${{ matrix.mode }} "
            + "${{ matrix.guest-cpus || (matrix.mode == 'decoder-only' && runner.os == 'Linux' && '2' || '1') }} "
            + "${{ github.ref == '" + HVF + "' && runner.os == 'Linux' && matrix.guest-cpus && 'kvm-control' || '' }}") in workflow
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
        ('ubuntu-24.04', 'ubuntu-24.04-large'),
        ('"guest-cpus":1', '"guest-cpus":2'),
        ('"guest-cpus":2', '"guest-cpus":4'),
        ('37.3.10-kvm{0}', '37.3.10-kvm2'),
        ("&& 'kvm-control'", "&& 'decoder-only'"),
        ('cores: ${{ matrix.guest-cpus || 2 }}', 'cores: 2'),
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
    print(f'PASS {len(changes)} negative workflow controls')
