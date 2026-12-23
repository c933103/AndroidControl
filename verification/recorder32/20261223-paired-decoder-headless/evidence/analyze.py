#!/usr/bin/env python3
"""Replay the public synthetic-only run with bounded, non-identifying output."""
import collections, hashlib, json, subprocess, sys, zipfile
from pathlib import Path
archive=Path(sys.argv[1])
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
assert digest=="d5f7e2e8af3434e0e0f0a3ad1ff41ad184f077788fff5ef30974b7a2a78c8dbf"
with zipfile.ZipFile(archive) as z:
    assert len(z.namelist())==17 and z.testzip() is None
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        w=Path(tmp)
        for name in ["report.json","media-command.json","host-pressure.json","app-install-host-pressure.json","test-install-host-pressure.json","aac-1.m4a","aac-2.m4a"]:
            (w/name).write_bytes(z.read(name))
        def read(name):return json.loads((w/name).read_text())
        report=read("report.json");command=read("media-command.json")
        assert report["runNonce"]==command["nonce"] and report["pid"]==command["pid"]
        assert not report["passed"] and command["outcome"]=="terminal-fail" and command["exitCode"]==1
        assert report["cases"][0]["case"]=="aac-roundtrip-1"
        def obs(x):
            q=next(k for k in x["sampleOperations"] if k["name"]=="queueInputBuffer")
            return {"wallSeconds":x["loop"]["wallNs"]/1e9,
                    "callerCPUSeconds":x["loop"]["callerCpuNs"]/1e9,
                    "guestRunqueueWaitSeconds":x["callerScheduler"]["runqueueWaitNs"]/1e9,
                    "queueInputs":x["queuedInputs"],"decodedFrames":x["outputFrames"],
                    "inputEOS":x["inputEos"],"outputEOS":x["outputEos"],
                    "meanQueueInputBufferMs":q["totalNs"]/q["count"]/1e6,
                    "maxQueueInputBufferMs":q["maxNs"]/1e6}
        host={}
        for name in ["host-pressure","app-install-host-pressure","test-install-host-pressure"]:
            d=read(name+".json");s=d["samples"];a=s[0]["cpuTicks"];b=s[-1]["cpuTicks"];delta={k:b[k]-a[k] for k in b}
            host[name]={"samples":len(s),"idlePercent":100*delta["idle"]/sum(delta.values()),"probeStatus":dict(collections.Counter(t["hvfThread"]["status"] for t in s)),"commandExitCode":d["commandExitCode"]}
        packet_sets=[]; pcm=[];container=[]
        for name in ["aac-1.m4a","aac-2.m4a"]:
            f=w/name
            container.append(hashlib.sha256(f.read_bytes()).hexdigest())
            b=subprocess.check_output(["ffprobe","-v","error","-select_streams","a","-show_packets","-show_data_hash","sha256","-show_entries","packet=pts,dts,duration,size,data_hash","-of","json",str(f)])
            packet_sets.append(json.loads(b)["packets"])
            b=subprocess.check_output(["ffmpeg","-v","error","-i",str(f),"-f","s16le","-"])
            pcm.append({"sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b)})
        assert container[0]!=container[1] and packet_sets[0]==packet_sets[1] and pcm[0]==pcm[1]
        print(json.dumps({"archiveSHA256":digest,"files":17,"first":obs(report["cases"][0]["decodeObservations"]),"second":obs(report["decoderFailure"]),"packetsEqual":len(packet_sets[0]),"containerSHA256":container,"pcm":pcm,"host":host},indent=2,sort_keys=True))
