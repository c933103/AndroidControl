#!/usr/bin/env python3
"""Bounded user-space timer contrast, independent of installed-media outcome."""
import hashlib,json,math,os,statistics,subprocess,sys,time
from pathlib import Path
OUT=Path('recorder-media-results')
PHASES={'absolute20':(20_000_000,100),'periodic20':(20_000_000,100),
        'absolute200':(200_000_000,10),'periodic200':(200_000_000,10)}
def parse(text,host_seconds):
    rows={p:{'clock':{},'aggregate':{},'sched':{},'wake':[]} for p in PHASES}
    lines=text.splitlines()
    if not lines or lines[-1]!='complete' or len(lines[0].split())!=2 or lines[0].split()[0]!='hz':raise ValueError('truncated')
    hz=int(lines[0].split()[1])
    if hz<=0:raise ValueError('bad hz')
    for line in lines[1:-1]:
        a=line.split();kind,p=a[:2]
        if kind not in ('clock','aggregate','sched','wake') or p not in rows:raise ValueError('unknown observation')
        if kind=='wake':
            if len(a)!=8:raise ValueError('wake record')
            rows[p]['wake'].append([int(x) for x in a[2:]])
        else:
            edge=a[2]
            if edge not in ('begin','end') or edge in rows[p][kind]:raise ValueError('duplicate/invalid edge')
            if kind=='aggregate':
                if a[3]!='cpu' or len(a)<12:raise ValueError('cpu row')
                values=[int(x) for x in a[4:12]]
            else:values=[int(x) for x in a[3:]]
            if len(values)!={'clock':7,'aggregate':8,'sched':3}[kind] or min(values)<0:raise ValueError('counter width')
            rows[p][kind][edge]=values
    out={'hz':hz,'hostSeconds':host_seconds,'phases':{}}
    total=0
    for p,(period,count) in PHASES.items():
        a=rows[p]
        if set(a['clock'])!={'begin','end'} or set(a['aggregate'])!={'begin','end'}:raise ValueError('missing edge')
        l,r=[a['clock'][k] for k in ('begin','end')]
        if not (0<=l[1]-l[0]<50_000_000 and 0<=r[1]-r[0]<50_000_000):raise ValueError('unqualified clock bracket')
        mono=(r[0]+r[1]-l[0]-l[1])/2
        diff=[y-x for x,y in zip(l,r)]
        if mono<period*count or min(diff)<0:raise ValueError('clock went backwards')
        delta=[y-x for x,y in zip(a['aggregate']['begin'],a['aggregate']['end'])]
        if min(delta)<0:raise ValueError('aggregate backwards')
        w=a['wake'];covered=0;late=[];start=None;prev=l[0]
        for i,row in enumerate(w,1):
            seq,times,cumulative,target,before,after=row
            if start is None:start=target-period
            if seq!=i or not 1<=times<=10000 or cumulative!=covered+times or target!=start+(covered+1)*period or before<prev or after<before or after<target or after>r[1] or ('absolute' in p and times!=1):raise ValueError('wake sequence')
            # Measure lateness of latest represented period, not first missed expiration.
            late.append(after-(target+(times-1)*period))
            if late[-1]<0:raise ValueError('expiration count exceeds clock')
            covered+=times;prev=after
        if not w or not count<=covered or len(w)>count:raise ValueError('incomplete phase')
        total+=mono
        sd=None
        if set(a['sched'])=={'begin','end'}:
            sd=[y-x for x,y in zip(a['sched']['begin'],a['sched']['end'])]
            if min(sd)<0:raise ValueError('sched backwards')
        out['phases'][p]={'guestSeconds':mono/1e9,'rawSeconds':diff[2]/1e9,'boottimeSeconds':diff[3]/1e9,
            'cpuSeconds':diff[4]/1e9,'voluntarySwitches':diff[5],'involuntarySwitches':diff[6],
            'aggregateTicks':delta,'aggregateTicksPerGuestSecond':sum(delta)/(mono/1e9),
            'wakeReads':len(w),'expirations':covered,'coalesced':covered-len(w),'lateP50Ms':statistics.median(late)/1e6,
            'lateP95Ms':sorted(late)[math.ceil(.95*len(late))-1]/1e6,'lateMaxMs':max(late)/1e6,'schedDelta':sd}
    if host_seconds+0.1<total/1e9:raise ValueError('host/guest elapsed mismatch')
    return out
def command(cmd,timeout=35):
    t=time.monotonic()
    try:
        p=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
        return dict(exit=p.returncode,stdout=p.stdout,stderr=p.stderr,hostSeconds=time.monotonic()-t)
    except (subprocess.TimeoutExpired,OSError) as e:return dict(error=type(e).__name__,hostSeconds=time.monotonic()-t)
def run():
    assert os.environ['GITHUB_REPOSITORY']=='c933103/AndroidControl'
    assert os.environ['GITHUB_EVENT_NAME']=='push' and os.environ['RUNNER_ENVIRONMENT']=='github-hosted'
    assert os.environ['GITHUB_REF'] in ('refs/heads/diagnostic/recorder32-kvm-scoped-acl','refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223')
    assert os.environ['RUNNER_OS'] in ('Linux','macOS')
    witness=OUT/'timer-witness'/'guest';receipt=json.loads((witness.parent/'receipt.json').read_text())
    assert hashlib.sha256(witness.read_bytes()).hexdigest()==receipt['sha256'] and witness.stat().st_size==receipt['bytes']
    assert receipt['sourceBlob']==hashlib.sha1(b'blob '+str(Path('tests/recorder-native-timer.c').stat().st_size).encode()+b'\0'+Path('tests/recorder-native-timer.c').read_bytes()).hexdigest()
    path='/data/local/tmp/recorder32-timer-'+os.environ['GITHUB_RUN_ID']
    assert path.rsplit('-',1)[-1].isdigit()
    record={'scope':'ordinary guest pre/post timer probes; original media attempt independent','witness':receipt,'probes':{}}
    save=lambda:(OUT/'native-timer-contrast.json').write_text(json.dumps(record,indent=2)+'\n')
    record['push']=command(['adb','push',str(witness),path])
    record['chmod']=command(['adb','shell','chmod','700',path]) if record['push'].get('exit')==0 else {'skipped':True}
    def probe(label):
        if record['chmod'].get('exit')!=0:
            record['probes'][label]={'status':'push-or-chmod-failed'};save();return
        r=command(['adb','shell','timeout','35',path],45);record['probes'][label]=r
        if r.get('exit')==0:
            try:r['parsed']=parse(r['stdout'],r['hostSeconds'])
            except (ValueError,IndexError) as e:r['error']=str(e)
        save()
    try:
        probe('pre')
        record['originalExit']=subprocess.run(['python3','tests/recorder-codec-clock-contrast.py','run']).returncode
        save()
        probe('post')
    finally:
        record['cleanup']=command(['adb','shell','rm','-f',path])
        save()
    return record['originalExit'] if record['originalExit'] else (0 if all('parsed' in r for r in record['probes'].values()) and len(record['probes'])==2 and record['cleanup'].get('exit')==0 else 2)
def selftest(path):
    s=Path(path).read_text()
    a=parse(s,15)
    assert len(a['phases'])==4 and all(x['guestSeconds']>=2 for x in a['phases'].values())
    lines=s.splitlines()
    wake=next(x for x in lines if x.startswith('wake absolute20 '))
    edges=next(x for x in lines if x.startswith('clock absolute20 end '))
    for bad in (s.replace('complete',''),s.replace(wake,wake+'\n'+wake,1),s.replace(edges,'',1),s.replace(wake,'wake absolute20 1 2 2 1 1 1',1)):
        try:parse(bad,15)
        except (ValueError,IndexError):pass
        else:raise AssertionError('invalid evidence accepted')
    try:parse(s,1)
    except ValueError:pass
    else:raise AssertionError('host elapsed mismatch accepted')
    print(json.dumps(a,indent=2))
if __name__=='__main__':
    if sys.argv[1:]==['run']:sys.exit(run())
    elif len(sys.argv)==3 and sys.argv[1]=='--self-test':selftest(sys.argv[2])
    else:sys.exit(2)
