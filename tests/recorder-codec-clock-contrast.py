#!/usr/bin/env python3
"""Bounded diagnostic only: same installed-media command and low-load guest clock snapshots.
Observer still adds small load; this does not supersede unmodified acceptance.
"""
import hashlib, importlib.util, json, math, os, re, subprocess, sys, tempfile, time
from pathlib import Path
from decimal import Decimal
RUNNER_BLOB='d258aa4fb65ce6b0144517829fd5b517f01acb97'
ORIGINAL=b'python3 tests/recorder-command.py "$package" "$media_mode" "$runner"'
WRAPPED=b'python3 tests/recorder-codec-clock-contrast.py during '+ORIGINAL
OUT=Path('recorder-media-results')
N=13
SCRIPT="""i=0
while [ "$i" -lt 13 ]; do
 IFS= read -r u1 < /proc/uptime || exit 2
 IFS= read -r c < /proc/stat || exit 2
 IFS= read -r u2 < /proc/uptime || exit 2
 printf '%s|%s|%s\\n' "$u1" "$c" "$u2"
 i=$((i+1))
 if [ "$i" -lt 13 ]; then sleep 0.25 || exit 2; fi
done
"""
def module(name):
    p=Path(__file__).with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def splice(raw):
    assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==RUNNER_BLOB
    assert raw.count(ORIGINAL)==2
    r=raw.replace(ORIGINAL,WRAPPED)
    assert r.replace(WRAPPED,ORIGINAL)==raw
    return r
def qualify(row,lifecycle):
    # Guest /proc/uptime and Android elapsedRealtime both count boot time.
    # Uptime has 10ms granularity: trim each edge, then compute overlap.
    a=Decimal(str(row['guest']['begin'].get('hi',row['guest']['begin']['uptimeSec'])))*1000+10
    b=Decimal(str(row['guest']['end'].get('lo',row['guest']['end']['uptimeSec'])))*1000-10
    if b<=a:return {'qualified':False,'overlapMs':0}
    intervals=[];active=None;which=None
    for e in lifecycle:
        ev=e.get('event','');t=Decimal(e['elapsedMs'])
        if ev in ('encoder-create-request','decoder-create-request'):
            active=t;which=ev.split('-')[0]
        elif ev in ('encoder-released','decoder-released') and active is not None and ev.startswith(which+'-'):
            if t>=active:intervals.append((active,t,which))
            active=which=None
    # An open interval cannot establish completed observed active codec work.
    matches=[(max(Decimal(0),min(b,y)-max(a,x)),x,y,k) for x,y,k in intervals]
    total=sum((x[0] for x in matches),Decimal(0))
    return {'qualified':total/(b-a)>=Decimal('0.5'),'overlapMs':float(total),'sampleMs':float(b-a),
            'overlapFraction':float(total/(b-a)),'fullyInsideOneCodecInterval':any(x[0]==b-a for x in matches),
            'intervals':[{'startMs':float(x),'endMs':float(y),'codec':k,'overlapMs':float(o)} for o,x,y,k in matches if o>0]}
def parse_clock(text,host_sec):
    rows=[]
    for line in text.splitlines():
        parts=line.split('|')
        if len(parts)!=3:raise ValueError('unparseable snapshot')
        u1,u2=([float(x) for x in parts[i].split()] for i in (0,2))
        if len(u1)!=2 or len(u2)!=2 or not all(math.isfinite(x) and x>=0 for x in u1+u2) or u2[0]<u1[0] or u2[0]-u1[0]>.05:raise ValueError('unqualified read bracket')
        c=parts[1].split()
        if c[0]!='cpu' or len(c)<9:raise ValueError('aggregate CPU row absent')
        ticks=[int(x) for x in c[1:9]]
        if min(ticks)<0:raise ValueError('negative ticks')
        rows.append({'lo':u1[0],'hi':u2[0],'uptimeSec':(u1[0]+u2[0])/2,'ticks':ticks})
    if len(rows)!=N:raise ValueError('missing snapshots')
    rates=[]
    for a,b in zip(rows,rows[1:]):
        dt=b['uptimeSec']-a['uptimeSec'];delta=[y-x for x,y in zip(a['ticks'],b['ticks'])]
        if dt<.19 or dt>2.0 or min(delta)<0:raise ValueError('non-monotone clocks/counters')
        rates.append({'intervalSec':dt,'aggregateTicksPerSec':sum(delta)/dt,'delta':delta})
    elapsed=rows[-1]['uptimeSec']-rows[0]['uptimeSec']
    if elapsed<2.8 or elapsed>20 or host_sec<elapsed-.1:raise ValueError('unqualified elapsed clock')
    delta=[y-x for x,y in zip(rows[0]['ticks'],rows[-1]['ticks'])]
    return {'begin':rows[0],'end':rows[-1],'elapsedSec':elapsed,'aggregateTicksPerGuestSec':sum(delta)/elapsed,'aggregateTicks':sum(delta),'rates':rates,'rows':rows}
def sample(label):
    t=time.monotonic();p=subprocess.run(['adb','shell','sh','-s'],input=SCRIPT,capture_output=True,text=True,timeout=30)
    row={'label':label,'exit':p.returncode,'hostElapsedSec':time.monotonic()-t,'stdout':p.stdout,'stderr':p.stderr}
    if p.returncode==0:
        try:row['guest']=parse_clock(p.stdout,row['hostElapsedSec'])
        except ValueError as e:row['error']=str(e)
    return row
def scope():
    assert os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl'
    assert os.environ.get('GITHUB_EVENT_NAME')=='push' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    assert os.environ.get('GITHUB_REF')=='refs/heads/diagnostic/recorder32-kvm-scoped-acl' and os.environ.get('RUNNER_OS')=='Linux'
    acl=module('recorder-kvm-scoped-acl')
    assert acl.scoped(os.environ) and os.environ.get('RECORDER_KVM_ACL_CPU')=='2' and os.environ.get('RECORDER_KVM_ACL_APPLICATION')=='manager'
def during(cmd):
    scope()
    expected=['python3','tests/recorder-command.py','org.androidcontrol.app','integration','org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation']
    assert cmd==expected, 'original command or application changed'
    out=OUT/'codec-clock-contrast.json'
    result={'scope':'low-load clock sampling alongside unchanged installed-media command','originalExit':None,'samples':[]}
    def checkpoint():write(out,result)
    def add(label):
        try:result['samples'].append(sample(label))
        except (OSError,subprocess.TimeoutExpired) as e:result['samples'].append({'label':label,'error':type(e).__name__})
        checkpoint()
    add('pre-media-after-install')
    child=subprocess.Popen(cmd)
    try:
        # Wait for actual current instrumentation marker, not a fixed sleep.
        start=time.monotonic(); observed=False
        while child.poll() is None and time.monotonic()-start<180:
            try:t=(OUT/'instrumentation.txt').read_text(errors='replace')
            except FileNotFoundError:t=''
            if 'INSTRUMENTATION_STATUS: recorder_media_stage=media-returned' in t:break
            if 'INSTRUMENTATION_STATUS: recorder_media_stage=application-idle' in t:
                observed=True
                break
            time.sleep(.05)
        result['applicationIdleObserved']=observed
        if observed:
            for i in range(1):
                if child.poll() is not None:break
                try:t=(OUT/'instrumentation.txt').read_text(errors='replace')
                except FileNotFoundError:t=''
                if 'INSTRUMENTATION_STATUS: recorder_media_stage=media-returned' in t:break
                add('during-candidate-'+str(i+1))
        # Existing supervisor owns original command timeout and cleanup.
        rc=child.wait()
        result['originalExit']=rc;checkpoint()
    finally:
        if child.poll() is None:
            # Never leave an uncontrolled original command behind;
            # its existing cleanup normally completes before this branch.
            child.wait(timeout=380)
    add('post-media-after-cleanup')
    return rc
def timer_identity():
    probes={
       'kernel':['uname','-r'],
       'clocksource':['cat','/sys/devices/system/clocksource/clocksource0/current_clocksource'],
       'clockevent':['cat','/sys/devices/system/clockevents/clockevent0/current_device'],
       'online':['cat','/sys/devices/system/cpu/online'],
       'schedstats':['cat','/proc/sys/kernel/sched_schedstats'],
       'clk_tck':['getconf','CLK_TCK']
    }
    result={}
    for label,command in probes.items():
        t=time.monotonic()
        try:
            p=subprocess.run(['adb','shell',*command],capture_output=True,text=True,timeout=5)
            result[label]={'exit':p.returncode,'stdout':p.stdout[:1024],'stderr':p.stderr[:1024],'hostSec':time.monotonic()-t}
        except (OSError,subprocess.TimeoutExpired) as e:result[label]={'error':type(e).__name__}
    return result
def run():
    scope()
    root=Path(os.environ['ANDROID_HOME']); ident=module('recorder-runtime-identity')
    obs=ident.verify_comparison(ident.collect(root,'35',min_cpus=2),root,'35',profile='37.3.10-kvm2')
    if not obs['complete'] or obs.get('guestOnlineCpus')!=2:raise ValueError('exact KVM guest mismatch')
    OUT.mkdir(exist_ok=True);write(OUT/'codec-clock-identity.json',obs)
    write(OUT/'codec-clock-timer-identity.json',timer_identity())
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes();g=splice(raw)
    with tempfile.TemporaryDirectory() as tmp:
        f=Path(tmp)/'runner.sh';f.write_bytes(g)
        rc=subprocess.run(['bash',str(f),'manager','integration','2','kvm-control']).returncode
    receipt=OUT/'codec-clock-contrast.json'
    if not receipt.exists():
        write(receipt,{'runnerExit':rc,'status':'clock-wrapper-not-entered','qualifiedActiveSamples':0})
        return rc if rc else 2
    data=json.loads(receipt.read_text())
    report=OUT/'report.json'
    if report.exists():
        media=json.loads(report.read_text()); original=json.loads((OUT/'media-command.json').read_text())
        assert media.get('runNonce')==original.get('nonce') and media.get('pid')==original.get('pid')
        for row in data['samples']:
            if row['label'].startswith('during') and 'guest' in row:row['activeCodecOverlap']=qualify(row,media.get('lifecycle',[]))
    data['runnerExit']=rc
    data['qualifiedActiveSamples']=sum(bool(r.get('activeCodecOverlap',{}).get('qualified')) for r in data['samples'])
    write(receipt,data)
    return rc if rc else (0 if data['qualifiedActiveSamples'] else 2)
def selftest():
    def raw(count,step=.25,rate=100):
        return '\n'.join(f'{10+i*step:.2f} 1.00|cpu {int(i*step*rate)} 0 0 0 0 0 0 0|{10+i*step:.2f} 1.00' for i in range(count))
    assert parse_clock(raw(13),3.25)['aggregateTicksPerGuestSec']==100
    assert parse_clock(raw(13,rate=50),3.25)['aggregateTicksPerGuestSec']==50
    assert parse_clock(raw(13,rate=200),3.25)['aggregateTicksPerGuestSec']==200
    for bad in (raw(12),raw(13,step=.1),raw(13).replace('cpu 75 ','cpu -1 '),raw(13).replace('10.00 1.00|cpu 0 0 0 0 0 0 0 0|10.00','10.00 1.00|cpu 0 0 0 0 0 0 0 0|10.10')):
        try:parse_clock(bad,3.25)
        except ValueError:pass
        else:raise AssertionError('bad clock evidence accepted')
    r={'guest':{'begin':{'uptimeSec':10.0},'end':{'uptimeSec':12.0}}}
    l=[{'event':'encoder-create-request','elapsedMs':10020},{'event':'encoder-released','elapsedMs':11020}]
    assert qualify(r,l)['overlapMs']==1000 and not qualify(r,l)['fullyInsideOneCodecInterval']
    assert not qualify(r,l[:1])['qualified']
    assert not qualify(r,[{'event':'encoder-create-request','elapsedMs':12001},{'event':'encoder-released','elapsedMs':13000}])['qualified']
    assert qualify(r,[{'event':'decoder-create-request','elapsedMs':9999},{'event':'decoder-released','elapsedMs':12001}])['fullyInsideOneCodecInterval']
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
    assert splice(raw).replace(WRAPPED,ORIGINAL)==raw
    for bad in (raw+b'\n',raw.replace(ORIGINAL,b'echo fake')):
        try:splice(bad)
        except AssertionError:pass
        else:raise AssertionError('changed runner accepted')
    print('clock/counter, codec overlap and exact runner splice controls passed')
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif sys.argv[1:]==['run']:sys.exit(run())
    elif sys.argv[1]=='during':sys.exit(during(sys.argv[2:]))
    else:sys.exit(2)
