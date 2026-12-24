#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Read-only host vCPU attribution for one synthetic Android emulator."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time

SERIAL = re.compile(r'emulator-([0-9]{4,5})\Z')
STATUSES = {'identity-unavailable', 'thread-list-unavailable', 'ambiguous',
            'identity-changed', 'named-hvf-thread-unavailable', 'unsupported-host', 'bsd-info-unavailable', 'uid-mismatch',
            'executable-path-unavailable', 'unexpected-executable'}

def parse_pid(text):
    ids = text.splitlines()
    if len(ids) != 1 or not re.fullmatch(r'[1-9][0-9]{0,9}', ids[0]):
        return None
    value = int(ids[0])
    return value if 2 <= value <= 2147483647 else None

def parse_serial(text, requested):
    devices = [line.split() for line in text.splitlines()[1:] if line.strip()]
    # Never inspect another device or pick from multiple emulators implicitly.
    if requested:
        rows = [r for r in devices if r and r[0] == requested]
    else:
        rows = devices
    if len(rows) != 1 or len(rows[0]) < 2 or rows[0][1] != 'device':
        return None
    match = SERIAL.fullmatch(rows[0][0])
    if not match:
        return None
    port = int(match.group(1))
    return port if 1024 <= port <= 65534 and port % 2 == 0 else None

def number(x, minimum=0, maximum=2**64-1):
    return type(x) is int and minimum <= x <= maximum

def sanitize(data, pid):
    if not isinstance(data, dict):
        return {'status':'invalid-probe-output'}
    status = data.get('status')
    if isinstance(status,str) and status in STATUSES and status != 'named-hvf-thread-unavailable':
        return {'status':status}
    if (status not in ('observed','named-hvf-thread-unavailable') or type(data.get('pid')) is not int or data.get('pid') != pid or
            data.get('engine') not in ('windowed', 'headless')):
        return {'status':'invalid-probe-output'}
    fields = ('startSeconds','startMicros','unreadableThreads','listedThreads','unnamedThreads','otherNamedThreads')
    threads = data.get('threads')
    if (not all(number(data.get(k)) for k in fields) or
        data['startMicros'] >= 1000000 or data['unreadableThreads'] > 256 or
        not isinstance(threads, list) or not 0 <= len(threads) <= 64 or
        (status == 'observed') != bool(threads) or
        not 1 <= data['listedThreads'] <= 255 or
        data['listedThreads'] != data['unreadableThreads'] + data['unnamedThreads'] + data['otherNamedThreads'] + len(threads)):
        return {'status':'invalid-probe-output'}
    seen_cpu, seen_tid, clean = set(), set(), []
    for t in threads:
        if not isinstance(t, dict):
            return {'status':'invalid-probe-output'}
        limits = {'cpu':(0,63), 'threadId':(1,2**64-1), 'userTimeNs':(0,2**64-1),
                  'systemTimeNs':(0,2**64-1), 'runState':(0,2**31-1)}
        if (not all(number(t.get(k),*bounds) for k,bounds in limits.items()) or
            t['cpu'] in seen_cpu or t['threadId'] in seen_tid):
            return {'status':'invalid-probe-output'}
        seen_cpu.add(t['cpu']); seen_tid.add(t['threadId'])
        clean.append({k:t[k] for k in limits})
    out = {'status':status,'pid':pid,'engine':data['engine'],**{k:data[k] for k in fields},'threads':clean}
    if 'processStats' in data:
        p = data['processStats']
        if (not isinstance(p,dict) or
            not all(number(p.get(k)) for k in ('userMachTicks','systemMachTicks')) or
            not number(p.get('threadCount'),0,2**31-1) or
            not number(p.get('runningCount'),0,p['threadCount'])):
            return {'status':'invalid-probe-output'}
        out['processStats'] = {k:p[k] for k in ('userMachTicks','systemMachTicks','threadCount','runningCount')}
    if 'anonymousThreads' in data:
        records=data['anonymousThreads']
        keys={'threadId':(1,2**64-1),'userTimeNs':(0,2**64-1),'systemTimeNs':(0,2**64-1),'runState':(0,2**31-1)}
        if not isinstance(records,list) or len(records)!=data['unnamedThreads']:
            return {'status':'invalid-probe-output'}
        anonymous=[]
        for t in records:
            if not isinstance(t,dict) or any(not number(t.get(k),*b) for k,b in keys.items()) or t['threadId'] in seen_tid:
                return {'status':'invalid-probe-output'}
            seen_tid.add(t['threadId']);anonymous.append({k:t[k] for k in keys})
        out['anonymousThreads']=anonymous
    return out

class AnonymousDeltas:
    # Only anonymous CPU deltas; never infer a vCPU from hotness.
    # Session-local ordinal aliases avoid exporting raw unrelated thread IDs.
    def __init__(self):
        self.prior=None
        self.slots={}
    def update(self,data):
        current=data.pop('anonymousThreads',None)
        if current is None:
            self.prior=None;self.slots.clear()
            return {'status':'unavailable'}
        now={t['threadId']:(t['userTimeNs'],t['systemTimeNs']) for t in current}
        for tid in self.slots.keys()-now.keys():
            del self.slots[tid]
        # Stable only across continuously observed ID presence. A new ID
        # or return after a missing sample gets a new alias, not a delta.
        if not hasattr(self,'next_slot'):self.next_slot=0
        for tid in sorted(now):
            if tid not in self.slots:
                self.next_slot+=1;self.slots[tid]=self.next_slot
        prior=self.prior
        self.prior=now
        if prior is None:
            return {'status':'baseline','observed':len(now)}
        common=now.keys() & prior.keys()
        rows=[];resets=0
        for tid in common:
            u,s=now[tid];pu,ps=prior[tid]
            if u<pu or s<ps:
                resets+=1;continue
            rows.append({'slot':self.slots[tid],'userDeltaNs':u-pu,'systemDeltaNs':s-ps})
        rows.sort(key=lambda x: (-(x['userDeltaNs']+x['systemDeltaNs']),x['slot']))
        return {'status':'observed','observed':len(now),'matched':len(rows),'new':len(now.keys()-prior.keys()),
                'departed':len(prior.keys()-now.keys()),'counterResets':resets,
                'totalUserDeltaNs':sum(x['userDeltaNs'] for x in rows),'totalSystemDeltaNs':sum(x['systemDeltaNs'] for x in rows),
                'top':rows[:8]}

def make_reader(probe, runner=subprocess.run, requested=None):
    def unavailable(status):
        return lambda: {'status':status}
    if not probe or not Path(probe).is_file():
        return unavailable('probe-unavailable')
    if platform.system() != 'Darwin':
        return unavailable('unsupported-host')
    try:
        d = runner(['adb','devices'],capture_output=True,text=True,timeout=2)
        port = parse_serial(d.stdout,requested) if d.returncode == 0 else None
        if port is None:
            return unavailable('emulator-identity-unavailable')
        p = runner(['lsof','-nP','-iTCP:'+str(port),'-sTCP:LISTEN','-t'],
                   capture_output=True,text=True,timeout=2)
        pid = parse_pid(p.stdout) if p.returncode == 0 else None
        if pid is None:
            return unavailable('emulator-listener-unavailable')
    except (OSError,subprocess.TimeoutExpired,UnicodeError):
        return unavailable('emulator-identity-unavailable')
    expected_start = None
    anonymous=AnonymousDeltas()
    try: attested=json.loads(os.environ.get('RECORDER_HVF_STACK_ATTESTATION','null'))
    except (ValueError,TypeError): attested=None
    prior_attested=None
    def attested_delta(data):
        nonlocal prior_attested
        fields=('pid','engine','startSeconds','startMicros')
        if (not isinstance(attested,dict) or any(data.get(k)!=attested.get(k) for k in fields) or
                not number(attested.get('tid'),1)):
            prior_attested=None;return {'status':'unavailable'}
        matches=[t for t in data.get('anonymousThreads',[])+data.get('threads',[]) if t['threadId']==attested['tid']]
        if len(matches)!=1:
            prior_attested=None;return {'status':'unavailable'}
        t=matches[0];now=(t['userTimeNs'],t['systemTimeNs']);prior=prior_attested;prior_attested=now
        if prior is None:return {'status':'baseline'}
        if any(a<b for a,b in zip(now,prior)):return {'status':'counter-reset'}
        return {'status':'observed','userDeltaNs':now[0]-prior[0],'systemDeltaNs':now[1]-prior[1]}
    def read():
        nonlocal expected_start,prior_attested
        try:
            p = runner([str(probe),str(pid)],capture_output=True,text=True,timeout=.20)
            if p.returncode != 0 or len(p.stdout) > 48000:
                anonymous.prior=None;anonymous.slots.clear();prior_attested=None
                return {'status':'probe-failed'}
            data = sanitize(json.loads(p.stdout),pid)
            if data['status'] in ('observed','named-hvf-thread-unavailable'):
                identity = (data['startSeconds'],data['startMicros'],data['engine'])
                if expected_start is not None and expected_start != identity:
                    anonymous.prior=None;anonymous.slots.clear();prior_attested=None
                    return {'status':'identity-changed'}
                expected_start = identity
                if attested is not None:data['stackAttestedCpuDelta']=attested_delta(data)
                data['anonymousCpuDelta']=anonymous.update(data)
            else:
                anonymous.prior=None;anonymous.slots.clear();prior_attested=None
            return data
        except (OSError,ValueError,UnicodeError,subprocess.TimeoutExpired):
            anonymous.prior=None;anonymous.slots.clear();prior_attested=None
            return {'status':'probe-unavailable'}
    return read

def sample(reader):
    start=time.monotonic_ns()
    result=reader()
    return {'hostMonotonicNs':start,'sampleDurationNs':time.monotonic_ns()-start,**result}
