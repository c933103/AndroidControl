#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Read-only API33/API35 HVF capability check; never install or reconfigure a hypervisor."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def usable(returncode, output, expected="HVF"):
    if expected == 'HVF':
        pattern = r'(?:Hypervisor\.Framework|HVF)[^\r\n]*'
    elif expected == 'KVM':
        pattern = r'KVM(?:[ \t][^\r\n]*)?'
    else:
        return False
    return (returncode == 0 and len(output.encode()) <= 4096
            and re.fullmatch(rf'accel:\r?\n0\r?\n{pattern}\r?\naccel', output.strip()) is not None)


def main():
    requested_api = sys.argv[1] if len(sys.argv) == 2 and sys.argv[1] in ('33', '35') else None
    result = dict(required=True, usable=False, requestedMode='on', requestedApi=requested_api)
    linux = os.environ.get('RECORDER_LINUX_DIAGNOSTIC') == '1'
    target = 'Linux' if linux else 'Darwin'
    expected = 'KVM' if linux else 'HVF'
    try:
        if requested_api is None or (linux and requested_api != '35') or platform.system() != target or platform.machine() != 'x86_64':
            raise ValueError('Unexpected synthetic-media host')
        if linux:
            # Open the existing device as this user; never change device permissions.
            fd = os.open('/dev/kvm', os.O_RDWR | os.O_CLOEXEC)
            os.close(fd)
        emulator = Path(os.environ['ANDROID_HOME']) / 'emulator' / 'emulator'
        probe = subprocess.run([str(emulator), '-accel-check'], capture_output=True, timeout=15)
        output = probe.stdout.decode('utf-8', errors='strict').strip()
        result.update(returncode=probe.returncode, hostSystem=target, hostArch='x86_64')
        if len(output.encode()) <= 4096:
            result['capabilityOutput'] = output
        result['usable'] = usable(probe.returncode, output, expected)
        if linux:
            result.update(diagnosticOnly=True, expectedHypervisor=expected)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        result['error'] = 'capability-unavailable'
    directory = Path('recorder-media-results')
    directory.mkdir(exist_ok=True)
    (directory / 'acceleration.json').write_text(json.dumps(result, sort_keys=True) + '\n')
    print(f'API{requested_api} hardware acceleration verified' if result['usable'] else 'Hardware acceleration unavailable/unverified; synthetic media checks must not run')
    return 0 if result['usable'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
