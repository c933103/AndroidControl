"""Compare the first AAC creation bracket in the two pinned test captures.

Stage clocks are elapsedRealtime from the instrumentation report (1 ms
precision), not logcat's monotonic timestamps. Only aggregated telemetry;
transaction method codes/flags and process names outside the chosen allowlist
are not emitted. The same method sequence does not prove equal payloads,
handler work or host causality.
"""
from collections import Counter, defaultdict
import json, statistics, sys, unittest
from pathlib import Path
from receiver import readback

MIME = "audio/mp4a-latm"
ENCODER = "c2.android.aac.encoder/"
TARGETS = {"media.swcodec", "mediaserver", "hwservicemanager",
           "android.hardware.media.c2@1.0-service-goldfish"}

def bracket(report):
    rows = report.get("lifecycle", [])
    start = next((i for i,row in enumerate(rows)
                  if row.get("event") == "encoder-create-request" and row.get("details") == MIME),None)
    if start is None: raise ValueError("AAC request not observed")
    end = next((j for j in range(start+1,len(rows)) if
                rows[j].get("event") in ("encoder-created", "encoder-create-request")),None)
    if end is None or rows[end].get("event") != "encoder-created":
        raise ValueError("AAC create return not observed before next request")
    v=rows[end].get("details","")
    if not v.startswith(ENCODER) or not v.endswith(" "+MIME):
        raise ValueError("unexpected codec")
    bounds=rows[start]["elapsedMs"],rows[end]["elapsedMs"]
    if not all(type(x) is int and x >= 0 for x in bounds) or bounds[1] <= bounds[0]:
        raise ValueError("invalid elapsedRealtime checkpoints")
    return [x*10**6 for x in bounds]

def comparable(x,y):
    return bool(x) and x == y

def parse_kept(rd, directory):
    receipt=rd.verify_receipts(directory)
    if receipt["captureStatus"]!="parsed": raise ValueError("unverified guest trace")
    report=json.loads((directory/"report.json").read_text())
    raw=(directory/"guest-sched.perfetto-trace").read_bytes()
    events,owners=rd.read_trace(raw)
    a,b=bracket(report)
    sw=sorted(events["switch"])
    if not sw[0][0] < a < b+999999 <= sw[-1][0]:
        raise ValueError("creation bracket lies outside guest trace")
    targets=defaultdict(set); callcodes={}
    for _,packet in rd.wire(raw):
        tags=rd.grouped(packet)
        for tree in tags[2]:
            for row in rd.grouped(tree)[1]:
                d=rd.grouped(row); pid=rd.at(d,1)
                for arg in d[3]:
                    label=arg.decode(errors="replace").rsplit("/",1)[-1]
                    if label in TARGETS: targets[label].add(pid)
        for raw_bundle in tags[1]:
            for raw_event in rd.grouped(raw_bundle)[2]:
                for transaction in rd.grouped(raw_event)[50]:
                    br=rd.grouped(transaction); key=rd.at(br,1)
                    code=tuple(rd.at(br,j) for j in (6,7)) if all(len(br.get(j,()))==1 for j in (6,7)) else None
                    callcodes.setdefault(key,[]).append(code)
    if any(len(targets[label]) != 1 for label in TARGETS):
        raise ValueError("ambiguous or missing service identity")
    pid_groups={next(iter(ids)):label for label,ids in targets.items()}
    if len(pid_groups) != len(TARGETS): raise ValueError("target process re-use")
    recv=defaultdict(list); all_sends=Counter(x[2] for x in events["binder"])
    for ns,tid,key in events["recv"]:recv[key].append((ns,tid))
    series=defaultdict(list); observed=defaultdict(Counter); excluded=Counter()
    for t,tid,key,proc,dest,reply in sorted(events["binder"]):
        if reply or not a<=t<b+999999 or proc not in pid_groups or not (
                tid==report["pid"] or owners.get(tid)=={report["pid"]}):
            continue
        label=pid_groups[proc]
        if t<a+999999 or t>=b:
            excluded[label+":checkpoint-resolution"]+=1;continue
        if all_sends[key]!=1 or len(recv[key])!=1 or len(callcodes[key])!=1 or callcodes[key][0] is None:
            excluded[label+":ambiguous"]+=1;continue
        end,receiver=recv[key][0]
        if not t<end<b or (dest and dest!=receiver) or (
                receiver!=proc and owners.get(receiver)!={proc}):
            excluded[label+":delivery-not-bound"]+=1;continue
        observed[label][tid]+=1
        series[label].append((callcodes[key][0],end-t))
    caller=observed["media.swcodec"]
    sched=rd.classify((a,b),sw,events["wake"],next(iter(caller))) if len(caller)==1 else None
    if sched and sum(sched.values())!=b-a: raise ValueError("caller interval accounting")
    return {"bounds":(a,b), "series":series,"callers":observed,"excluded":dict(excluded),
            "swcodec_sender_schedule":sched}

def report_pair(left,right):
    out={"left_elapsed_ms":(left["bounds"][1]-left["bounds"][0])/1e6,
         "right_elapsed_ms":(right["bounds"][1]-right["bounds"][0])/1e6,
         "checkpoint_uncertainty_per_duration_ms":1,
         "left_excluded":left["excluded"],"right_excluded":right["excluded"],
         "left_sender_sched_ns":left["swcodec_sender_schedule"],
         "right_sender_sched_ns":right["swcodec_sender_schedule"],"service":{}}
    for label in sorted(TARGETS):
        a,b=left["series"][label],right["series"][label]
        match=not any(k.startswith(label+":") for x in (left,right) for k in x["excluded"]) and comparable([j[0] for j in a],[j[0] for j in b])
        out["service"][label]={"ordered_method_and_flags_match":match,
            "left_count":len(a),"right_count":len(b),
            "left_sender_tid_counts":left["callers"][label],"right_sender_tid_counts":right["callers"][label],
            "left_median_ns":statistics.median(j[1] for j in a) if a else None,
            "right_median_ns":statistics.median(j[1] for j in b) if b else None,
            "left_max_ns":max((x[1] for x in a),default=None),
            "right_max_ns":max((x[1] for x in b),default=None),
            "paired_left_slower":sum(x[1]>y[1] for x,y in zip(a,b)) if match else None}
    return out

class Tests(unittest.TestCase):
    def checked(self,a=10,b=20,end="encoder-created",kind=ENCODER+"9 "+MIME):
        return {"lifecycle":[{"event":"encoder-create-request","details":MIME,"elapsedMs":a},
                             {"event":end,"details":kind,"elapsedMs":b}]}
    def test_matches_aac(self): self.assertEqual(bracket(self.checked()),[10000000,20000000])
    def test_no_completed_return(self):
        with self.assertRaisesRegex(ValueError,"not observed"):
            bracket(self.checked(end="encoder-create-request"))
    def test_not_same_codec(self):
        with self.assertRaisesRegex(ValueError,"unexpected codec"):
            bracket(self.checked(kind="other"))
    def test_bad_clock(self):
        with self.assertRaisesRegex(ValueError,"invalid"):
            bracket(self.checked(b=9))
    def test_call_order_counts_flags(self):
        self.assertTrue(comparable([(1,2),(3,4)],[(1,2),(3,4)]))
        for bad in ([(3,4),(1,2)],[(1,2),(3,5)],[(1,2)],[]):
            self.assertFalse(comparable([(1,2),(3,4)],bad))
        self.assertFalse(comparable([],[]))

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        unittest.main(argv=[sys.argv[0]])
    else:
        reader=readback(Path(__file__).with_name("recorder-guest-trace-readback.py"))
        print(json.dumps(report_pair(*(parse_kept(reader,Path(p)) for p in sys.argv[1:])),indent=2,sort_keys=True))
