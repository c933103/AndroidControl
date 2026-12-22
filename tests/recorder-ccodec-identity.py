#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Observational identity collected after API35 recorder acceptance/cleanup."""
import json
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = 'org.androidcontrol.app'
MODULES = ('com.android.media', 'com.android.media.swcodec',
           'com.google.android.media', 'com.google.android.media.swcodec')
SERVICES = ('media.swcodec', 'mediaswcodec')
LIBS = ('libstagefright_ccodec.so', 'libcodec2_client.so', 'libcodec2_soft_aacenc.so', 'libcodec2_soft_opusenc.so')
PATH = re.compile(r'/(?:system|system_ext|vendor|product|apex)/(?:[A-Za-z0-9_.+@-]+/)*(?:'
                  + '|'.join(re.escape(n) for n in LIBS + ('mediaswcodec',)) + ')')
PID = re.compile(r'[1-9][0-9]{0,8}')


def shell(*command, timeout=5):
    try:
        result = subprocess.run(['adb', 'shell', *command], capture_output=True, timeout=timeout)
        if result.returncode != 0:
            return 'command-failed', ''
        if len(result.stdout) > 1048576:
            return 'oversized', ''
        value = result.stdout.decode('utf-8', 'replace').strip()
        return ('read', value) if value else ('empty', '')
    except subprocess.TimeoutExpired:
        return 'timeout', ''
    except OSError:
        return 'unavailable', ''


def collect(app_pid=None):
    deadline = time.monotonic() + 20

    def guest(*command):
        remaining = deadline - time.monotonic()
        return shell(*command, timeout=min(5, remaining)) if remaining > 0 else ('budget-exhausted', '')

    def allowed(path):
        return PATH.fullmatch(path) and not {'.', '..'}.intersection(path.split('/'))

    report = {'schema': 1, 'samplingPhase': 'post-run after media status and cleanup attempt',
              'activeMediaApex': [], 'mappingSnapshots': [], 'fileHashes': {}}
    status, value = guest('getprop', 'debug.stagefright.ccodec_timeout_mult')
    good = re.fullmatch(r'[0-9]{1,9}', value)
    report['watchdogMultiplierProperty'] = {
        'status': 'invalid-value' if status == 'read' and not good else status,
        'value': value if good else None}
    status, value = guest('cat', '/apex/apex-info-list.xml')
    report['apexStatus'] = status
    if status == 'read':
        try:
            root = ET.fromstring(value)
            if root.tag != 'apex-info-list':
                raise ValueError('unexpected APEX schema')
            for element in root.findall('apex-info'):
                a = element.attrib
                if a.get('moduleName') in MODULES and a.get('isActive') == 'true':
                    record = {'moduleName': a['moduleName']}
                    for key in ('versionCode', 'versionName', 'modulePath', 'isFactory'):
                        v = a.get(key, '')
                        if re.fullmatch(r'[A-Za-z0-9./_@+-]{1,240}', v):
                            record[key] = v
                    report['activeMediaApex'].append(record)
            report['apexStatus'] = 'matched' if report['activeMediaApex'] else 'no-allowlisted-active-module'
        except (ValueError, ET.ParseError):
            report['apexStatus'] = 'invalid-xml'

    def maps(pid, role, names, prefix=()):
        item = {'pid': pid, 'role': role, 'status': 'pid-unavailable', 'paths': []}
        report['mappingSnapshots'].append(item)
        if not pid:
            return
        def identity():
            state, cmd = guest(*prefix, 'cat', f'/proc/{pid}/cmdline')
            stat_state, stat = guest(*prefix, 'cat', f'/proc/{pid}/stat')
            stat_fields = stat.rsplit(')', 1)[-1].split()
            start = stat_fields[19] if stat_state == 'read' and len(stat_fields) > 19 else ''
            return state, cmd.split('\x00', 1)[0], start
        before = identity()
        if before[0] != 'read' or before[1].rsplit('/', 1)[-1] not in names or not before[2].isdigit():
            item['status'] = before[0] if before[0] != 'read' else 'unverified-process-identity'
            return
        state, contents = guest(*prefix, 'cat', f'/proc/{pid}/maps')
        if identity() != before:
            item['status'] = 'process-changed'
            return
        item.update(status=state, process=before[1].rsplit('/', 1)[-1], processStartTicks=before[2])
        if state == 'read':
            paths = set()
            deleted = 0
            for line in contents.splitlines():
                fields = line.split(None, 5)
                if len(fields) == 6 and allowed(fields[5]):
                    paths.add(fields[5])
                elif len(fields) == 6 and fields[5].endswith(' (deleted)') and allowed(fields[5][:-10]):
                    deleted += 1
            item.update(paths=sorted(paths), deletedMappingRows=deleted,
                        status='matched' if paths else 'no-allowlisted-mapping')

    maps(app_pid, 'application-post-cleanup', (PKG,), ('run-as', PKG))
    found = set()
    for name in SERVICES:
        state, values = guest('pidof', name)
        found.update(p for p in values.split() if state == 'read' and PID.fullmatch(p))
    if not found:
        maps(None, 'swcodec-service', SERVICES)
    for pid in sorted(found)[:2]:
        maps(pid, 'swcodec-service', SERVICES)

    # File hashing is independent of maps: a candidate file is not a loaded library.
    candidates = {f'/system/lib64/{name}' for name in LIBS[:2]}
    for module in MODULES:
        candidates.update(f'/apex/{module}/lib64/{name}' for name in LIBS)
    observed = {p for item in report['mappingSnapshots'] for p in item['paths']}
    chosen = sorted(observed)[:16] + sorted(candidates-observed)
    script = 'for p in ' + ' '.join(chosen) + '; do test ! -r "$p" || sha256sum "$p" 2>/dev/null; done; true'
    status, values = guest(script)
    report['hashCommandStatus'] = status
    for line in values.splitlines():
        match = re.fullmatch(r'([a-f0-9]{64})\s+(\S+)', line)
        if match and match[2] in chosen:
            report['fileHashes'][match[2]] = {'sha256': match[1], 'observedInPostRunMaps': match[2] in observed}
    report['unhashedObservedMappings'] = sorted(observed - report['fileHashes'].keys())
    return report


if __name__ == '__main__':
    if shell('getprop', 'ro.kernel.qemu') != ('read', '1'):
        raise SystemExit('Emulator required')
    raw = sys.argv[1] if len(sys.argv) == 2 else ''
    print(json.dumps(collect(raw if PID.fullmatch(raw) else None), indent=2))

