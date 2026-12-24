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

def guest_snapshot():
    p=subprocess.run(['adb','shell','cat','/proc/stat'],check=True,capture_output=True,text=True,timeout=10)
    m=re.search(r'^cpu\s+(\d+(?:\s+\d+){7,})\s*$',p.stdout,re.M)
    if not m:raise ValueError('aggregate guest counters unavailable')
    ticks=list(map(int,m[1].split()))
    if len(ticks)<8:raise ValueError('missing guest CPU counters')
    return {'hostMonotonicNs':time.monotonic_ns(),'ticks':ticks[:8]}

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
             'guestComparison':comparison(before,after),'stackAttestationPresentBefore':bool(initial),'stackAttestationPresentAfter':bool(final),
             'stackAttestationStable':bool(initial and final and initial==final)}
        results.append(row)
        (out/'idle-control-summary.json').write_text(json.dumps({'schema':1,'scope':'pre-install shell controls; not original media gate; background guest activities remain possible','results':results},indent=2)+'\n')
        qualified &= (code in allowed and row['stackAttestationStable'])
    return 0 if qualified else 2

def selftest():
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
