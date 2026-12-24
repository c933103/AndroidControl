#!/usr/bin/env python3
"""Synthetic pre-install guest execution witness, never installed media acceptance."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

GUEST_SCRIPT = r'''
set -eu
n=$1
case "$n" in 500000|1000000|50000|100000) ;; *) exit 2;; esac
snap() {
  label=$1
  IFS= read -r u < /proc/uptime
  IFS= read -r s < /proc/$$/schedstat
  IFS= read -r p < /proc/$$/stat
  IFS= read -r a < /proc/stat
  printf '%s uptime %s\n%s sched %s\n%s stat %s\n%s aggregate %s\n' "$label" "$u" "$label" "$s" "$label" "$p" "$label" "$a"
}
printf 'hz %s\n' "$(getconf CLK_TCK)"
i=0; x=123
snap begin
while [ "$i" -lt "$n" ]; do
    x=$(( (x * 31 + 17) % 1000003 ))
    i=$((i + 1))
done
snap end
printf 'work %s %s\n' "$i" "$x"
'''

def module(name):
    path=Path(__file__).with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m

def checksum(n):
    x=123
    for _ in range(n):
        x=(x*31+17)%1000003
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
    print('Fixed-work, PID identity, time/counter and malformed evidence controls passed')

def write(out,payload):
    out.write_text(json.dumps(payload,indent=2)+'\n')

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
    time.sleep(30)
    # No APK, no permissions or settings changes. stdin to one ordinary shell,
    # two separately bounded synthetic integer loops; no file left on device.
    all_rows=[];result={'scope':'pre-install fixed synthetic guest shell work, not recorder acceptance','host':host,'rows':all_rows}
    for n in (500000,1000000):
        row={'iterationsRequested':n};all_rows.append(row)
        if host=='kvm':h0=kvm.snapshot()
        else:h0=stack.capture()
        t0=time.monotonic_ns()
        try:
            p=subprocess.run(['adb','shell','timeout','150','sh','-s','--',str(n)],input=GUEST_SCRIPT,capture_output=True,text=True,timeout=170)
        except subprocess.TimeoutExpired:
            row['error']='host timeout';write(out/'guest-progress-summary.json',result);return 2
        t1=time.monotonic_ns()
        if host=='kvm':h1=kvm.snapshot()
        else:h1=stack.capture()
        row.update(exit=p.returncode,hostElapsedSec=(t1-t0)/1e9,stdout=p.stdout,stderr=p.stderr)
        if host=='kvm':
            row['hostVcpu']=kvm.compare_host(h0,h1)
            measured=kvm.measured_guest_threads(h0,h1)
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
        if p.returncode!=0:
            write(out/'guest-progress-summary.json',result);return 2
        try:row['guest']=parse(p.stdout,n,(t1-t0)/1e9)
        except ValueError as e:
            row['error']=str(e);write(out/'guest-progress-summary.json',result);return 2
        write(out/'guest-progress-summary.json',result)
    qualified=all(row.get('hostStackStable') if host=='hvf' else row['hostDirectGuestWitness']['qualified'] for row in all_rows)
    result['hostWitnessQualified']=qualified;write(out/'guest-progress-summary.json',result)
    return 0 if qualified else 2

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif len(sys.argv)==3 and sys.argv[1]=='run':sys.exit(run(sys.argv[2]))
    else:sys.exit(2)
