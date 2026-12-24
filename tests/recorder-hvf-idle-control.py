#!/usr/bin/env python3
"""Bounded pre-install HVF idle/CPU contrast; never a media acceptance test."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

def module(name):
    path=Path(__file__).with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

PHASES=(
    ('quiescent-before',['sleep','20'],{0}),
    ('guest-shell-cpu',['adb','shell',"timeout 20 sh -c 'while :; do :; done'"],{124}),
    ('quiescent-after',['sleep','20'],{0}),
)

def parse_guest_clock_sample(output, host_start, host_end):
    lines=output.splitlines()
    if len(lines)!=4 or host_end<=host_start:
        raise ValueError('incomplete guest clock sample')
    def uptime(line):
        if not re.fullmatch(r'\d+\.\d+\s+\d+\.\d+',line.strip()):
            raise ValueError('invalid guest uptime')
        return float(line.split()[0])
    low=uptime(lines[0]);high=uptime(lines[2])
    if high<low:
        raise ValueError('guest uptime regressed within sample')
    m=re.fullmatch(r'cpu\s+(\d+(?:\s+\d+){7,})\s*',lines[1])
    if not m:
        raise ValueError('aggregate guest counters unavailable')
    rate=lines[3].strip()
    if rate!='unknown' and (not rate.isdecimal() or int(rate)<=0):
        raise ValueError('invalid guest clock tick rate')
    return {'hostStartMonotonicNs':host_start,'hostMonotonicNs':host_end,
            'guestUptimeBeforeSec':low,'guestUptimeAfterSec':high,
            'guestClockTicksPerSec':None if rate=='unknown' else int(rate),
            'ticks':list(map(int,m[1].split()))[:8]}

def guest_snapshot():
    # Both uptime reads bracket the actual guest kernel CPU-counter read;
    # host monotonic bounds encompass the whole ADB transaction.
    start=time.monotonic_ns()
    p=subprocess.run(['adb','shell','cat /proc/uptime && head -n 1 /proc/stat && cat /proc/uptime && (getconf CLK_TCK 2>/dev/null || echo unknown)'],
                     check=True,capture_output=True,text=True,timeout=10)
    return parse_guest_clock_sample(p.stdout,start,time.monotonic_ns())

def guest_clock_compare(a,b):
    host_min=(b['hostStartMonotonicNs']-a['hostMonotonicNs'])/1e9
    host_max=(b['hostMonotonicNs']-a['hostStartMonotonicNs'])/1e9
    guest_min=b['guestUptimeBeforeSec']-a['guestUptimeAfterSec']
    guest_max=b['guestUptimeAfterSec']-a['guestUptimeBeforeSec']
    if min(host_min,guest_min)<=0:
        raise ValueError('nonpositive inter-sample clock bounds')
    ticks=sum(y-x for x,y in zip(a['ticks'],b['ticks']))
    rate=a['guestClockTicksPerSec']
    if rate!=b['guestClockTicksPerSec']:
        raise ValueError('guest clock tick rate changed')
    return {'hostElapsedSecBounds':[host_min,host_max],
            'guestUptimeElapsedSecBounds':[guest_min,guest_max],
            'guestToHostClockRatioBounds':[guest_min/host_max,guest_max/host_min],
            'accountedCpuTicks':ticks,'accountedTicksPerGuestSecBounds':[ticks/guest_max,ticks/guest_min],
            'accountedCpuSec':ticks/rate if rate else None,
            'guestClockTicksPerSec':rate}

def selftest_clock():
    a=parse_guest_clock_sample('100.00 1.00\ncpu 1 2 3 4 5 6 7 8 0 0\n100.01 1.00\n100\n',0,10000000)
    b=parse_guest_clock_sample('120.00 1.00\ncpu 1001 2 3 4 5 6 7 8 0 0\n120.01 1.00\n100\n',20000000000,20010000000)
    c=guest_clock_compare(a,b)
    assert c['accountedCpuSec']==10 and c['guestToHostClockRatioBounds'][0]<1<c['guestToHostClockRatioBounds'][1]
    assert c['accountedTicksPerGuestSecBounds'][0]<50<c['accountedTicksPerGuestSecBounds'][1]
    for bad in ('', '100.00 1.00\ncpu 1 2 3\n100.01 1.00\n100', '100.01 1.00\ncpu 1 2 3 4 5 6 7 8\n100.00 1.00\n100'):
        try:parse_guest_clock_sample(bad,0,10000000)
        except ValueError:pass
        else:raise AssertionError('malformed sample accepted')
    u=parse_guest_clock_sample('100.00 1.00\ncpu 1 2 3 4 5 6 7 8\n100.01 1.00\nunknown\n',0,10000000)
    assert u['guestClockTicksPerSec'] is None

def comparison(start,end):
    delta=[b-a for a,b in zip(start['ticks'],end['ticks'])]
    if len(delta)!=8 or any(v<0 for v in delta) or not sum(delta):raise ValueError('invalid delta')
    return {'delta':delta,'busyFraction':(sum(delta)-delta[3]-delta[4])/sum(delta)}

def run():
    assert os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl'
    assert os.environ.get('GITHUB_EVENT_NAME')=='push'
    assert os.environ.get('GITHUB_REF')=='refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223'
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('RUNNER_OS')=='macOS'
    identity=module('recorder-runtime-identity')
    matched=module('recorder-hvf-trace')
    stack=module('recorder-hvf-stack')
    sdk=Path(os.environ['ANDROID_HOME'])
    out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    observed=identity.collect(sdk,'35',min_cpus=1)
    version=subprocess.run([str(sdk/'emulator/emulator'),'-no-window','-version'],check=True,capture_output=True,text=True,timeout=10).stdout
    (out/'idle-control-identity.json').write_text(json.dumps(observed,indent=2)+'\n')
    assert matched.identity_valid(observed,'35',version),'pinned identity not matched'
    time.sleep(30)  # no ADB polling while the newly booted guest settles
    results=[]
    qualified=True
    for label,command,allowed in PHASES:
        initial=stack.capture()
        env=dict(os.environ);env.pop('RECORDER_HVF_STACK_ATTESTATION',None)
        if initial:env['RECORDER_HVF_STACK_ATTESTATION']=json.dumps(initial)
        before=guest_snapshot()
        # Host sampler runs an ordinary host sleep for the idle controls, with no
        # concurrent ADB polling, and the bounded guest shell loop for CPU phase.
        code=subprocess.run([sys.executable,'tests/recorder-host-pressure.py','--out',str(out/(label+'.json')),'--',*command],
                            env=env,timeout=45).returncode
        after=guest_snapshot()
        final=stack.capture()
        row={'phase':label,'command':command,'exit':code,'guestBefore':before,'guestAfter':after,
             'guestComparison':comparison(before,after),'guestClockComparison':guest_clock_compare(before,after),'stackAttestationPresentBefore':bool(initial),'stackAttestationPresentAfter':bool(final),
             'stackAttestationStable':bool(initial and final and initial==final)}
        results.append(row)
        (out/'idle-control-summary.json').write_text(json.dumps({'schema':1,'scope':'pre-install shell controls; not original media gate; background guest activities remain possible','results':results},indent=2)+'\n')
        qualified &= (code in allowed and row['stackAttestationStable'])
    return 0 if qualified else 2

def selftest():
    selftest_clock()
    before={'ticks':[5,1,2,10,0,0,0,0]};after={'ticks':[9,1,4,14,0,0,0,0]}
    assert comparison(before,after)['busyFraction']==.6
    for invalid in ({'ticks':[4,1,2,10,0,0,0,0]},before,{'ticks':[6]}):
        try:comparison(before,invalid)
        except ValueError:pass
        else:raise AssertionError('incomplete/invalid counters accepted')
    assert PHASES[0][1]==PHASES[2][1]==['sleep','20']
    assert PHASES[1][1]==['adb','shell',"timeout 20 sh -c 'while :; do :; done'"]
    assert PHASES[1][2]=={124}
    print('bounded idle workload and guest-counter controls passed')

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif sys.argv[1:]==['run']:sys.exit(run())
    else:sys.exit(2)
