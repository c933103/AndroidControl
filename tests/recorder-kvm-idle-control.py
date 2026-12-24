#!/usr/bin/env python3
"""Pinned no-application Linux KVM contrast of the existing macOS HVF idle test."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

PHASES=(
    ('quiescent-before',['sleep','20'],{0}),
    ('guest-shell-cpu',['adb','shell',"timeout 20 sh -c 'while :; do :; done'"],{124}),
    ('quiescent-after',['sleep','20'],{0}),
)
VCPU_NAME='CPU 0/KVM'

def module(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m

def parse_task_stat(value):
    # Linux proc_pid_stat: comm can contain spaces or closing parentheses.
    left=value.index('(');right=value.rindex(')')
    fields=value[right+2:].split()
    if len(fields)<20:raise ValueError('truncated process stat')
    return {'tid':int(value[:left].strip()),'comm':value[left+1:right],
            'userTicks':int(fields[11]),'systemTicks':int(fields[12]),'startTicks':int(fields[19])}

def snapshot(proc=Path('/proc'),vm=None):
    # Reuse existing SDK-root and live KVM VM/vCPU FD attestation, which
    # succeeded in both media-entry and media-exit of the prior run.
    if vm is None:
        try:vm=module('recorder-kvm-scoped-acl').running_vm()
        except (OSError,RuntimeError,ValueError):
            return {'hostMonotonicNs':time.monotonic_ns(),'thread':None,
                    'matchCount':0,'clockTicksPerSec':os.sysconf('SC_CLK_TCK'),'vmAttested':False}
    p=proc/str(vm['pid']);matches=[];inventory=[]
    process=parse_task_stat((p/'stat').read_text())
    for t in (p/'task').iterdir():
        try:
            r=parse_task_stat((t/'stat').read_text())
            if r['tid']!=int(t.name):continue
            name=(t/'comm').read_text().strip()
            if name!=r['comm']:continue
            # Only the identified synthetic SDK process; no command lines,
            # environment, file paths or unrelated process/thread names.
            r['pid']=vm['pid'];r['processStartTicks']=process['startTicks']
            try:
                f=(t/'schedstat').read_text().split()
                r['schedstatNs']=[int(v) for v in f[:2]]
            except (OSError,ValueError):pass
            # A named witness remains the vCPU-specific requirement.
            if name==VCPU_NAME:matches.append(r)
            inventory.append(r)
        except (OSError,ValueError):continue
    return {'hostMonotonicNs':time.monotonic_ns(),'thread':matches[0] if len(matches)==1 else None,
            'matchCount':len(matches),'clockTicksPerSec':os.sysconf('SC_CLK_TCK'),
            'vmAttested':True,'vm':vm,'process':process,'threads':inventory}

def compare_process(a,b):
    x,y=a.get('process'),b.get('process')
    dt=b['hostMonotonicNs']-a['hostMonotonicNs']
    if not (x and y and dt>0 and a.get('vm')==b.get('vm') and x['tid']==y['tid'] and
            x['startTicks']==y['startTicks'] and a['clockTicksPerSec']==b['clockTicksPerSec']):
        return {'qualified':False}
    du=y['userTicks']-x['userTicks'];ds=y['systemTicks']-x['systemTicks']
    if min(du,ds)<0:return {'qualified':False}
    return {'qualified':True,'userTicks':du,'systemTicks':ds,'elapsedNs':dt,
            'oneCpuFraction':(du+ds)/a['clockTicksPerSec']/(dt/1e9)}

def compare_host(a,b):
    x,y=a['thread'],b['thread']
    identity=('pid','tid','comm','startTicks','processStartTicks')
    dt=b['hostMonotonicNs']-a['hostMonotonicNs']
    if not (x and y and dt>0 and a['clockTicksPerSec']==b['clockTicksPerSec'] and
            all(x[k]==y[k] for k in identity)):
        return {'qualified':False}
    du=y['userTicks']-x['userTicks'];ds=y['systemTicks']-x['systemTicks']
    if min(du,ds)<0:return {'qualified':False}
    return {'qualified':True,'userTicks':du,'systemTicks':ds,'elapsedNs':dt,
            'oneCpuFraction':(du+ds)/a['clockTicksPerSec']/(dt/1e9)}

def guest_snapshot():
    p=subprocess.run(['adb','shell','cat','/proc/stat'],check=True,capture_output=True,text=True,timeout=10)
    m=re.search(r'^cpu\s+(\d+(?:\s+\d+){7,})\s*$',p.stdout,re.M)
    if not m:raise ValueError('aggregate guest counters unavailable')
    return {'hostMonotonicNs':time.monotonic_ns(),'ticks':list(map(int,m[1].split()))[:8]}

def guest_compare(a,b):
    delta=[y-x for x,y in zip(a['ticks'],b['ticks'])]
    if len(delta)!=8 or min(delta)<0 or not sum(delta):raise ValueError('invalid guest counters')
    return {'delta':delta,'idleCountersAdvanced':bool(delta[3] or delta[4]),
            'reportedBusyFraction':(sum(delta)-delta[3]-delta[4])/sum(delta)}

def run():
    acl=module('recorder-kvm-scoped-acl')
    if not acl.scoped(os.environ) or os.environ.get('RECORDER_KVM_ACL_CPU')!='1':
        raise RuntimeError('outside disposable scoped 1-vCPU diagnostic')
    ident=module('recorder-runtime-identity');sdk=Path(os.environ['ANDROID_HOME'])
    out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    obs=ident.verify_comparison(ident.collect(sdk,'35',min_cpus=1),sdk,'35',profile='37.3.10-kvm1')
    (out/'idle-control-identity.json').write_text(json.dumps(obs,indent=2)+'\n')
    if not obs['complete']:raise RuntimeError('wrong exact emulator/guest identity')
    time.sleep(30)
    rows=[]
    for name,command,allowed in PHASES:
        g0=guest_snapshot();h0=snapshot()
        p=subprocess.run(command,timeout=35)
        h1=snapshot();g1=guest_snapshot()
        host=compare_host(h0,h1)
        rows.append({'phase':name,'exit':p.returncode,'command':command,'guestBefore':g0,
                     'guestAfter':g1,'guestComparison':guest_compare(g0,g1),'hostBefore':h0,
                     'hostAfter':h1,'hostComparison':host,'wholeEmulatorComparison':compare_process(h0,h1),'qualified':p.returncode in allowed and host['qualified']})
        (out/'kvm-idle-control-summary.json').write_text(json.dumps({'scope':'pre-install host shell and guest CPU contrast; not installed media acceptance','schema':1,'results':rows},indent=2)+'\n')
    return 0 if all(x['qualified'] for x in rows) else 2

def selftest():
    import tempfile
    def line(tid,name,user,system,start):
        f=['S']+['0']*40;f[11]=str(user);f[12]=str(system);f[19]=str(start)
        return f'{tid} ({name}) '+ ' '.join(f)
    assert parse_task_stat(line(17,'CPU 0/KVM',7,8,9))=={'tid':17,'comm':VCPU_NAME,'userTicks':7,'systemTicks':8,'startTicks':9}
    assert parse_task_stat(line(17,'test ) delimiter',4,5,6))['comm']=='test ) delimiter'
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);p=root/'123';(p/'task'/'456').mkdir(parents=True)
        (p/'exe').symlink_to('/fake/qemu-system-x86_64-headless')
        (p/'stat').write_text(line(123,'qemu-system',2,4,67))
        t=p/'task'/'456';(t/'comm').write_text(VCPU_NAME+'\n');(t/'stat').write_text(line(456,VCPU_NAME,25,50,78))
        vm={'pid':123,'vm_fds':1,'vcpu_fds':1};a=snapshot(root,vm);assert a['matchCount']==1 and a['thread']['tid']==456
        rate=a['clockTicksPerSec'];(t/'stat').write_text(line(456,VCPU_NAME,25+rate,50+rate,78))
        b=snapshot(root,vm);b['hostMonotonicNs']=a['hostMonotonicNs']+4*10**9
        assert compare_host(a,b)['oneCpuFraction']==0.5
        assert compare_process(a,b)['qualified'] and compare_process(a,b)['oneCpuFraction']==0
        assert b['vmAttested'] and len(b['threads'])==1
        (t/'stat').write_text(line(456,VCPU_NAME,25+rate,50+rate,79))
        assert not compare_host(a,snapshot(root,vm))['qualified']
        (t/'comm').write_text('CPU 1/KVM\n');(t/'stat').write_text(line(456,'CPU 1/KVM',0,0,79));assert snapshot(root,vm)['matchCount']==0
        assert snapshot(root,vm)['vmAttested'] and len(snapshot(root,vm)['threads'])==1
        (t/'comm').write_text(VCPU_NAME+'\n');(t/'stat').write_text(line(456,VCPU_NAME,0,0,79))
        q=p/'task'/'457';q.mkdir();(q/'comm').write_text(VCPU_NAME+'\n');(q/'stat').write_text(line(457,VCPU_NAME,0,0,1))
        assert snapshot(root,vm)['thread'] is None
    g=guest_compare({'ticks':[0]*8},{'ticks':[20,0,0,80,0,0,0,0]})
    assert g['idleCountersAdvanced'] and g['reportedBusyFraction']==0.2
    g=guest_compare({'ticks':[0]*8},{'ticks':[20,0,80,0,0,0,0,0]})
    assert not g['idleCountersAdvanced']
    print('KVM identity, PID reuse, ambiguous/missing witness, tick and idle-accounting controls passed')

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif sys.argv[1:]==['run']:sys.exit(run())
    else:sys.exit(2)
