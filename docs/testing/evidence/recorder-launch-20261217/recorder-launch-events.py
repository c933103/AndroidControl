#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Independent recorder startup evidence; never grants media acceptance."""
import re

LINE = re.compile(r'^(\d{10})\.(\d{3}|\d{6})\s+\d+\s+\d+\s+[VDIWEF]\s+'
                  r'(am_proc_start|am_proc_died|am_kill):\s*\[([^\r\n]+)\]\s*$')
TARGET = 'org.androidcontrol.app'
TEST = TARGET + '.test'
RUNNERS = tuple(TEST + '/org.androidcontrol.app.regression.' + k
                for k in ('RecorderMediaInstrumentation', 'RecorderControlInstrumentation'))
TAGS = ('am_proc_start', 'am_proc_died', 'am_kill')


def correlate(data, *, begin_us, before_cleanup_us, user, uid, runner, capture_complete):
    """Time bounds measured on guest, before launch and before any force-stop."""
    def result(status, **values):
        return dict(schema=1, status=status, **values)

    if (capture_complete is not True or not isinstance(data, str) or len(data) > 524288
            or not data.endswith('\n') or runner not in RUNNERS or user < 0
            or uid // 100000 != user or not 0 < before_cleanup_us - begin_us <= 370_000_000):
        return result('incomplete')
    events = []
    last = 0
    for line in data.splitlines():
        match = LINE.fullmatch(line)
        if match is None:
            if any(tag + ':' in line for tag in TAGS):
                return result('unparsed')
            continue
        sec, fraction, tag, payload = match.groups()
        tick = int(sec) * 1_000_000 + int(fraction.ljust(6, '0'))
        if tick < last:
            return result('clock-order')
        last = tick
        # Edges have uncertain order relative to the separate guest clock sample.
        if not begin_us <= tick <= before_cleanup_us:
            continue
        fields = payload.split(',', 5)
        name_index = 3 if tag == 'am_proc_start' else 2
        minimum_fields = 6 if tag == 'am_proc_start' else 4
        if len(fields) < minimum_fields:
            return result('unparsed')
        if not all(re.fullmatch(r'\d{1,9}', field) for field in fields[:name_index]):
            return result('unparsed')
        events.append((tick, tag, int(fields[0]), int(fields[1]), fields[name_index], fields))
    starts = [e for e in events if e[2] == user and e[1] == 'am_proc_start'
              and e[4] == TARGET]
    if len(starts) != 1:
        return result('no-start-evidence' if not starts else 'ambiguous')
    started, _, _, pid, _, fields = starts[0]
    if not (begin_us < started < before_cleanup_us and pid > 0
            and int(fields[2]) == uid and fields[4] == 'added application' and fields[5] == TARGET):
        return result('unattributed')
    same_pid = [e for e in events if e[3] == pid and e is not starts[0]]
    if any(e[0] <= started or e[2] != user or e[4] != TARGET
           or e[1] == 'am_proc_start' for e in same_pid):
        return result('ambiguous')
    deaths = [e for e in same_pid if e[1] == 'am_proc_died' and e[0] < before_cleanup_us]
    if len(deaths) > 1:
        return result('ambiguous')
    kills = [e for e in same_pid if e[1] == 'am_kill']
    if not deaths:
        return result('candidate-start-only', pid=pid)
    if any(k[0] >= deaths[0][0] for k in kills) or len(kills) > 1:
        return result('ambiguous')
    # AOSP does not place the runner in this event. This is a bounded
    # process candidate, not proof that the requested runner entered.
    # Do not persist freeform am_kill reason, arbitrary payloads, or log text.
    if kills and re.search(r'force[ -]?stop', ','.join(kills[0][5][4:]), re.IGNORECASE):
        return result('force-stop-observed', pid=pid)
    return result('candidate-died-before-cleanup', pid=pid, elapsedMicros=deaths[0][0] - started,
                  killEventObserved=bool(kills))
