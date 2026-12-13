"""Aggregate only scoped synthetic guest scheduling; never emit unknown identities."""
from bisect import bisect_right
from collections import Counter,defaultdict
from pathlib import Path
import json,sys
from paired_creation import bracket
from receiver import readback

def split(switches, windows, owners, app, service):
    keys=[x[0] for x in switches]
    if len(set(keys))!=len(keys) or any(x[1]!=0 for x in switches): raise ValueError("not single-core")
    if any(a[1]>b[0] for a,b in zip(windows,windows[1:])): raise ValueError("overlap")
    sched=list(zip(switches,switches[1:]))
    total=Counter()
    for lo, hi, thread, caller in windows:
        if not keys[0]<=lo<hi<=keys[-1]: raise ValueError("uncovered")
        for ((s,_,tid,_),(e,*_)) in sched[bisect_right(keys,lo)-1:bisect_right(keys,hi)]:
            dt=max(0,min(e,hi)-max(lo,s))
            k=("receiver" if tid==thread else "idle" if tid==0 else
               "sending_thread" if tid==caller else "other_app_thread" if tid==app or owners.get(tid)=={app} else
               "other_swcodec_thread" if tid==service or owners.get(tid)=={service} else "outside_or_unattributed")
            total[k]+=dt
    if sum(total.values()) != sum(y-x for x,y,*_ in windows): raise ValueError("accounting gap")
    return dict(total)

def scoped(rd,p):
    if rd.verify_receipts(p)["captureStatus"]!="parsed": raise ValueError("not parsed")
    rep=json.loads((p/"report.json").read_text()); a,b=bracket(rep); app=rep["pid"]
    raw=(p/"guest-sched.perfetto-trace").read_bytes()
    ev,own=rd.read_trace(raw)
    services=set()
    for _,packet in rd.wire(raw):
        for tree in rd.grouped(packet)[2]:
            for row in rd.grouped(tree)[1]:
                d=rd.grouped(row)
                if any(arg.rsplit(b"/",1)[-1]==b"media.swcodec" for arg in d[3]): services.add(rd.at(d,1))
    if len(services)!=1: raise ValueError("ambiguous swcodec")
    service=services.pop()
    recv=defaultdict(list)
    for d,th,k in ev["recv"]: recv[k].append((d,th))
    c=Counter(e[2] for e in ev["binder"]); windows=[]
    for t,caller,key,proc,dest,reply in ev["binder"]:
        if reply or proc!=service or not a+999999<=t<b or not(caller==app or own.get(caller)=={app}): continue
        if c[key]!=1 or len(recv[key])!=1: raise ValueError("ambiguous receipt")
        d,th=recv[key][0]
        if not(t<d<b and (not dest or dest==th) and (th==service or own.get(th)=={service})): raise ValueError("unbound receipt")
        windows.append((t,d,th,caller))
    windows.sort()
    if not windows: raise ValueError("missing comparable events")
    return sorted(ev["switch"]),windows,own,app,service

def measure(rd,p):
    switches,windows,own,app,service=scoped(rd,p)
    out=split(switches,windows,own,app,service)
    return {"count":len(windows),"guest_total_ns":sum(out.values()),"guest_partition_ns":out}

def analyze(switches, windows, owners, app, service):
    original = split(switches, windows, owners, app, service)
    keys = [e[0] for e in switches]
    by_thread, by_window = Counter(), []
    for start, end, receiver, sender in windows:
        total = 0
        for idx in range(bisect_right(keys, start)-1, min(len(keys)-1,bisect_right(keys, end))):
            at, cpu, tid, state = switches[idx]
            amount = max(0, min(end, keys[idx+1])-max(start, at))
            if tid in (0, sender, receiver, app, service) or owners.get(tid) in ({app},{service}):
                continue
            if amount:
                total += amount
                by_thread[tid] += amount
        by_window.append(total)
    residual = original.get("outside_or_unattributed", 0)
    if sum(by_thread.values()) != residual or sum(by_window) != residual:
        raise ValueError("guest time concentration does not close")
    return {"windows": len(windows), "outside_ns": residual,
            "outside_or_unattributed_guest_threads": len(by_thread),
            "top_thread_totals_ns": sorted(by_thread.values(),reverse=True)[:5],
            "top_window_totals_ns": sorted(by_window,reverse=True)[:5]}

if __name__=="__main__":
    reader=readback(Path(__file__).with_name("recorder-guest-trace-readback.py"))
    if sys.argv[1:2]==["--concentration"]:
        output=[analyze(*scoped(reader,Path(d))) for d in sys.argv[2:]]
    else:
        output=[measure(reader,Path(d)) for d in sys.argv[1:]]
    print(json.dumps(output,indent=2,sort_keys=True))
