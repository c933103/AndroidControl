#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Synthetic capability controls; do not use the local host's hypervisor."""
import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location('accel', Path(__file__).with_name('check-recorder-acceleration.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
for name, code, output, expected in (
    ('official-hvf', 0, 'accel:\n0\nHypervisor.Framework OS X Version 15.0\naccel', True),
    ('hvf-name', 0, 'accel:\n0\nHVF usable\naccel', True),
    ('nonzero-exit', 1, 'accel:\n0\nHypervisor.Framework\naccel', False),
    ('nonzero-status', 0, 'accel:\n8\nHypervisor.Framework unavailable\naccel', False),
    ('wrong-hypervisor', 0, 'accel:\n0\nKVM usable\naccel', False),
    ('empty', 0, '', False),
    ('partial', 0, 'accel:\n0\nHypervisor.Framework', False),
    ('missing-status', 0, 'Hypervisor.Framework', False),
    ('oversized', 0, 'accel:\n0\nHypervisor.Framework' + 'x' * 4096, False),
):
    assert m.usable(code, output) == expected, name
    print('PASS', name)


import contextlib
import io
import json
import os
import tempfile
from unittest.mock import patch

gate = Path(__file__).with_name('run-recorder-media-checks.sh').read_text().split("<<'ACCEL'\n", 1)[1].split('\nACCEL', 1)[0]
def allowed_for(installed_sdk, mode='integration', application='manager', comparison=''):
    with patch.object(m.sys, 'argv', ['gate', installed_sdk, mode, application, comparison]):
        try:
            exec(gate, {})
        except (AssertionError, FileNotFoundError, json.JSONDecodeError):
            return False
    return True


with tempfile.TemporaryDirectory() as directory:
    previous = os.getcwd()
    os.chdir(directory)
    try:
        for api in ('33', '35'):
            for name, code, output, allowed in (
                ('probe-success', 0, b'accel:\n0\nHypervisor.Framework OS X Version 15.0\naccel\n', True),
                ('probe-failure', 1, b'accel:\n8\nHypervisor.Framework unavailable\naccel\n', False),
                ('probe-partial', 0, b'accel:\n0\nHypervisor.Framework', False),
            ):
                calls = []

                def fake_run(args, **kwargs):
                    calls.append(args)
                    assert kwargs == dict(capture_output=True, timeout=15)
                    return type('Result', (), dict(returncode=code, stdout=output))()

                with patch.object(m.platform, 'system', return_value='Darwin'), patch.object(m.platform, 'machine', return_value='x86_64'), patch.dict(m.os.environ, {'ANDROID_HOME': '/synthetic-sdk'}), patch.object(m.subprocess, 'run', fake_run), patch.object(m.sys, 'argv', ['script', api]), contextlib.redirect_stdout(io.StringIO()):
                    assert m.main() == (0 if allowed else 1)
                assert calls == [['/synthetic-sdk/emulator/emulator', '-accel-check']]
                assert allowed_for(api) == allowed, (api, name)
                assert not allowed_for('35' if api == '33' else '33'), (api, 'wrong SDK')
                print('PASS', api, name)

        for api, host, arch in (('32', 'Darwin', 'x86_64'), ('33', 'Linux', 'x86_64'), ('35', 'Darwin', 'arm64')):
            with patch.object(m.platform, 'system', return_value=host), patch.object(m.platform, 'machine', return_value=arch), patch.object(m.subprocess, 'run') as probe, patch.object(m.sys, 'argv', ['script', api]), contextlib.redirect_stdout(io.StringIO()):
                assert m.main() == 1
                probe.assert_not_called()
            assert not allowed_for('33') and not allowed_for('35')
            print('PASS rejects wrong API/host', api, host, arch)

        path = Path('recorder-media-results/acceleration.json')
        good = dict(required=True, usable=True, requestedMode='on', requestedApi='33', hostSystem='Darwin', hostArch='x86_64', hypervisor='hvf')
        for name, fields in (
            ('empty', {}), ('false-receipt', good | dict(usable=False)),
            ('non-required', good | dict(required=False)), ('wrong-mode', good | dict(requestedMode='auto')),
            ('wrong-host', good | dict(hostSystem='Linux')), ('wrong-architecture', good | dict(hostArch='arm64')),
        ):
            path.write_text(json.dumps(fields))
            assert not allowed_for('33'), name
            print('PASS gate-', name)
        with patch.object(m.platform, 'system', return_value='Linux'), patch.object(m.platform, 'machine', return_value='x86_64'), patch.dict(m.os.environ, {'ANDROID_HOME': '/synthetic-sdk'}), patch.object(m.subprocess, 'run') as probe, patch.object(m.sys, 'argv', ['script', '35', 'kvm']), contextlib.redirect_stdout(io.StringIO()):
            probe.return_value = type('Result', (), dict(returncode=0, stdout=b'accel:\n0\nKVM usable\naccel\n'))()
            assert m.main() == 0
        assert allowed_for('35', 'decoder-only') and not allowed_for('35') and not allowed_for('33', 'decoder-only')
        print('PASS isolated API35 KVM receipt and wrong-lane controls')
        diagnostic = 'api35-manager-kvm'
        assert allowed_for('35', 'integration', 'manager', diagnostic)
        assert not allowed_for('35', 'integration', 'manager', 'unrelated')
        assert not allowed_for('35', 'integration', 'control', diagnostic)
        assert not allowed_for('33', 'integration', 'manager', diagnostic)
        path.write_text(json.dumps(json.loads(path.read_text()) | dict(usable=False)))
        assert not allowed_for('35', 'integration', 'manager', diagnostic)
        print('PASS opt-in Linux manager integration gate and negative controls')
        for malformed in (None, '{'):
            path.unlink(missing_ok=True)
            if malformed is not None:
                path.write_text(malformed)
            assert not allowed_for('33')
        print('PASS rejects missing and malformed receipts')
    finally:
        os.chdir(previous)


for code, output, expected in [(0, 'accel:\n0\nKVM (version 12) is installed and usable.\naccel', True), (1, 'accel:\n0\nKVM usable\naccel', False), (0, 'accel:\n0\nHVF usable\naccel', False), (0, '', False)]:
    assert m.usable(code, output, 'kvm') == expected
print('PASS explicit KVM acceleration scope and failure controls')
