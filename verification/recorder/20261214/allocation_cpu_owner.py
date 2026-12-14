"""Attribute guest vCPU switch intervals, not host CPU service or causal waits.

Input: the verified synthetic macOS artifact from Actions run 49138571322;
its ZIP digest is 3ad530d6b32f2c87cab74efa79b54ed590a7d8af5392d17e43d84e79f1f86064.
Use the adjacent recorder-guest-trace-readback.py retained with that run.
Usage: python3 allocation_cpu_owner.py path/to/readback.py unpacked-mac-dir
       python3 allocation_cpu_owner.py --self-test

The 5.524 s log-bounded allocation window has 3.149 s provably runnable,
0.059 s running and 2.317 s switched out with nonzero state. Within runnable
time, zygote64-labelled non-app process groups occupy 0.724 s and system_server 0.611 s of guest logical
slices; together about 42%, neither alone dominant. No slice lists idle
during those intervals. The names are trace-time process labels; they do not
identify what those processes were doing or whether the host descheduled
the virtual CPU across an interval assigned to them. Nonzero is not assumed
to mean blocked. The range survives shifting the rounded window ±1 ms.
"""
import collections, importlib.util, json, re, sys
from pathlib import Path
def attribute(events, tid, begin, end):
    if {row[1] for row in events["switch"]} != {0} or events["loss"] or events["clock"] or events["compressed"] or any(any(s.values()) for s in events["stats"]):
        raise ValueError("incomplete or nonmatching trace")
    rows=sorted((t,1,p,s) for t,c,p,s in events["switch"])
    if len({r[0] for r in rows})!=len(rows) or not rows[0][0]<begin<end<rows[-1][0]:
        raise ValueError("unbounded or ambiguous single CPU schedule")
    rows+= [(t,0,p,0) for t,p in events["wake"] if p==tid]
    last=begin; owner=None; state="unknown"; out=collections.Counter()
    for ts,typ,p,raw in sorted(rows):
        if ts>=end: break
        if ts>last:
            out[state,owner]+=ts-last; last=ts
        if typ:
            if p==tid: state="running"
            elif owner==tid: state="runnable" if raw==0 else "switched-out-nonzero"
            owner=p
        elif state!="running":
            state="runnable"
    if end>last: out[state,owner]+=end-last
    assert sum(out.values())==end-begin
    return out

def main(reader, d):
    spec=importlib.util.spec_from_file_location("reader", reader)
    m=importlib.util.module_from_spec(spec); sys.modules[spec.name]=m; spec.loader.exec_module(m)
    m.verify_receipts(d)
    data=(d/"guest-sched.perfetto-trace").read_bytes()
    ev,tids=m.read_trace(data)
    proc=collections.defaultdict(set)
    for k,p in m.wire(data):
        for tree in m.grouped(p)[2]:
            for row in m.grouped(tree)[1]:
                x=m.grouped(row); args=x[3]; pid=m.at(x,1)
                if pid and args: proc[pid].add(args[0].decode(errors="replace"))
    logs=(d/"app-codec.txt").read_text()
    a=re.search(r"^\s*(\d+\.\d+)\s+(\d+)\s+(\d+) D CCodec  : allocate\(c2\.android\.aac\.encoder\)",logs,re.M)
    b=re.search(r"^\s*(\d+\.\d+)\s+(\d+)\s+(\d+) E MediaCodec: Codec reported err .*UNKNOWN_ERROR",logs,re.M)
    assert a and b and a.groups()[1:]==b.groups()[1:]
    def ns(s):
        x,y=s.split("."); return int(x)*10**9+int(y.ljust(9,"0"))
    start,end=ns(a[1]),ns(b[1]); pid,tid=int(a[2]),int(a[3])
    assert tids[tid]=={pid} and json.loads((d/"report.json").read_text())["pid"]==pid
    output={}
    for delta in (-1_000_000,0,1_000_000):
        out=attribute(ev,tid,start+delta,end+delta)
        groups=collections.Counter()
        runnable_pid=collections.Counter()
        for (state,who),n in out.items():
            candidates=tids.get(who, {who})
            p=next(iter(candidates)) if len(candidates)==1 else None
            labels=proc.get(p, set())
            label=next(iter(labels)) if labels in ({"zygote64"},{"system_server"}) else (
                "other guest process" if labels else "unidentified guest process"
            )
            if p==pid: label="instrumented recorder app"
            if who==0: label="guest idle"
            if who is None: label="uncovered"
            groups[(state,label)]+=n
            if state=="runnable" and p not in (None,0): runnable_pid[p]+=n
        result={}
        for state,label in groups:
            current=result.setdefault(state,{"totalNs":0,"ownersNs":{}})
            n=groups[state,label]; current["totalNs"]+=n; current["ownersNs"][label]=n
        result["largestRunnableWindowPeerNs"]=max(runnable_pid.values(),default=0)
        output[str(delta)]=result
    print(json.dumps({"allocation_tid":tid,"boundsLogNs":[start,end],"shiftedWindows":output},sort_keys=True,indent=2))
def self_test():
    event = dict(
        switch=[(1,0,7,0),(14,0,88,1),(25,0,7,0),(50,0,0,0),(75,0,7,0),(98,0,0,1)],
        wake=[(19,7)], clock=[], loss=[], compressed=[], stats=[],
    )
    expected={("running",7):44, ("switched-out-nonzero",88):5, ("runnable",88):6, ("runnable",0):25}
    assert attribute(event,7,5,85)==expected
    for field, value in [
        ("loss",[0]), ("clock",[4]), ("compressed",[1]), ("stats",[{3:1}]),
        ("switch",[(1,0,7,0),(80,1,2,3)]),
    ]:
        try:
            attribute(dict(event, **{field:value}),7,5,85)
        except ValueError:
            continue
        raise AssertionError(field)
    print("Known owner, wake, nonzero and idle accounting; five invalid cases: PASS")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]: self_test()
    else: main(sys.argv[1],Path(sys.argv[2]))
