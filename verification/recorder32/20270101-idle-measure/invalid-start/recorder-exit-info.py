#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Failure-only package/PID/time-bound exit metadata; never retain raw dumps."""
import datetime as dt
import json
import re
import subprocess
import sys

PACKAGE = 'org.androidcontrol.app'
LIMIT = 131072
# Official API33/API35 reasonCodeToString labels, including nested parentheses.
REASON_LABELS = ('UNKNOWN', 'EXIT_SELF', 'SIGNALED', 'LOW_MEMORY',
    'APP CRASH(EXCEPTION)', 'APP CRASH(NATIVE)', 'ANR', 'INITIALIZATION FAILURE',
    'PERMISSION CHANGE', 'EXCESSIVE RESOURCE USAGE', 'USER REQUESTED',
    'USER STOPPED', 'DEPENDENCY DIED', 'OTHER KILLS BY SYSTEM', 'FREEZER',
    'STATE CHANGE', 'PACKAGE UPDATED')
REASON_PATTERN = '|'.join(re.escape(label) for label in REASON_LABELS)

# Android 15 ProcessList.isProcStartValidLocked() writes one or more of these
# predicates to exit-info when it rejects a process start. Retain only our
# labels, never the raw description, sequence values, state, or trace path.
INVALID_START_PREDICATES = {
    'killedByAm=true': 'already-killed',
    'No entry in mProcessNames': 'process-record-missing',
    'pendingStart=false': 'pending-start-cleared',
    'Package is frozen': 'package-not-startable',
}


def invalid_start_predicates(line):
    match = re.fullmatch(
        r'\s*importance=-?\d+ pss=[^\r\n]*? rss=[^\r\n]*? description=([^\r\n]{1,320}) state=(?:empty|\d+ bytes) trace=[^\r\n]*',
        line)
    if not match:
        return None
    predicates = match[1]
    if not predicates.endswith(';'):
        return None
    result = []
    for raw in predicates[:-1].split(';'):
        if re.fullmatch(r'seq=\d{1,20},expected=\d{1,20}', raw):
            value = 'newer-start-sequence'
        else:
            value = INVALID_START_PREDICATES.get(raw)
        if value is None or value in result:
            return None
        result.append(value)
    return result or None


def select_records(source, pid, started_ms, ended_ms, offset):
    if len(source.encode()) > LIMIT or not 0 < pid or not 0 <= ended_ms - started_ms <= 300000:
        raise ValueError('Invalid diagnostic bounds')
    zone = dt.datetime.strptime(offset, '%z').tzinfo
    package = None
    records = []
    stamp = None
    pending_start = None
    for line in source.splitlines():
        if pending_start is not None:
            predicates = invalid_start_predicates(line)
            if predicates is not None:
                pending_start['invalidStartPredicates'] = predicates
            pending_start = None
        match = re.fullmatch(r'\s*package: (\S+)\s*', line)
        if match:
            package = match[1]
            stamp = None
        if 'ApplicationExitInfo ' in line:
            stamp = None
        match = re.fullmatch(r'\s*timestamp=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) pid=(\d+) realUid=\d+ packageUid=\d+ definingUid=\d+ user=\d+\s*', line)
        if match:
            when = dt.datetime.strptime(match[1], '%Y-%m-%d %H:%M:%S.%f').replace(tzinfo=zone)
            millis = round(when.timestamp() * 1000)
            stamp = millis if package == PACKAGE and int(match[2]) == pid and started_ms <= millis <= ended_ms else None
        match = re.fullmatch(rf'\s*process=(\S+) reason=(\d+) \(({REASON_PATTERN})\) subreason=(\d+) \([^\r\n]*\) status=(-?\d+)\s*', line)
        if match and stamp is not None:
            if match[1] == PACKAGE:
                record = dict(package=PACKAGE, pid=pid, timestampMs=stamp,
                              reason=int(match[2]), reasonName=match[3],
                              subreason=int(match[4]), status=int(match[5]))
                records.append(record)
                if record['reason'] == 13 and record['subreason'] == 13:
                    pending_start = record
            stamp = None
    return sorted(records, key=lambda item: item['timestampMs'], reverse=True)[:4]


def command(*args):
    # Command is package-scoped; timeout and retained output are bounded. No raw archive.
    result = subprocess.run(['adb', 'shell', *args], capture_output=True, timeout=10, check=True)
    if len(result.stdout) > LIMIT:
        raise ValueError('Diagnostic output exceeded limit')
    return result.stdout.decode('utf-8', errors='strict').strip()


def main():
    try:
        pid, started = map(int, sys.argv[1:3])
        clock = re.fullmatch(r'(\d+)([+-]\d{4})', command('date', '+%s%z'))
        if clock is None:
            raise ValueError('Invalid device clock')
        epoch, offset = clock.groups()
        ended = int(epoch) * 1000 + 999
        records = select_records(command('dumpsys', 'activity', 'exit-info', PACKAGE), pid, started, ended, offset)
        result = dict(package=PACKAGE, pid=pid, startedMs=started, observedThroughMs=ended,
                      deviceOffset=offset, records=records,
                      result='matched' if records else 'no-matching-exit-record')
    except (ValueError, OSError, subprocess.SubprocessError):
        # Do not expose unexpected command output or unrelated metadata on failure.
        result = dict(package=PACKAGE, result='diagnostic-unavailable')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
