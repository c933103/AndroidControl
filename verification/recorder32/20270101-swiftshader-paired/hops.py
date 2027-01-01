"""Join Binder transaction delivery with the destination thread's scheduler events.
Requires compare.py from verification/recorder32/20270101-swiftshader-paired.
Input is one synthetic trace zip whose digest comes from the Actions artifact listing.
"""
import bisect,hashlib,itertools,json,sys,zipfile
from collections import defaultdict,Counter
from pathlib import Path
import compare
assert __debug__

def run(archive,expected):
    assert hashlib.sha256(Path(archive).read_bytes()).hexdigest()==expected
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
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
        # Only count the final, unambiguous wake during this same delivery.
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
    result={'sha256':expected,'vcpus':len(sched),'passed':report['passed'],'trace_idle_cpu_ns':idle,
            'precommand_elapsed_ns':base1-base0,'first_decoder':None}
    if not phases['windows']:return result
    w=phases['windows'][0]
    if w.get('media_type') is None or w.get('query') is None:return result
    tid=w['allocationTid']; a=w['media_type']*10**6; b=w['query']*10**6
    assert w['codec']=='c2.android.aac.decoder' and ids[tid]=={app}
    assert names[tid].most_common()[0][0]=='MediaCodec_loop'
    out=sorted((ts,k) for k,(ts,q,p,r) in tx.items() if a<=ts<b and q==tid and p==svc and r==0)
    legs=[];back=[];raw=[];unmatched=[]
    for i,(ts,key) in enumerate(out):
        tr,t=rx[key]
        assert ids[t]=={svc}
        end=out[i+1][0] if i+1<len(out) else b
        if tr>end:
            unmatched.append(i+1);continue
        choices=[k for k,(t2,r,p,reply) in tx.items() if reply and tr<=t2<end and r==t and p==app and k in rx and rx[k][1]==tid and t2<=rx[k][0]<=end]
        if len(choices)!=1:
            unmatched.append(i+1);continue
        k=choices[0]; outgoing=hop(key);incoming=hop(k)
        legs.append(outgoing);back.append(incoming)
        raw.append([i+1,ts-a,tr-a,tx[k][0]-a,rx[k][0]-a,*outgoing[1:],*incoming[1:]])
    result['first_decoder']=dict(window_ns=b-a,requests=len(out),unpaired=unmatched,request_types=[tx_type[k] for _,k in out],
                                 outgoing=total(legs),returning=total(back),ordered=raw)
    return result

if __name__=='__main__':
    print(json.dumps(run(*sys.argv[1:]),sort_keys=True,indent=2))
