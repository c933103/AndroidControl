"""Precommand negative controls: matched observation length, no new emulator activity."""
from pathlib import Path
import hashlib,sys,itertools,zipfile,json,bisect
from collections import defaultdict
assert __debug__
sys.path.insert(0,str(Path(__file__).resolve().parent))
import occupancy as paired

def percentile(xs,p):
    if not xs:return None
    return sorted(xs)[(len(xs)*p+99)//100-1]

def inspect(path,n):
    assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==paired.encoder.digests[n-1]
    with zipfile.ZipFile(path) as z:
        rec=json.loads(z.read('arm/guest-scheduler-binder.json'))
        trace=z.read('arm/guest-scheduler-binder.pftrace')
        assert rec['trace_started'] and rec['trace_stop_verified'] and rec['pull_verified']
        assert not rec['errors'] and rec['trace_sha256']==hashlib.sha256(trace).hexdigest()
        assert rec['precommand_idle_qualified'] and rec['idle_gate_matches_terminal_identity']
    sched,w,tx,rx,names,pids,own,_=paired.encoder.compare.extract(trace)
    end=rec['precommand_guest_end_ns'];start=end-10000000000
    assert rec['precommand_guest_start_ns']<=start<end
    assert set(sched)==set(range(n))
    assert all(line[0][0]<start and line[-1][0]>end for line in sched.values())
    system,=[pid for pid,labels in pids.items() if labels=={'system_server'}]
    times=defaultdict(list)
    for cpu,seq in sched.items():
        for (x,t,_),(y,_,state) in itertools.pairwise(seq):
            if t:times[t].append((x,y,state))
    def sample_interval(start,end):
        rows={}
        for label in ['SensorService','android.ui','system_server']:
            matches=[t for t in names if own[t]=={system} and set(names[t])=={label} and (label!='system_server' or t==system)]
            assert len(matches)==1, label
            t,=matches
            starts=sorted(times[t])
            sample=sorted(m for m in w[t] if start<=m<end)
            assert len(set(sample))==len(sample)
            result=[]
            for pos,((_,off,state),(on,_,_)) in enumerate(itertools.pairwise(starts),1):
                if on<start or off>=end:continue
                assert off<=on
                if state==0 or off<start or on>=end:continue
                match=[m for m in sample if off<=m<=on]
                if len(match)==1:
                    m,=match
                    assert bisect.bisect_right(starts,(m,float('inf'),float('inf')))==pos or m==on
                    result.append([m-start,on-start])
            assert len(result)<=len(sample)
            waits=[y-x for x,y in result]
            rows[label]=dict(wakes=len(sample),pairs=result,p50_ns=percentile(waits,50),
                p95_ns=percentile(waits,95),over20ms=sum(q>=20000000 for q in waits))
        return rows
    origin=json.loads((Path(__file__).resolve().parent.parent/'20270101-encoder'/'observed.json').read_bytes())[n-1]
    t=origin['started_ms']*1000000; stop=t+origin['ordered'][29][4]
    assert end<t<stop and all(line[-1][0]>stop for line in sched.values())
    return dict(baseline=sample_interval(start,end),encoder=sample_interval(t,stop))
if __name__=='__main__':
    assert len(sys.argv)==3
    print(json.dumps([inspect(p,n) for n,p in enumerate(sys.argv[1:],1)],indent=2,sort_keys=True))
