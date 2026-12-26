#!/usr/bin/env python3
"""Post-command numeric-only Codec2 evidence, for the disposable synthetic guest."""
import argparse
import json
import re
import subprocess
from pathlib import Path

LINE = re.compile(r"^\s*(\d+\.\d{3})\s+(\d+)\s+(\d+)\s+[VDIWEF]\s+(CCodec|CCodecConfig|MediaCodec)\s*:\s*(.*)$")
CODEC = r"c2\.android\.(?:aac|opus)\.(?:encoder|decoder)"
EVENTS = (
    ("allocate", re.compile(r"allocate\((" + CODEC + r")\)$")),
    ("created", re.compile(r"Created component \[(" + CODEC + r")\]$")),
    ("watchdog", re.compile(r"\[(" + CODEC + r")\] previous call to allocate exceeded timeout$")),
    ("media_type", re.compile(r"read media type: audio/(?:mp4a-latm|opus)$")),
    ("query", re.compile(r"query failed after returning \d+ values \(BAD_INDEX\)$")),
    ("released_configure", re.compile(r"configure\(\) is valid only at Initialized state; currently at Released state$")),
)
MAX_LOG_BYTES = 4 * 1024 * 1024

def parse_lines(data, pid):
    """Only fixed event kinds, relevant codec name, timestamps, and numeric IDs survive."""
    if len(data.encode('utf-8')) > MAX_LOG_BYTES:
        raise ValueError("log-over-bound")
    result = []
    for line in data.splitlines():
        m = LINE.fullmatch(line)
        if not m or int(m[2]) != pid:
            continue
        for kind, pattern in EVENTS:
            match = pattern.fullmatch(m[5])
            expected_tag = ('CCodecConfig' if kind in ('media_type','query') else
                            'MediaCodec' if kind == 'released_configure' else 'CCodec')
            if match and m[4] == expected_tag:
                sec, millis = m[1].split(".")
                row = dict(ms=int(sec)*1000+int(millis), tid=int(m[3]), event=kind)
                if match.groups():
                    row["codec"] = match[1]
                result.append(row)
                break
    return sorted(result, key=lambda e: e["ms"])

def make_report(report, receipt, log, timeout_property):
    pid = report.get("pid")
    if (type(pid) is not int or pid <= 0 or pid != receipt.get("pid") or
        not report.get("runNonce") or report.get("runNonce") != receipt.get("nonce") or
        report.get("sdk") != 35 or report.get("mode") != "integration" or
        receipt.get("cleanup") != "stopped-and-absent"):
        raise ValueError("unbound-report")
    rows = parse_lines(log, pid)
    output = []
    windows = [(x["case"], x["decoder"], x["decodeObservations"]) for x in report.get("cases", [])
               if "decodeObservations" in x]
    if "decoderFailure" in report:
        failure = report["decoderFailure"]
        windows.append(("failure", failure["codec"].split("/")[0], failure))
    for name, codec, obs in windows:
        calls = {x["name"]: x for x in obs["initializationCalls"]}
        create = calls["create"]
        start, end = create["startElapsedNs"], create["endElapsedNs"]
        if start < 0 or end < start:
            output.append(dict(case=name, status="missing-create-window"))
            continue
        lo, hi = start // 1000000 - 1, end // 1000000 + 1
        matches = [x for x in rows if x["event"] == "allocate" and x.get("codec") == codec and lo <= x["ms"] <= hi]
        result = dict(case=name, codec=codec, createWallNs=end-start,
                      createReturned=create.get("returned"), configureReturned=calls["configure"].get("returned"),
                      startReturned=calls["start"].get("returned"), callerScheduler=obs.get("initializationScheduler"),
                      queuedInputs=obs["queuedInputs"])
        if len(matches) != 1:
            output.append(dict(result, status="allocation-marker-missing-or-ambiguous", matches=len(matches)))
            continue
        alloc = matches[0]
        worker = [x for x in rows if alloc["ms"] <= x["ms"] <= hi and x["tid"] == alloc["tid"]]
        stages = {}
        for kind in ("created", "media_type", "query"):
            candidates = [x for x in worker if x["event"] == kind]
            if kind == "created":
                candidates = [x for x in candidates if x.get("codec") == codec]
            if candidates:
                stages[kind] = candidates[0]["ms"]
        watchdog = [x for x in rows if x["event"] == "watchdog" and x.get("codec") == codec and alloc["ms"] <= x["ms"] <= hi]
        if len(watchdog) == 1:
            stages["watchdog"] = watchdog[0]["ms"]
        consistent = (all(k in stages for k in ("created","media_type","query")) and
                      alloc["ms"] <= stages["created"] <= stages["media_type"] <= stages["query"])
        delta = dict(allocateToCreatedMs=stages["created"]-alloc["ms"],
                     mediaTypeToFirstQueryMs=stages["query"]-stages["media_type"]) if consistent else {}
        output.append(dict(result, status="observed" if consistent else "incomplete-stage-markers",
                           allocationTid=alloc["tid"], allocateMs=alloc["ms"], **stages, **delta))
    # Empty property on adb-success is the platform default; unavailable command is distinct.
    return {"schema":1, "scope":"synthetic decoder allocation stages; not a scheduler trace",
            "pid":pid, "nonce":receipt["nonce"], "timeoutMultiplier":timeout_property,
            "logBoundBytes":MAX_LOG_BYTES, "nativeMarkers":len(rows), "windows":output}

def capture(root):
    receipt=json.loads((root/"media-command.json").read_text())
    report=json.loads((root/"report.json").read_text())
    pid=receipt.get("pid")
    if (type(pid) is not int or pid <= 0 or pid != report.get("pid")
        or not receipt.get("nonce") or receipt.get("nonce") != report.get("runNonce")
        or report.get("sdk") != 35 or report.get("mode") != "integration"
        or receipt.get("cleanup") != "stopped-and-absent"):
        raise ValueError("unbound-pid")
    if subprocess.run(["adb","shell","getprop","ro.kernel.qemu"],capture_output=True,text=True,timeout=5,check=True).stdout.strip()!="1":
        raise ValueError("emulator-required")
    prop={"status":"unavailable"}
    try:
        v=subprocess.run(["adb","shell","getprop","debug.stagefright.ccodec_timeout_mult"],capture_output=True,text=True,timeout=5,check=True).stdout.strip()
        prop=({"status":"default"} if not v else {"status":"observed","value":int(v)} if re.fullmatch(r"-?\d{1,6}",v) else {"status":"invalid"})
    except (OSError, subprocess.SubprocessError):
        pass
    # Bounded, tag- and PID-scoped, post-test only. Raw text is not written to artifacts.
    log=subprocess.run(["adb","logcat","--pid="+str(pid),"-d","-v","threadtime","-v","monotonic","-t","4096","-s","MediaCodec","CCodec","CCodecConfig"],capture_output=True,text=True,timeout=20,check=True).stdout
    return make_report(report,receipt,log,prop)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--replay",type=Path)
    a=p.parse_args()
    try:
        if a.replay:
            out=make_report(json.loads((a.root/"report.json").read_text()),
                            json.loads((a.root/"media-command.json").read_text()),
                            a.replay.read_text(),{"status":"not-recorded"})
        else: out=capture(a.root)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        out={"schema":1,"status":"unavailable","scope":"synthetic decoder allocation stages"}
    print(json.dumps(out,indent=2,sort_keys=True))
if __name__=="__main__": main()
