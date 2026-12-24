#!/usr/bin/env python3
"""Synthetic pre-install guest execution witness, never installed media acceptance."""
import importlib.util
import hashlib
import platform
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
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m

def checksum(n):
    # Exponentiation of the affine transform, independent of the C loop.
    m=1000003; a,b=31,17; x=123
    while n:
        if n&1:x=(a*x+b)%m
        a,b=(a*a)%m,(a*b+b)%m
        n>>=1
    return x

def kv_stat(line):
    # Comm may include spaces and delimiters; do not assume fixed token offsets.
    left=line.index('(');right=line.rindex(')')
    x=line[right+2:].split()
    if len(x)<20: raise ValueError('task stat missing starttime')
    return {'pid':int(line[:left].strip()),'user':int(x[11]),'system':int(x[12]),'starttime':int(x[19])}

def parse(text,n,host_sec):
    rows={}
    for l in text.splitlines():
        k,sep,v=l.partition(' ')
        if not sep: raise ValueError('malformed output')
        if k in ('begin','end'):
            key,sep,v=v.partition(' ');k=k+' '+key
        if k in rows: raise ValueError('duplicate output')
        rows[k]=v
    expect={'hz','work'}|{p+' '+q for p in ('begin','end') for q in ('uptime','sched','stat','aggregate')}
    if set(rows)!=expect:raise ValueError('incomplete guest response')
    hz=int(rows['hz'])
    if not 1<=hz<=10000:raise ValueError('invalid CLK_TCK')
    count,digest=map(int,rows['work'].split())
    if count!=n or digest!=checksum(n):raise ValueError('fixed work not completed exactly')
    def snap(p):
        u=rows[p+' uptime'].split()
        if len(u)!=2 or not all(re.fullmatch(r'\d+\.\d+',v) for v in u):raise ValueError('guest uptime unavailable')
        s=[int(v) for v in rows[p+' sched'].split()]
        if len(s)!=3 or min(s)<0:raise ValueError('guest schedstat unavailable')
        a=rows[p+' aggregate'].split()
        if a[0]!='cpu' or len(a)<9:raise ValueError('aggregate CPU unavailable')
        return {'uptimeSec':float(u[0]),'schedstatNs':s[:2],'timeslices':s[2],
                'stat':kv_stat(rows[p+' stat']),'aggregateTicks':[int(v) for v in a[1:9]]}
    a,b=snap('begin'),snap('end')
    if a['stat']['pid']!=b['stat']['pid'] or a['stat']['starttime']!=b['stat']['starttime']:
        raise ValueError('workload task changed')
    guest=b['uptimeSec']-a['uptimeSec']
    run_ns,wait_ns=[v-u for u,v in zip(a['schedstatNs'],b['schedstatNs'])]
    dt=[b['stat'][v]-a['stat'][v] for v in ('user','system')]
    agg=[v-u for u,v in zip(a['aggregateTicks'],b['aggregateTicks'])]
    slices=b['timeslices']-a['timeslices']
    if guest<=0 or host_sec<guest-.25 or min(dt+agg+[run_ns,wait_ns,slices])<0 or run_ns<=0:
        raise ValueError('nonpositive or inconsistent time/progress counters')
    return {'iterations':count,'checksum':digest,'guestElapsedSec':guest,'hostAdbElapsedSec':host_sec,
            'guestTaskRuntimeSec':run_ns/1e9,'guestTaskRunnableWaitSec':wait_ns/1e9 if wait_ns else None,
            'guestTaskSchedstatWaitNonzero':bool(wait_ns),'guestTaskSlices':slices,
            'guestTaskTickCpuSec':sum(dt)/hz,'guestAggregateTickCpuSec':sum(agg)/hz,
            'taskRuntimeToGuestElapsed':run_ns/1e9/guest,'taskTickCpuToRuntime':sum(dt)/hz/(run_ns/1e9),
            'aggregateTicksPerGuestSec':sum(agg)/guest,'taskIterationsPerGuestSec':count/guest,
            'taskIterationsPerSchedulerRuntimeSec':count/(run_ns/1e9),'begin':a,'end':b,'clockTicksPerSec':hz}

def selftest():
    n=50_000
    def fake(pid,start,user,system):
        f=['S']+['0']*19;f[11]=str(user);f[12]=str(system);f[19]=str(start)
        return f'{pid} (name ) extra) '+' '.join(f)
    sample='\n'.join(['hz 100','begin uptime 100.00 20.00','begin sched 1000000000 10000000 1','begin stat '+fake(123,7,100,0),'begin aggregate cpu 100 0 0 0 0 0 0 0','end uptime 110.00 20.00','end sched 10000000000 1010000000 5','end stat '+fake(123,7,550,0),'end aggregate cpu 600 0 0 0 0 0 0 0',f'work {n} {checksum(n)}'])
    x=parse(sample,n,10.2);assert x['taskRuntimeToGuestElapsed']==.9 and x['taskTickCpuToRuntime']==.5 and x['guestTaskRunnableWaitSec']==1.0
    for v in (sample.replace('work 50000','work 49999'),sample.replace('end stat '+fake(123,7,550,0),'end stat '+fake(123,8,550,0)),sample.replace('end sched 10000000000','end sched 0'),sample.replace('end uptime 110.00','end uptime 99.00'),sample+'\nhz 100'):
        try:parse(v,n,10.2)
        except ValueError:pass
        else:raise AssertionError('invalid evidence accepted')
    x=123
    for j in range(1001):
        assert checksum(j)==x
        x=(x*31+17)%1000003
    assert checksum(500000)==417201 and checksum(1000000)==629554
    print('Fixed-work, affine-checksum, PID identity, time/counter and malformed evidence controls passed')

def write(out,payload):
    out.write_text(json.dumps(payload,indent=2)+'\n')

def host_control(path,n):
    p=subprocess.run([str(path),'host',str(n)],check=True,capture_output=True,text=True,timeout=170)
    lines=p.stdout.splitlines()
    if len(lines)!=2 or lines[0]!=f'work {n} {checksum(n)}' or not lines[1].startswith('host-time '):
        raise ValueError('host control did not execute exact workload')
    wall,cpu=map(float,lines[1].split()[1:])
    if not 0<cpu<=wall+.05:raise ValueError('invalid host workload timing')
    return {'wallSec':wall,'cpuSec':cpu,'iterationsPerCpuSec':n/cpu,'stdout':p.stdout}

def run(host):
    if os.environ.get('GITHUB_REPOSITORY')!='c933103/AndroidControl' or os.environ.get('GITHUB_EVENT_NAME')!='push' or os.environ.get('RUNNER_ENVIRONMENT')!='github-hosted':
        raise RuntimeError('not disposable hosted diagnostic')
    sdk=Path(os.environ['ANDROID_HOME']); ident=module('recorder-runtime-identity')
    out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    if host=='kvm':
        acl=module('recorder-kvm-scoped-acl')
        if not acl.scoped(os.environ) or os.environ.get('RECORDER_KVM_ACL_CPU')!='1':raise RuntimeError('wrong KVM scope')
        kvm=module('recorder-kvm-idle-control')
        obs=ident.verify_comparison(ident.collect(sdk,'35',min_cpus=1),sdk,'35',profile='37.3.10-kvm1')
        if not obs['complete']:raise RuntimeError('identity not matched')
    elif host=='hvf':
        if os.environ.get('GITHUB_REF')!='refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223' or os.environ.get('RUNNER_OS')!='macOS':raise RuntimeError('wrong HVF scope')
        matched=module('recorder-hvf-trace');stack=module('recorder-hvf-stack')
        obs=ident.collect(sdk,'35',min_cpus=1)
        ver=subprocess.run([str(sdk/'emulator/emulator'),'-no-window','-version'],check=True,capture_output=True,text=True,timeout=10).stdout
        if not matched.identity_valid(obs,'35',ver):raise RuntimeError('identity not matched')
    else:raise ValueError('unsupported host')
    write(out/'guest-progress-identity.json',obs)
    if obs.get('guestOnlineCpus')!=1:raise RuntimeError('expected one running guest CPU')
    host_bin=Path(os.environ['RECORDER_NATIVE_HOST'])
    guest_bin=Path(os.environ['RECORDER_NATIVE_GUEST'])
    guest_path='/data/local/tmp/recorder-native-work-'+os.environ['GITHUB_RUN_ID']
    if not re.fullmatch(r'/data/local/tmp/recorder-native-work-\d+',guest_path):raise ValueError('invalid guest path')
    result={'scope':'pre-install fixed native arithmetic, not recorder acceptance','host':host,
            'hostPlatform':platform.platform(),'hostMachine':platform.machine(),
            'guestBinarySha256':hashlib.sha256(guest_bin.read_bytes()).hexdigest(),
            'hostBinarySha256':hashlib.sha256(host_bin.read_bytes()).hexdigest(),
            'compiler':os.environ['RECORDER_NATIVE_COMPILER'],'rows':[]}
    write(out/'guest-native-summary.json',result)
    all_rows=result['rows']
    subprocess.run(['adb','push',str(guest_bin),guest_path],check=True,timeout=30)
    try:
        device_hash=subprocess.run(['adb','shell','sha256sum',guest_path],check=True,capture_output=True,text=True,timeout=10).stdout.split()[0]
        if device_hash!=result['guestBinarySha256']:raise ValueError('guest binary transfer mismatch')
        result['deviceBinarySha256']=device_hash
        write(out/'guest-native-summary.json',result)
        subprocess.run(['adb','shell','chmod','700',guest_path],check=True,timeout=10)
        time.sleep(30)
        return guest_runs(host,kvm if host=='kvm' else stack,host_bin,guest_path,out,result,all_rows)
    finally:
        subprocess.run(['adb','shell','rm','-f',guest_path],check=True,timeout=20)

def guest_runs(host,witness,host_bin,guest_path,out,result,all_rows):
    for n in (150000000,300000000):
        row={'iterationsRequested':n,'hostNativeBefore':host_control(host_bin,n)};all_rows.append(row)
        if host=='kvm':h0=witness.snapshot()
        else:h0=witness.capture()
        t0=time.monotonic_ns()
        try:
            p=subprocess.run(['adb','shell','timeout','150',guest_path,'guest',str(n)],capture_output=True,text=True,timeout=170)
        except subprocess.TimeoutExpired:
            row['error']='host timeout';write(out/'guest-native-summary.json',result);return 2
        t1=time.monotonic_ns()
        if host=='kvm':h1=witness.snapshot()
        else:h1=witness.capture()
        row.update(exit=p.returncode,hostElapsedSec=(t1-t0)/1e9,stdout=p.stdout,stderr=p.stderr)
        if host=='kvm':
            row['hostVcpu']=witness.compare_host(h0,h1)
            measured=witness.measured_guest_threads(h0,h1)
            positive=[(key,v) for key,v in (measured or {}).items() if v['guestTicks']>0]
            row['hostDirectGuestWitness']={'qualified':False}
            if len(positive)==1 and h0.get('process') and h1.get('process'):
                key,v=positive[0]; elapsed=(v['afterNs']-v['beforeNs'])/1e9
                hz=h0['clockTicksPerSec'];total=h1['process']['guestTicks']-h0['process']['guestTicks']
                if elapsed>0 and hz==h1['clockTicksPerSec'] and abs(total-v['guestTicks'])<=max(3,elapsed*.02*hz):
                    row['hostDirectGuestWitness']={'qualified':True,'identity':list(key),'guestTicks':v['guestTicks'],
                        'processGuestTicks':total,'elapsedSec':elapsed,'guestFraction':v['guestTicks']/hz/elapsed}
            # Retain raw host process and thread readings for independent comparison.
            row['hostBefore']=h0;row['hostAfter']=h1
        else:row['hostStackStable']=bool(h0 and h1 and h0==h1)
        row['hostNativeAfter']=host_control(host_bin,n)
        if p.returncode!=0:
            write(out/'guest-native-summary.json',result);return 2
        try:row['guest']=parse(p.stdout,n,(t1-t0)/1e9)
        except ValueError as e:
            row['error']=str(e);write(out/'guest-native-summary.json',result);return 2
        write(out/'guest-native-summary.json',result)
    qualified=all(row.get('hostStackStable') if host=='hvf' else row['hostDirectGuestWitness']['qualified'] for row in all_rows)
    result['hostWitnessQualified']=qualified;write(out/'guest-native-summary.json',result)
    return 0 if qualified else 2

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif len(sys.argv)==3 and sys.argv[1]=='run':sys.exit(run(sys.argv[2]))
    else:sys.exit(2)
