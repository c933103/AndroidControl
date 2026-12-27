"""Bounded early crash identity diagnostic for a disposable Android 15 emulator.
This is not an acceptance gate and never attributes a crash to a guessed PID.
Only numeric event receipt fields from the exact target process are retained.
"""
import json, re, subprocess, sys, time, os
from pathlib import Path
PACKAGE="org.androidcontrol.app"
MAX_BYTES=2**20
TAGS=("am_proc_start","am_proc_bound","am_proc_died","am_crash","am_anr","am_kill")
NONCE=re.compile(r"[a-f0-9]{32}")
LINE=re.compile(r"^\s*(\d{10})\.(\d{3,9})\s+\d+\s+\d+\s+[VDIWEF]\s+("+"|".join(TAGS)+r")\s*:\s*\[(.*)\]\s*$")
INT=re.compile(r"-?\d{1,10}")
def decimal_ns(s):
    m=re.fullmatch(r"(\d{10})\.(\d{3,9})",s.strip())
    if not m: raise ValueError("guest-clock-format")
    return int(m[1])*10**9+int(m[2].ljust(9,"0"))

def query(*args):
    p=subprocess.run(["adb",*args],capture_output=True,timeout=12,check=True)
    if len(p.stdout)>MAX_BYTES: raise ValueError("oversize")
    return p.stdout.decode("utf-8","strict")

def snapshot():
    if not (os.environ.get("GITHUB_REPOSITORY")=="c933103/AndroidControl" and
            os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and
            os.environ.get("RUNNER_OS")=="macOS" and
            os.environ.get("GITHUB_EVENT_NAME")=="push" and
            os.environ.get("GITHUB_REF")=="refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223"):
        raise ValueError("wrong-executor")
    if query("shell","getprop","ro.kernel.qemu").strip()!="1" or query("shell","getprop","ro.build.version.sdk").strip()!="35":
        raise ValueError("wrong-guest")
    lines=query("shell","cat /proc/sys/kernel/random/boot_id; cmd package list packages -U org.androidcontrol.app; date +%s.%N").splitlines()
    uid=[re.fullmatch(r"package:org\.androidcontrol\.app uid:(\d+)",l.strip()) for l in lines]
    uid=[int(x[1]) for x in uid if x]
    if not lines or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",lines[0].strip()) or len(uid)!=1:
        raise ValueError("ambiguous-identity")
    return {"boot":lines[0].strip(),"uid":uid[0],"guestWallNs":decimal_ns(lines[-1]),"hostWallNs":time.time_ns()}

def parse(log,lo,hi,uid):
    if len(log.encode())>MAX_BYTES: raise ValueError("oversize")
    rows=[]
    for line in log.splitlines():
        m=LINE.fullmatch(line)
        if not m: continue
        ts=decimal_ns(m[1]+"."+m[2])
        if not lo <= ts <= hi: continue
        tag=m[3]; cells=m[4].split(",")
        if len(cells)<3 or cells[0]!="0" or not INT.fullmatch(cells[1]) or int(cells[1])<=0: continue
        pid=int(cells[1])
        if tag=="am_proc_start":
            if len(cells)!=6 or cells[3]!=PACKAGE: continue
            rows.append({"timeNs":ts,"tag":tag,"pid":pid,
                         "matchesInstrumentationStart":cells[2]==str(uid) and cells[4]=="added application" and cells[5]==PACKAGE})
        elif cells[2]==PACKAGE:
            # Never store exception messages, paths, kill reason text, or process names from other apps.
            row={"timeNs":ts,"tag":tag,"pid":pid}
            if tag=="am_proc_died" and len(cells)==5 and all(INT.fullmatch(x) for x in cells[3:]):
                row.update(oomAdj=int(cells[3]),procState=int(cells[4]))
            if tag=="am_crash" and len(cells)>=5 and INT.fullmatch(cells[3]):
                row["flags"]=int(cells[3])
            if tag=="am_kill" and len(cells)>=5 and INT.fullmatch(cells[3]):
                row["oomAdj"]=int(cells[3])
            rows.append(row)
        if len(rows)>128: raise ValueError("too-many-target-events")
    return sorted(rows,key=lambda x:x["timeNs"])

def qualify(before,after,command,output,log):
    out={"schema":1,"scope":"original synthetic pre-marker failure only","status":"unqualified"}
    if (command.get("pid") is not None or command.get("exitCode")!=1
            or command.get("cleanup")!="stopped-and-absent" or command.get("outcome")!="missing-or-invalid-terminal"
            or not NONCE.fullmatch(command.get("nonce",""))
            or "INSTRUMENTATION_RESULT: shortMsg=Process crashed." not in output.splitlines()
            or any(x.startswith("INSTRUMENTATION_STATUS: recorder_media_pid=") for x in output.splitlines())):
        return dict(out,reason="not-exact-premarked-crash")
    lo=before["guestWallNs"]; hi=after["guestWallNs"]
    host_delta=after["hostWallNs"]-before["hostWallNs"]
    if (before["boot"]!=after["boot"] or before["uid"]!=after["uid"]
        or not 0<hi-lo<400*10**9 or not 0<host_delta<400*10**9
        or abs(hi-lo-host_delta)>2*10**9
        or not before["hostWallNs"]<=command["hostStartedWallNs"]<=command["hostCompletedWallNs"]<=after["hostWallNs"]):
        return dict(out,reason="clock-or-command-not-bound")
    rows=parse(log,lo,hi,before["uid"])
    starts=[r for r in rows if r["tag"]=="am_proc_start"]
    if len(starts)!=1 or not starts[0]["matchesInstrumentationStart"]:
        return dict(out,reason="missing-or-ambiguous-start",targetStartCount=len(starts))
    start=starts[0]; pid=start["pid"]
    matched=[r for r in rows if r["pid"]==pid and start["timeNs"]<=r["timeNs"]]
    if any(r["tag"]=="am_proc_start" and r!=start for r in matched):
        return dict(out,reason="pid-reuse")
    bound=[r for r in matched if r["tag"]=="am_proc_bound"]
    death=[r for r in matched if r["tag"]=="am_proc_died"]
    if len(bound)>1 or len(death)>1 or (death and bound and death[0]["timeNs"]<bound[0]["timeNs"]):
        return dict(out,reason="ambiguous-lifecycle")
    end=death[0]["timeNs"] if death else hi
    matched=[r for r in matched if r["timeNs"]<=end]
    # Distinguish a crash marker, ANR, or cleanup kill from just process death.
    return dict(out,status="target-identity-observed",nonce=command["nonce"],pid=pid,
                startNs=start["timeNs"],boundNs=bound[0]["timeNs"] if bound else None,
                diedNs=death[0]["timeNs"] if death else None,
                explicitCrash=any(r["tag"]=="am_crash" for r in matched),
                explicitAnr=any(r["tag"]=="am_anr" for r in matched),
                events=matched, coverage="bounded event log; absence of crash or ANR marker is not exclusion")

def main():
    root=Path("recorder-media-results")
    path=root/"premarker-before.json"
    target=root/"premarker-identity.json"
    try:
        if sys.argv[1:]==["before"]:
            b=snapshot();path.write_text(json.dumps(b));return
        if sys.argv[1:]!=["failure"]: raise ValueError("bad-mode")
        before=json.loads(path.read_text())
        after=snapshot()
        command=json.loads((root/"media-command.json").read_text())
        output=(root/"instrumentation.txt").read_text()
        # Scoped by tags, bounded log read after original result; raw output never persisted.
        log=query("logcat","-b","events","-d","-v","epoch","-t","4096","-s",*TAGS)
        result=qualify(before,after,command,output,log)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        result={"schema":1,"status":"unavailable","scope":"original synthetic pre-marker failure only"}
    if sys.argv[1:]==["failure"]:
        target.write_text(json.dumps(result,indent=2)+"\n")
        path.unlink(missing_ok=True) # no retained boot ID or UID snapshot
if __name__=="__main__":main()
