"""Compare four exact synthetic AndroidControl receipts; no device or network access."""
from pathlib import Path
import argparse
import copy
import hashlib
import json
import re
import zipfile

ARCHIVE = {
    "mac1": "3fadb1025049ab41f4f3cf6a9dee99491c1e68e1d65acae9e68fb33b28ec77a5",
    "mac2": "78f4849f85d0bdb3a469f440262436d4098bf7602d932cdf2269ebf18ce2a0ec",
    "linux1": "1093054a41c405bb84aa034484a4a1923c24815d49ab2b4d42ef2c1c2ee0880b",
    "linux2": "27d4d8a5eb509459d52fd79525b79c264701ec6a734df53304c2e882b8b86365",
}
LINE = re.compile(r"^\s*(\d+)\.(\d{3})\s+(\d+)\s+\d+\s+[VDIWEF]\s+(\w+)\s*:\s*(.*)$")
AAC = "c2.android.aac.encoder"

def read_lane(path, sha):
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        def data(name):
            return json.loads(z.read(name + ".json")) if name + ".json" in z.namelist() else None
        return (data("runtime-identity"), data("acceleration"), data("report"),
                data("media-command"), z.read("app-codec.txt").decode() if "app-codec.txt" in z.namelist() else "")

def by_event(report, name):
    return [x["elapsedMs"] for x in report["lifecycle"] if x["event"] == name]

def watchdog_case(report, raw):
    """Require matched process, component and ordered records. Absence is unknown."""
    if report.get("passed") is not False or report.get("cases") != []:
        return None
    counters = report.get("encoderFailure", {})
    if any(counters.get(k) != 0 for k in ("queuedInputs", "queuedFrames", "mediaPackets", "encodedBytes")):
        return None
    seq = [by_event(report, ev) for ev in ("encoder-create-request","encoder-created","encoder-configure-request","encoder-failure-progress")]
    if not all(len(x) == 1 for x in seq):
        return None
    create,allocated,configure,fail=(x[0] for x in seq)
    if not create < allocated < configure < fail:
        return None
    lines = [(int(m[1])*1000+int(m[2]), m[4], m[5]) for m in map(LINE.match,raw.splitlines())
             if m and int(m[3])==report["pid"]]
    def find(tag, predicate):
        return [t for t,k,msg in lines if k == tag and predicate(msg) and create <= t <= fail]
    facts=(
        find("CCodec", lambda s: s == f"allocate({AAC})"),
        find("CCodec", lambda s: s == f"Created component [{AAC}]"),
        find("CCodec", lambda s: s == f"[{AAC}] previous call to allocate exceeded timeout"),
        find("MediaCodec",lambda s:"0x80000000/UNKNOWN_ERROR, actionCode 0" in s and "state 2/INITIALIZED" in s),
        find("MediaCodec",lambda s:"configure() is valid only at Initialized state; currently at Released state" in s),
    )
    if not all(len(x)==1 for x in facts):
        return None
    start, created, watch, fatal, released=(x[0] for x in facts)
    if not create <= start < created < watch < fatal < allocated < configure < released <= fail:
        return None
    return {"createCallMs":allocated-create, "nativeAllocToWatchdogMs":watch-start,
            "watchdogBeforeAppConfigureMs":configure-watch, "fatalBeforeAppConfigureMs":configure-fatal,
            "componentCreatedBeforeWatchdogMs":watch-created, "framesQueued":0,
            "kind":"watchdog release before application configure"}

def summarize(input_dir):
    out={}; identity=None
    for lane, sha in ARCHIVE.items():
        ident,acc,rep,command,raw=read_lane(input_dir / (lane+".zip"),sha)
        pinned=(ident["guest"],ident["packages"])
        if identity is None: identity=pinned
        assert pinned==identity
        row={"archiveSha256":sha,"host":acc["hostSystem"],"accelerator":acc["hypervisor"],
             "onlineGuestCPUs":ident["guestOnlineCpus"]}
        if rep is None:
            assert not ident["complete"] and "insufficient online guest CPUs" in ident["errors"]
            row["outcome"]="no codec result: guest CPU admission"
        else:
            assert ident["complete"] and command["pid"]==rep["pid"] and command["nonce"]==rep["runNonce"]
            if rep["passed"]:
                assert command["finalPassVerified"] and command["exitCode"]==0 and len(rep["cases"])==11
                start=by_event(rep,"encoder-create-request")[0]; end=by_event(rep,"encoder-created")[0]
                row.update(outcome="terminal synthetic pass",completedCases=len(rep["cases"]),createCallMs=end-start)
            else:
                outlier=watchdog_case(rep,raw)
                assert outlier and command["exitCode"]!=0 and not command["timedOut"]
                row.update(outlier)
                malformed=copy.deepcopy(rep)
                malformed["pid"]+=1
                assert watchdog_case(malformed,raw) is None
                malformed=copy.deepcopy(rep)
                malformed["encoderFailure"]["queuedFrames"]=1024
                assert watchdog_case(malformed,raw) is None
                assert watchdog_case(rep,raw.replace("previous call to allocate exceeded timeout",
                                                     "previous call to configure exceeded timeout")) is None
                assert watchdog_case(rep,raw.replace("681.488","676.700")) is None
                assert watchdog_case(rep,raw+"\n"+next(x for x in raw.splitlines() if "previous call" in x)) is None
                row["negativeControlsPassed"]=5
        out[lane]=row
    return {"sharedRuntime":{"image":identity[0]["ro.build.fingerprint"],"emulator":identity[1]["emulator"]["revision"],
            "imageRevision":identity[1]["systemImage"]["revision"]},"lanes":out}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("receipts",type=Path)
    print(json.dumps(summarize(p.parse_args().receipts),indent=2))
