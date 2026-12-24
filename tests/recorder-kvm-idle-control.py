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
    if len(fields)<41:raise ValueError('truncated process stat without guest_time')
    return {'tid':int(value[:left].strip()),'comm':value[left+1:right],
            'userTicks':int(fields[11]),'systemTicks':int(fields[12]),'startTicks':int(fields[19]),'guestTicks':int(fields[40])}

def snapshot(proc=Path('/proc'),vm=None):
    # Reuse existing SDK-root and live KVM VM/vCPU FD attestation, which
    # succeeded in both media-entry and media-exit of the prior run.
    if vm is None:
        try:vm=module('recorder-kvm-scoped-acl').running_vm()
        except (OSError,RuntimeError,ValueError):
            return {'hostMonotonicNs':time.monotonic_ns(),'thread':None,
                    'matchCount':0,'clockTicksPerSec':os.sysconf('SC_CLK_TCK'),'vmAttested':False}
    p=proc/str(vm['pid']);matches=[];inventory=[]
    process=parse_task_stat((p/'stat').read_text());process['sampleMonotonicNs']=time.monotonic_ns()
    for t in (p/'task').iterdir():
        try:
            r=parse_task_stat((t/'stat').read_text());r['sampleMonotonicNs']=time.monotonic_ns()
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

def vcpu_identity(row):
    return tuple(row[key] for key in ('pid','tid','startTicks','processStartTicks'))

def measured_guest_threads(a,b):
    if not (a.get('vmAttested') and b.get('vmAttested') and a.get('vm')==b.get('vm')):
        return None
    earlier={vcpu_identity(x):x for x in a['threads']}
    later={vcpu_identity(x):x for x in b['threads']}
    found={}
    for key in earlier.keys() & later.keys():
        x,y=earlier[key],later[key]
        du=y['userTicks']-x['userTicks'];ds=y['systemTicks']-x['systemTicks']
        dg=y['guestTicks']-x['guestTicks']
        if min(du,ds,dg)<0 or dg>du:return None
        found[key]={'beforeNs':x['sampleMonotonicNs'],'afterNs':y['sampleMonotonicNs'],'userTicksIncludingGuest':du,'systemTicks':ds,
                    'guestTicks':dg,'nonGuestUserTicks':du-dg}
    return found

def qualify_guest_witness(rows):
    # Linux field 43 records task time executing guest vCPU and is included
    # in field 14. Prove one unique guest executor during the CPU-loop phase,
    # then require that same PID/TID/start identity throughout all three
    # matched phases. A true idle phase is allowed to have zero guest ticks.
    if len(rows)!=3 or [r['phase'] for r in rows]!=[p[0] for p in PHASES]:
        return {'qualified':False,'reason':'incomplete contrast'}
    measured=[measured_guest_threads(r['hostBefore'],r['hostAfter']) for r in rows]
    if any(m is None for m in measured):return {'qualified':False,'reason':'VM or counters not stable'}
    candidates=[k for k,v in measured[1].items() if v['guestTicks']>0]
    if len(candidates)!=1:return {'qualified':False,'reason':'guest executor missing or ambiguous','count':len(candidates)}
    key=candidates[0];results=[]
    for r,m in zip(rows,measured):
        if key not in m or any(k!=key and v['guestTicks']>0 for k,v in m.items()):
            return {'qualified':False,'reason':'guest executor changed or competing guest executor observed'}
        a,b=r['hostBefore'],r['hostAfter']
        dt=b['hostMonotonicNs']-a['hostMonotonicNs'];hz=a['clockTicksPerSec'];v=m[key]
        if dt<=0 or hz<=0 or b['clockTicksPerSec']!=hz:return {'qualified':False,'reason':'invalid timing'}
        px,py=a.get('process'),b.get('process')
        if not (px and py and px['startTicks']==py['startTicks'] and px['tid']==py['tid']):return {'qualified':False,'reason':'process counter identity unavailable'}
        dg=py['guestTicks']-px['guestTicks']
        # Account for the measured read skew between aggregate and thread snapshots, plus two USER_HZ ticks of quantization.
        tolerance=2+hz*(abs(px['sampleMonotonicNs']-v['beforeNs'])+abs(py['sampleMonotonicNs']-v['afterNs']))/1e9
        if dg<0 or abs(dg-v['guestTicks'])>tolerance:return {'qualified':False,'reason':'process guest time not explained by the single observed executor'}
        scale=1e9/(hz*dt)
        results.append({'phase':r['phase'],**v,'elapsedNs':dt,'guestFraction':v['guestTicks']*scale,
                        'oneCpuFraction':(v['userTicksIncludingGuest']+v['systemTicks'])*scale,
                        'nonGuestCpuFraction':(v['nonGuestUserTicks']+v['systemTicks'])*scale,
                        'processGuestTicks':dg,'processThreadToleranceTicks':tolerance})
    return {'qualified':True,'identity':dict(zip(('pid','tid','startTicks','processStartTicks'),key)),
            'results':results,'source':'Linux proc_pid_stat(43) guest_time, not thread name or hotness'}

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
                     'guestAfter':g1,'guestComparison':guest_compare(g0,g1),'guestClockComparison':guest_clock_compare(g0,g1),'hostBefore':h0,
                     'hostAfter':h1,'hostComparison':host,'wholeEmulatorComparison':compare_process(h0,h1),'commandQualified':p.returncode in allowed})
        (out/'kvm-idle-control-summary.json').write_text(json.dumps({'scope':'pre-install host shell and guest CPU contrast; not installed media acceptance','schema':1,'results':rows},indent=2)+'\n')
    witness=qualify_guest_witness(rows)
    (out/'kvm-idle-control-summary.json').write_text(json.dumps({'scope':'pre-install host shell and guest CPU contrast; not installed media acceptance','schema':2,'results':rows,'guestExecutionWitness':witness},indent=2)+'\n')
    return 0 if witness['qualified'] and all(x['commandQualified'] and x['wholeEmulatorComparison']['qualified'] for x in rows) else 2

def selftest():
    selftest_clock()
    import tempfile
    def line(tid,name,user,system,start,guest=0):
        f=['S']+['0']*40;f[11]=str(user);f[12]=str(system);f[19]=str(start);f[40]=str(guest)
        return f'{tid} ({name}) '+ ' '.join(f)
    assert parse_task_stat(line(17,'CPU 0/KVM',7,8,9))=={'tid':17,'comm':VCPU_NAME,'userTicks':7,'systemTicks':8,'startTicks':9,'guestTicks':0}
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
    def synthetic(guest0,guest1,extra=0,restarted=False):
        a={'vmAttested':True,'vm':{'pid':123,'vm_fds':1,'vcpu_fds':1},'clockTicksPerSec':100,
           'hostMonotonicNs':0,'threads':[dict(pid=123,tid=456,startTicks=78,processStartTicks=67,guestTicks=guest0,userTicks=guest0+10,systemTicks=0,sampleMonotonicNs=0),
                                         dict(pid=123,tid=457,startTicks=90,processStartTicks=67,guestTicks=0,userTicks=0,systemTicks=0,sampleMonotonicNs=0)],
           'process':dict(tid=123,startTicks=67,guestTicks=guest0,userTicks=guest0+10,systemTicks=0,sampleMonotonicNs=0)}
        import copy
        b=copy.deepcopy(a);b['hostMonotonicNs']=20*10**9
        b['threads'][0].update(guestTicks=guest1,userTicks=guest1+20,systemTicks=3,sampleMonotonicNs=20*10**9)
        b['threads'][1].update(guestTicks=extra,userTicks=extra,sampleMonotonicNs=20*10**9)
        b['process'].update(guestTicks=guest1+extra,userTicks=guest1+extra+20,systemTicks=3,sampleMonotonicNs=20*10**9)
        if restarted:b['threads'][0]['startTicks']=79
        return {'hostBefore':a,'hostAfter':b}
    rows=[dict(phase=PHASES[i][0],**synthetic(*g)) for i,g in enumerate([(0,0),(0,1900),(1900,1900)])]
    witness=qualify_guest_witness(rows)
    assert witness['qualified'] and witness['identity']['tid']==456 and abs(witness['results'][1]['guestFraction']-0.95)<1e-9
    assert witness['results'][0]['guestFraction']==0
    for bad in (synthetic(0,0),synthetic(0,1900,1),synthetic(0,1900,restarted=True)):
        assert not qualify_guest_witness([rows[0],dict(phase=PHASES[1][0],**bad),rows[2]])['qualified']
    assert not qualify_guest_witness([rows[0],rows[1],dict(phase=PHASES[2][0],**synthetic(1900,1900,1))])['qualified']
    invalid=synthetic(0,1900);invalid['hostAfter']['threads'][0]['userTicks']=100
    assert not qualify_guest_witness([rows[0],dict(phase=PHASES[1][0],**invalid),rows[2]])['qualified']
    hidden=synthetic(0,1900);hidden['hostAfter']['process']['guestTicks']+=30
    assert not qualify_guest_witness([rows[0],dict(phase=PHASES[1][0],**hidden),rows[2]])['qualified']
    g=guest_compare({'ticks':[0]*8},{'ticks':[20,0,0,80,0,0,0,0]})
    assert g['idleCountersAdvanced'] and g['reportedBusyFraction']==0.2
    g=guest_compare({'ticks':[0]*8},{'ticks':[20,0,80,0,0,0,0,0]})
    assert not g['idleCountersAdvanced']
    print('KVM identity, PID reuse, ambiguous/missing witness, tick and idle-accounting controls passed')

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif sys.argv[1:]==['run']:sys.exit(run())
    else:sys.exit(2)
