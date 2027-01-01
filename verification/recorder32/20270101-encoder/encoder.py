"""Compare the first AAC encoder creation interval on two synthetic test guests.
Run: python3 encoder.py 11.zip 21.zip > reproduced.json
The sibling comparison reader is shared with the earlier decoder experiment.
"""
import bisect,hashlib,itertools,json,sys,zipfile
from collections import defaultdict,Counter
from pathlib import Path
base=Path(__file__).resolve().parent.parent/'20270101-swiftshader-paired'
assert hashlib.sha256((base/'compare.py').read_bytes()).hexdigest()=='d9dbd06084767103bdac6d25188fba9a947f99dc0cff1ea16c087c5eb1429762'
sys.path.insert(0,str(base))
import compare
digests=['68e8b12fe6b989d33e6ad6eaae636a0b6b3d3fff39a7ee4b20211cfa41475d5d',
         '78bd07edfa57c1ed64832e98392d53eba3a1906687346fe48680312516c85de9']
assert __debug__

def run(archive,n):
    expected=digests[n-1]
    assert hashlib.sha256(Path(archive).read_bytes()).hexdigest()==expected
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist())==len(set(z.namelist())) and z.testzip() is None
        assert z.read('arm/trace-original-mode.txt').strip()==b'1'
        assert z.read('arm/guest-cpu-topology.txt').decode().split()==['0' if n==1 else '0-1']*3
        if n==1:
            msg=b'903.459  3937  4076 W CCodec  : [c2.android.aac.encoder] previous call to allocate exceeded timeout'
            assert z.read('arm/app-codec.txt').count(msg)==1
        def read(name):return json.loads(z.read('arm/'+name+'.json'))
        rec=read('guest-scheduler-binder')
        stream=z.read('arm/guest-scheduler-binder.pftrace')
        assert rec['trace_started'] and rec['trace_stop_verified'] and rec['pull_verified']
        assert rec['trace_sha256']==hashlib.sha256(stream).hexdigest()
        sched,wakes,tx,rx,names,procs,ids,stats=compare.extract(stream)
        report,phases=read('report'),read('allocation-phases')
        assert report['runNonce']==phases['nonce'] and report['pid']==phases['pid']
        assert report['sdk']==35 and report['input']=='generated 440 Hz PCM, 48000 Hz stereo, one second'
        assert b'SwiftShader' in z.read('arm/guest-renderer.txt')
        assert [read('apk-identity')[s]['sha256'] for s in ('app','test')]==['35e3d941e3d557a82e06a577b595953bbf82cad33e4707a07de7db4315a1e86b','95ab7bcc98d77df39106fed0bca6863e98698b3fe562c5750196c24b0cc68485']
    # Match request code and flags as well as thread and ordinal; never inspect payloads.
    tx_type={}
    for _,pkt in compare.fields(stream):
        for t,bundle in compare.fields(pkt):
            if t!=1:continue
            for event_type,ev in compare.fields(bundle):
                if event_type!=2:continue
                for name,part in compare.fields(ev):
                    if name!=50:continue
                    x=dict(compare.fields(part))
                    tx_type[x[1]]=(x.get(6),x.get(7))
    assert set(tx_type)==set(tx)
    # All durations below are from the guest trace clock, not from subtracting a host timestamp.
    svc,=[p for p,s in procs.items() if s=={'media.swcodec'}]
    app=report['pid']
    timeline=defaultdict(list)
    for cpu,events in sched.items():
        for (a,thread,_),(b,_,state) in itertools.pairwise(events):
            if thread:timeline[thread].append((a,b,state))
    for line in timeline.values():line.sort()
    def hop(key):
        ts,src,_,_=tx[key]; end,dst=rx[key]
        assert end>=ts
        entries=timeline[dst]
        pos=bisect.bisect_right(entries,(end,float('inf'),float('inf')))-1
        # Require one unambiguous scheduler wake during this same delivery.
        # End must fall inside execution, previous switch-out precede the wake.
        if pos<1 or not(entries[pos][0]<=end<entries[pos][1]):
            return (end-ts,0,0,'not_on_core_at_marker')
        onset=entries[pos][0]
        if onset<=ts:return (end-ts,0,0,'already_running')
        prev=entries[pos-1]
        if prev[1]>onset:return (end-ts,0,0,'overlap')
        if prev[2]==0:return (end-ts,0,onset-max(ts,prev[1]),'runnable_prev_state_zero')
        ws=[t for t in wakes[dst] if max(ts,prev[1])<=t<=onset]
        if len(ws)!=1:return (end-ts,0,0,'ambiguous_or_no_wake')
        return (end-ts,onset-ws[0],0,'one_wake')
    def total(events):
        return dict(count=len(events),span_ns=sum(x[0] for x in events),
                    wake_to_switch_ns=sum(x[1] for x in events),
                    runnable_return_ns=sum(x[2] for x in events),
                    match=Counter(x[3] for x in events))
    base0=rec['precommand_guest_start_ns'];base1=rec['precommand_guest_end_ns']
    idle=0
    for line in sched.values():
        assert line[0][0]<=base0<base1<=line[-1][0]
        for (a,t,_),(b,_,_) in itertools.pairwise(line):
            if t==0:idle+=max(0,min(base1,b)-max(base0,a))
    assert set(sched)==set(range(n)) and not rec['errors']
    assert report['passed']==(n==2) and report['mode']=='integration'
    assert len(report['cases'])==(11 if n==2 else 0)
    enc=report['encoderObservations'][0]
    assert enc['codec'].split('/')[0]=='c2.android.aac.encoder'
    assert (enc['outcome'],enc['queuedFrames'])==(('failure',0) if n==1 else ('success',48000))
    la,lb=report['lifecycle'][1:3]
    assert la['event']=='encoder-create-request' and la['details']=='audio/mp4a-latm'
    assert lb['event']=='encoder-created' and lb['details'].startswith('c2.android.aac.encoder/')
    a,b=[x['elapsedMs']*10**6 for x in (la,lb)]
    assert base1<=a<b and all(line[0][0]<=a<b<=line[-1][0] for line in sched.values())
    # Do not merge a separate thread's calls into the codec loop.
    loops={q for ts,q,p,r in tx.values() if a<=ts<b and p==svc and r==0 and ids[q]=={app}
           and names[q].most_common(1)[0][0]=='MediaCodec_loop'}
    tid,=loops
    result=dict(sha256=expected,vcpus=n,passed=report['passed'],cases=len(report['cases']),
                pre_idle_ns=idle,pre_elapsed_ns=base1-base0,started_ms=la['elapsedMs'],finished_ms=lb['elapsedMs'],
                watchdog_offset_ns=903459*10**6-a if n==1 else None)
    out=sorted((ts,k) for k,(ts,q,p,r) in tx.items() if a<=ts<b and q==tid and p==svc and r==0)
    def pair_calls(out,stop):
        legs=[];back=[];raw=[];unmatched=[]
        for i,(ts,key) in enumerate(out):
            tr,t=rx[key]
            assert tr>=ts
            assert ids[t]=={tx[key][2]}
            end=out[i+1][0] if i+1<len(out) else stop
            if tr>end:
                unmatched.append(i+1);continue
            choices=[k for k,(t2,r,p,reply) in tx.items() if reply and tr<=t2<end and r==t and p==app and k in rx and rx[k][1]==tid and t2<=rx[k][0]<=end]
            if len(choices)!=1:
                unmatched.append(i+1);continue
            k=choices[0]; outgoing=hop(key);incoming=hop(k)
            legs.append(outgoing);back.append(incoming)
            raw.append([i+1,ts-a,tr-a,tx[k][0]-a,rx[k][0]-a,*outgoing[1:],*incoming[1:]])
        assert not unmatched
        assert all(0<=l[1]<=l[2]<=l[3]<=l[4]<=stop-a for l in raw)
        assert all(l[4]<=r[1] for l,r in itertools.pairwise(raw))
        return dict(service_requests=len(out),request_types=[tx_type[k] for _,k in out],
                    outgoing=total(legs),returning=total(back),ordered=raw)
    hw,=[p for p,s in procs.items() if s=={'/system/system_ext/bin/hwservicemanager'}]
    gold,=[p for p,s in procs.items() if s=={'/vendor/bin/hw/android.hardware.media.c2@1.0-service-goldfish'}]
    first=out[0][0]
    before=sorted((ts,k) for k,(ts,q,p,r) in tx.items() if a<=ts<first and q==tid and r==0)
    assert len(before)==23 and all(tx[k][2] in (hw,gold) for _,k in before)
    result['early']=pair_calls(before,first)
    result['early']['targets']=['H' if tx[k][2]==hw else 'G' for _,k in before]
    result.update(pair_calls(out,b))
    raw=result['ordered']
    # Identify events between complete requests straddling the watchdog log.
    if n==1:
        wd=result['watchdog_offset_ns']
        i,=[i for i,(l,r) in enumerate(itertools.pairwise(raw)) if l[4]+10**6<=wd<r[1]-10**6]
        t0,t1=a+raw[i][4],a+raw[i+1][1]
        def runs(thread):
            return [[max(st,t0)-a,min(en,t1)-a] for st,en,state in timeline[thread] if st<t1 and en>t0]
        watcher=4076
        assert tid==4074 and ids[watcher]=={app} and names[watcher].most_common(1)[0][0]=='CCodecWatchdog'
        assert any(st<=wd+10**6 and en>wd for st,en in runs(watcher))
        result['gap']=dict(after=i+1,start_ns=t0-a,end_ns=t1-a,watchdog_intervals=runs(watcher),
                           loop_intervals=runs(tid),loop_waking_ns=sorted(t-a for t in wakes[tid] if t0<=t<t1),
                           other_loop_tx=sum(t0<=st<t1 and q==tid for st,q,_,_ in tx.values()))
    scheduled=Counter()
    for line in sched.values():
        for (st,q,_),(en,_,_) in itertools.pairwise(line):
            dt=max(0,min(b,en)-max(a,st))
            if not dt:continue
            k=('idle' if q==0 else 'codec_loop' if q==tid else 'app_other' if ids[q]=={app} else
               'swcodec' if ids[q]=={svc} else 'other_or_unmapped')
            scheduled[k]+=dt
    assert sum(scheduled.values())==(b-a)*n
    result.update(window_ns=b-a,on_core_ns=scheduled)
    return result

if __name__=='__main__':
    assert len(sys.argv)==3
    pair=[run(path,i) for i,path in enumerate(sys.argv[1:],1)]
    print(json.dumps(pair,sort_keys=True,indent=2))
