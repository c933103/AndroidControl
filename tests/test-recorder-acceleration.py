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
def allowed_for(installed_sdk):
    with patch.object(m.sys, 'argv', ['gate', installed_sdk]):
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
        good = dict(required=True, usable=True, requestedMode='on', requestedApi='33', hostSystem='Darwin', hostArch='x86_64')
        for name, fields in (
            ('empty', {}), ('false-receipt', good | dict(usable=False)),
            ('non-required', good | dict(required=False)), ('wrong-mode', good | dict(requestedMode='auto')),
            ('wrong-host', good | dict(hostSystem='Linux')), ('wrong-architecture', good | dict(hostArch='arm64')),
        ):
            path.write_text(json.dumps(fields))
            assert not allowed_for('33'), name
            print('PASS gate-', name)
        for malformed in (None, '{'):
            path.unlink(missing_ok=True)
            if malformed is not None:
                path.write_text(malformed)
            assert not allowed_for('33')
        print('PASS rejects missing and malformed receipts')
    finally:
        os.chdir(previous)

# The Linux lane is explicitly distinct. Simulate the actual unprivileged
# device open and official emulator capability output without reconfiguring it.
with tempfile.TemporaryDirectory() as directory:
    previous = os.getcwd()
    os.chdir(directory)
    try:
        def linux_result(api, payload, denial=False):
            output = payload.encode()
            with patch.object(m.platform, 'system', return_value='Linux'), patch.object(m.platform, 'machine', return_value='x86_64'), patch.dict(m.os.environ, {'RECORDER_LINUX_DIAGNOSTIC': '1', 'ANDROID_HOME': '/synthetic-sdk'}), patch.object(m.sys, 'argv', ['script', api]), patch.object(m.os, 'open', side_effect=PermissionError if denial else None, return_value=12) as opened, patch.object(m.os, 'close'), patch.object(m.subprocess, 'run', return_value=type('Result', (), dict(returncode=0, stdout=output))()) as probe, contextlib.redirect_stdout(io.StringIO()):
                code = m.main()
                return code, opened.call_args_list, probe.call_args_list

        kvm = 'accel:\n0\nKVM (version 12) is installed and usable.\naccel'
        status, opens, calls = linux_result('35', kvm)
        assert status == 0 and len(opens) == len(calls) == 1
        assert opens[0].args == ('/dev/kvm', os.O_RDWR | os.O_CLOEXEC)
        assert calls[0].args[0] == ['/synthetic-sdk/emulator/emulator', '-accel-check']
        with patch('platform.system', return_value='Linux'), patch('platform.machine', return_value='x86_64'), patch.dict(os.environ, {'RECORDER_LINUX_DIAGNOSTIC':'1'}):
            assert allowed_for('35')
            assert not allowed_for('33')
        assert not allowed_for('35')
        for name, api, receipt, denied, opens_expected, probes_expected in (
            ('wrong-API', '33', kvm, False, 0, 0),
            ('no-device-access', '35', kvm, True, 1, 0),
            ('software-only', '35', 'accel:\n0\nTCG\naccel', False, 1, 1),
            ('partial', '35', 'accel:\n0\nKVM', False, 1, 1),
            ('wrong-hypervisor', '35', 'accel:\n0\nHVF\naccel', False, 1, 1),
        ):
            status, opens, calls = linux_result(api, receipt, denied)
            assert status == 1 and len(opens) == opens_expected and len(calls) == probes_expected, name
            with patch('platform.system', return_value='Linux'), patch('platform.machine', return_value='x86_64'), patch.dict(os.environ, {'RECORDER_LINUX_DIAGNOSTIC':'1'}):
                assert not allowed_for('35'), name
            print('PASS Linux', name)
    finally:
        os.chdir(previous)
