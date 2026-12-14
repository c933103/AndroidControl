"""Read synthetic recorder Binder timing. No payloads, method codes or raw traces emitted."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib, importlib.util, json, sys

TARGETS={"hwservicemanager","android.hardware.media.c2@1.0-service-goldfish","media.swcodec","mediaserver"}
SHAS={"mac":"63f6f20513b1561be7a28aa0eb73726c2eb0cb71ced4ef36130294467c0b10c9",
      "linux":"15d5fafe90d460dd22359b89e243ac8855f3897752c0bd3a89a1cdcd447c9940"}
def pairs(sends, recvs, op, owners, processes, a, b, caller, app):
    bykey=Counter(row[2] for row in sends)
    ordered=sorted(sends)
    caller_sends=[row for row in ordered if a<=row[0]<b and row[1]==caller and not row[5]]
    out=[]; rejected=Counter()
    for i,(ts,_,key,proc,dst,_) in enumerate(caller_sends):
        if proc not in processes: continue
        edge=caller_sends[i+1][0] if i+1<len(caller_sends) else b
        hits=recvs[key]
        if bykey[key]!=1 or len(hits)!=1 or len(op[key])!=1:
            rejected["ambiguous_request"]+=1;continue
        if op[key][0][0] & 1:
            rejected["oneway_request"]+=1;continue
        delivery,receiver=hits[0]
        if not ts<=delivery<edge or dst not in (0,receiver) or (receiver!=proc and owners.get(receiver)!={proc}):
            rejected["bad_request_delivery"]+=1;continue
        hits=[(t,k) for t,s,k,p,thread,reply in ordered
              if s==receiver and reply and p==app and thread==caller and delivery<=t<edge]
        if len(hits)!=1 or bykey[hits[0][1]]!=1 or len(recvs[hits[0][1]])!=1:
            rejected["missing_or_ambiguous_reply"]+=1;continue
        response,rkey=hits[0];ret,tid=recvs[rkey][0]
        if not response<=ret<edge or tid!=caller:
            rejected["bad_reply_delivery"]+=1;continue
        out.append((processes[proc],ts,delivery,response,ret,op[key][0]))
    return out,dict(rejected)

def report(rd,d,side):
    if rd.verify_receipts(d)["captureStatus"]!="parsed": raise ValueError("unverified trace")
    raw=(d/"guest-sched.perfetto-trace").read_bytes()
    sha=hashlib.sha256(raw).hexdigest()
    if side in SHAS and sha!=SHAS[side]: raise ValueError("unexpected trace")
    ev,owners=rd.read_trace(raw);r=json.loads((d/"report.json").read_text()); app=r["pid"]
    life=r["lifecycle"]; idx=next(i for i,x in enumerate(life) if x["event"]=="encoder-create-request" and x["details"]=="audio/mp4a-latm")
    created=next(x for x in life[idx+1:] if x["event"] in ("encoder-created","encoder-create-request"))
    if created["event"]!="encoder-created" or not created["details"].startswith("c2.android.aac.encoder/"): raise ValueError("not same encoder")
    aa,bb=life[idx]["elapsedMs"]*10**6,created["elapsedMs"]*10**6
    dests=defaultdict(set);flags=defaultdict(list);recv=defaultdict(list)
    for t,tid,k in ev["recv"]: recv[k].append((t,tid))
    for _,p in rd.wire(raw):
        q=rd.grouped(p)
        for tree in q[2]:
            for row in rd.grouped(tree)[1]:
                dct=rd.grouped(row);pid=rd.at(dct,1)
                for arg in dct[3]:
                    label=arg.decode(errors="replace").rsplit("/",1)[-1]
                    if label in TARGETS: dests[label].add(pid)
        for bun in q[1]:
            for raw_event in rd.grouped(bun)[2]:
                for br in rd.grouped(raw_event)[50]:
                    z=rd.grouped(br)
                    if len(z[6])==len(z[7])==1: flags[rd.at(z,1)].append((z[6][0],z[7][0]))
    if set(dests)!=TARGETS or any(len(x)!=1 for x in dests.values()):raise ValueError("ambiguous service identities")
    proc={next(iter(v)):k for k,v in dests.items()}
    codec=next(p for p,k in proc.items() if k=="media.swcodec")
    callers={s for t,s,_,p,_,reply in ev["binder"] if aa+999999<=t<bb and not reply and p==codec and owners.get(s)=={app}}
    if len(callers)!=1:raise ValueError(f"ambiguous codec caller count {len(callers)}")
    caller=next(iter(callers)); a,b=aa+999999,bb
    samples,rejected=pairs(ev["binder"],recv,flags,owners,proc,a,b,caller,app)
    def scope(rows):
        stages=[(y-x,z-y,w-z,w-x) for _,x,y,z,w,_ in rows]
        return dict(n=len(stages),totalNs=[sum(col) for col in zip(*stages)] if stages else [0]*4,
                    maxRoundTripNs=max((r[3] for r in stages),default=0))
    sw=sorted(ev["switch"])
    if not sw[0][0]<a<b<sw[-1][0]:raise ValueError("unbounded schedule")
    states=Counter()
    for _,x,y,z,w,_ in samples:
        states.update(rd.classify((z,w),sw,ev["wake"],caller))
    if sum(states.values())!=sum(w-z for _,x,y,z,w,_ in samples):
        raise ValueError("reply-state accounting")
    return dict(sequence=[(n, op) for n,*_,op in samples], replyDeliveryCallerStateNs=dict(states),traceSha256=sha,creationNs=bb-aa,strictInnerNs=b-a,matched=scope(samples),
                excluded=rejected,services={k:scope([r for r in samples if r[0]==k]) for k in sorted(TARGETS)})

def self_test():
    s=[(2,10,101,20,0,0),(6,21,102,11,10,1),(9,10,103,20,0,0)]
    def go(rows=s, recv={101:[(3,21)],102:[(8,10)],103:[]}, fl={101:[(0,56)],103:[(1,55)]}):
        return pairs(rows,defaultdict(list,recv),defaultdict(list,fl),{21:{20}},{20:"codec"},1,11,10,11)
    assert go()[0]==[("codec",2,3,6,8,(0,56))]
    assert go(s+[(7,21,104,11,10,1)])[0]==[]
    assert go(recv={101:[(3,21)],102:[(10,10)]})[0]==[]
    assert go(fl={101:[(1,56)]})[0]==[]
    assert go(recv={101:[(3,21),(4,21)],102:[(8,10)]})[0]==[]
    print("One valid, four rejected controls passed")
if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:self_test();sys.exit()
    spec=importlib.util.spec_from_file_location("rd",sys.argv[1]);rd=importlib.util.module_from_spec(spec);sys.modules[spec.name]=rd;spec.loader.exec_module(rd)
    r={side:report(rd,Path(p),side) for side,p in zip(("mac","linux"),sys.argv[2:])}
    a,b=r["mac"].pop("sequence"),r["linux"].pop("sequence")
    r["matchingSynchronousSequence"]=bool(a) and a==b
    r["stageOrder"]=["send_to_request_receive","request_receive_to_reply_send","reply_send_to_caller_receive","whole_round_trip"]
    print(json.dumps(r,indent=2,sort_keys=True))
