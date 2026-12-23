import hashlib,json,statistics as st,zipfile,re,sys
from pathlib import Path
base=Path(sys.argv[1] if len(sys.argv)>1 else ".")
manifest=json.loads((base/"manifest.json").read_text())
zips={}
for a in manifest:
 p=base/(str(a["id"])+".zip")
 assert p.stat().st_size==a["size"]
 assert hashlib.sha256(p.read_bytes()).hexdigest()==a["digest"].split(":")[1]
 z=zipfile.ZipFile(p); assert z.testzip() is None
 zips[a["id"]]=z
def js(z,name): return json.loads(z.read(name))
def txt(z,name): return z.read(name).decode("utf-8",errors="replace")
def sha(z,name):return hashlib.sha256(z.read(name)).hexdigest()
def med(x):return st.median(x) if x else None
android=[]
for id,mode in [(17698252417,"manager-33"),(17698886926,"control-35"),(17698971056,"manager-35")]:
 z=zips[id];a=js(z,"matched-clock-anchors.json");pressure=js(z,"host-pressure.json");r=js(z,"report.json")
 ident=js(z,"matched-pinned-identity.json");host=js(z,"host-resources.json")
 assert ident["complete"] and ident["guestOnlineCpus"]==1 and ident["emulator_version_verified"] and host["buildDaemonsAbsent"]
 lo=max(x["host_minus_guest_lower_ns"] for x in a["before"]+a["after"])
 hi=min(x["host_minus_guest_upper_ns"] for x in a["before"]+a["after"])
 assert lo<=hi
 ev={}
 for e in r["lifecycle"]:ev.setdefault(e["event"],e["elapsedMs"])
 e=ev.get("encoder-output",ev.get("encoder-failure-progress"));start=ev["encoder-started"]*10**6+hi;end=e*10**6+lo
 busy=[];anon=[];slot=[]
 for x,y in zip(pressure["samples"],pressure["samples"][1:]):
  if x["hostMonotonicNs"]<start or y["hostMonotonicNs"]>end:continue
  d={k:y["cpuTicks"][k]-x["cpuTicks"][k] for k in y["cpuTicks"]}
  if sum(d.values())>0:busy.append(100*(1-d["idle"]/sum(d.values())))
  xh,yh=x["hvfThread"],y["hvfThread"];dt=yh["hostMonotonicNs"]-xh["hostMonotonicNs"]
  top=yh.get("anonymousCpuDelta",{}).get("top",[])
  if dt>0 and top:
   anon.append(100*(top[0]["userDeltaNs"]+top[0]["systemDeltaNs"])/dt);slot.append(top[0]["slot"])
 android.append(dict(id=id,mode=mode,identity=ident,nonceMatches=r["runNonce"] in txt(z,"instrumentation.txt"),passed=r["passed"],cases=[c.get("case") for c in r["cases"]],encoderWallMs=e-ev["encoder-started"],clockIntersectionWidthMs=(hi-lo)/1e6,intervals=len(busy),hostBusyMedianPercent=med(busy),anonymousTopThreadMedianOneCorePercent=med(anon),anonymousSlots=sorted(set(slot)),encoderFailure=r.get("encoderFailure"),originalExit=a["original_exit"],buildDaemonsAbsent=host["buildDaemonsAbsent"],sourceHashes={k:sha(z,k) for k in ["report.json","matched-clock-anchors.json","host-pressure.json","instrumentation.txt","matched-pinned-identity.json"]}))

(base/"android.json").write_text(json.dumps(android,indent=2)+"\n")
