"""Classify the matched numeric wake windows from the original, unmodified traces."""
from pathlib import Path
from collections import defaultdict,Counter
import sys,json,hashlib,zipfile,itertools
import occupancy
assert __debug__
compare=occupancy.encoder.compare
source=Path(__file__).resolve().parent
def load(name,digest):
    data=(source/name).read_bytes()
    assert hashlib.sha256(data).hexdigest()==digest
    return json.loads(data)
regs=load('observed.json','8caf79425d8115904c800ff8b850648d872c5afcc92e7f77cddee9d2e6977e2d')
peer=load('precommand.json','659de319af501c9b5cfdb93ecec09898a9452a7b23f183f8a281000d16b107d9')
epochs=load('../20270101-encoder/observed.json','a5929920ef6867dce9d54c0c8ed0cb5062ba6dcf0473119f73a96793462fdb88')
def run(path,i):
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==occupancy.encoder.digests[i]
    with zipfile.ZipFile(path) as z:
        payload=z.read('arm/guest-scheduler-binder.pftrace')
    sched,events,tx,rx,names,owners,ids,_=compare.extract(payload)
    start=epochs[i]['started_ms']*1000000
    wakes=defaultdict(list);switches=defaultdict(list)
    for tag,packet in compare.fields(payload):
        for typ,m in compare.fields(packet):
            if typ!=1:continue
            fields=list(compare.fields(m));cpu=dict(fields)[1]
            for k,b in fields:
                if k!=4:continue
                v=defaultdict(list)
                for j,values in compare.fields(b):
                    if j!=5:v[j].extend(compare.packed(values))
                for t,p,prio in zip(itertools.accumulate(v[1]),v[3],v[4],strict=True):
                    switches[(t-start,p)].append((cpu,prio))
                for t,p,c,prio in zip(itertools.accumulate(v[7]),v[8],v[9],v[10],strict=True):
                    wakes[(t-start,p)].append((c,prio))
    assert sum(map(len,wakes.values()))==sum(map(len,events.values()))
    assert sum(map(len,switches.values()))==sum(map(len,sched.values()))
    joins=defaultdict(list)
    for k,(t,*_) in tx.items():
        if k in rx:joins[(t-start,rx[k][0]-start)].append(rx[k][1])
    def observe(m,n,p):
        (target,wp),=wakes[(m,p)]
        (cpu,sp),=switches[(n,p)]
        return [wp,sp,target,cpu,n-m]
    info={}
    for key,r in regs[i].items():
        hist=[]
        for row in r:
            t=epochs[i]['early'] if key=='early' else epochs[i]
            line=t['ordered'][row['ordinal']-1]
            index=1+2*int(row['reply'])
            p,=joins[tuple(line[index:index+2])]
            result=observe(row['from_ns'],row['to_ns'],p)
            assert result[3]==row['next_cpu']
            hist.append(result)
        info[key]=hist
    system,=[a for a,b in owners.items() if b=={'system_server'}]
    for label,rec in peer[i]['encoder'].items():
        tid,=[t for t in names if ids[t]=={system} and set(names[t])=={label} and (label!='system_server' or t==system)]
        info[label]=[observe(m,n,tid) for m,n in rec['pairs']]
    # Compare the effective priority at both recorded endpoints, not a
    # userspace nice setting or a policy inferred from a task name.
    buckets=defaultdict(int)
    large=[];allrows=regs[i]['first30']
    assert len(allrows)==50
    for row,pr in zip(allrows,info['first30'],strict=True):
        assert pr[0:2]==[110,110]
        a,b,cpu=row['from_ns'],row['to_ns'],row['next_cpu']
        seq=sched[cpu];count=0
        for (x,pid,_),(y,_,_) in itertools.pairwise(seq):
            t=max(0,min(b,y-start)-max(a,x-start))
            if not t:continue
            priority,=[z for c,z in switches[(x-start,pid)] if c==cpu]
            count+=t
            buckets['idle' if not pid else 'numeric_lt_110' if priority<110 else
                    'numeric_eq_110' if priority==110 else 'numeric_gt_110']+=t
        assert count==b-a
        if b-a>=20000000:large.append((a,b,cpu))
    # Within each long window, did some other thread wake and get
    # scheduled on the same CPU before the receiver? No comm or PID output.
    windows=[Counter() for _ in large]
    runs=defaultdict(list)
    for cpu,seq in sched.items():
        for (a,t,_),(b,_,state) in itertools.pairwise(seq):
            if t:runs[t].append((a-start,b-start,state,cpu))
    for tid,ranges in runs.items():
        # Conservative: require a uniquely known owning process.
        if len(ids[tid])!=1:continue
        for (_,off,state,_),(on,_,_,core) in itertools.pairwise(sorted(ranges)):
            if state!=1:continue
            for j,(a,b,cpu) in enumerate(large):
                if not a<on<b or core!=cpu:continue
                found=[m-start for m in events[tid] if off<=m-start<=on]
                if len(found)!=1 or not a<found[0]<on:continue
                wp,sp,target,current,wait=observe(found[0],on,tid)
                assert current==cpu
                if wp==sp and wp>110:
                    windows[j]['larger_numeric']+=1
                    if wait<1000000:windows[j]['under_1ms']+=1
                if wp==sp==110:windows[j]['same_numeric']+=1
                break
    return {'directions':info,'occupancy_ns':buckets,'long':windows}
if __name__=='__main__':
    assert len(sys.argv)==3
    print(json.dumps([run(p,i) for i,p in enumerate(sys.argv[1:])],indent=2,sort_keys=True))
