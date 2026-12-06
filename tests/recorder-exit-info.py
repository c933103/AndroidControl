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


def select_records(source, pid, started_ms, ended_ms, offset):
    if len(source.encode()) > LIMIT or (pid is not None and pid <= 0) or not 0 <= ended_ms - started_ms <= 300000:
        raise ValueError('Invalid diagnostic bounds')
    zone = dt.datetime.strptime(offset, '%z').tzinfo
    package = None
    records = []
    stamp = None
    observed_pid = None
    for line in source.splitlines():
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
            observed_pid = int(match[2])
            stamp = millis if (package == PACKAGE and observed_pid > 0
                               and (pid is None or observed_pid == pid)
                               and started_ms <= millis <= ended_ms) else None
        match = re.fullmatch(rf'\s*process=(\S+) reason=(\d+) \(({REASON_PATTERN})\) subreason=(\d+) \([^\r\n]*\) status=(-?\d+)\s*', line)
        if match and stamp is not None:
            if match[1] == PACKAGE:
                records.append(dict(package=PACKAGE, pid=observed_pid, timestampMs=stamp,
                                    reason=int(match[2]), reasonName=match[3],
                                    subreason=int(match[4]), status=int(match[5])))
            stamp = None
        elif pid is None and stamp is not None and re.match(rf'\s*process={re.escape(PACKAGE)}\s', line):
            # Don't publish unknown labels or mistake one recognized row for
            # an unambiguous match in a mixed-format dump.
            records.append(dict(timestampMs=stamp, unrecognized=True))
            stamp = None
    return sorted(records, key=lambda item: item['timestampMs'], reverse=True)[:4]


def command(*args):
    # Command is package-scoped; timeout and retained output are bounded. No raw archive.
    result = subprocess.run(['adb', 'shell', *args], capture_output=True, timeout=10, check=True)
    if len(result.stdout) > LIMIT:
        raise ValueError('Diagnostic output exceeded limit')
    return result.stdout.decode('utf-8', errors='strict').strip()


def startup_result(before, after, source):
    first = re.fullmatch(r'(\d+)([+-]\d{4})', before)
    last = re.fullmatch(r'(\d+)([+-]\d{4})', after)
    if first is None or last is None or first[2] != last[2]:
        raise ValueError('Invalid or changed device clock')
    # Exclude the probe's partial second to avoid admitting a pre-probe exit.
    # A failure within that partial second cannot be identified this way.
    started = (int(first[1]) + 1) * 1000
    ended = int(last[1]) * 1000
    records = select_records(source, None, started, ended, first[2])
    matched = len(records) == 1 and not records[0].get('unrecognized')
    result = ('one-startup-exit-candidate' if matched else
              'ambiguous-startup-exits' if len(records) > 1 else
              'unclassified-startup-exit' if records else 'no-startup-exit')
    return dict(package=PACKAGE, startedMs=started, observedThroughMs=ended,
                result=result, records=records if matched else [])


def main():
    try:
        if sys.argv[1:2] == ['--startup']:
            # A timestamp match isn't PID-level proof that this exit is the
            # instrumentation process. Do not use it as media acceptance.
            after = command('date', '+%s%z')
            result = startup_result(sys.argv[2], after, command('dumpsys', 'activity', 'exit-info', PACKAGE))
            print(json.dumps(result, sort_keys=True))
            return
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
