"""Aggregate the immutable synthetic-host receipt; no raw process or thread identifiers."""
import json, sys, collections, statistics, re
from pathlib import Path
root=Path(sys.argv[1])
s=json.loads((root/'host-pressure.json').read_text())['samples']
report=json.loads((root/'report.json').read_text())
runtime=json.loads((root/'runtime-identity.json').read_text())
statuses=collections.Counter(x.get('hvfThread',{}).get('anonymousCpuDelta',{}).get('status','unavailable') for x in s)
intervals=[]
for i,(x,y) in enumerate(zip(s,s[1:]),1):
 p=x.get('hvfThread',{});q=y.get('hvfThread',{});d=q.get('anonymousCpuDelta',{})
 if d.get('status')!='observed':continue
 assert p['pid']==q['pid'] and p['startSeconds']==q['startSeconds'] and p['startMicros']==q['startMicros']
 dt=q['hostMonotonicNs']-p['hostMonotonicNs'];top=d['top'][0];cpu=top['userDeltaNs']+top['systemDeltaNs']
 intervals.append((i,cpu/dt,cpu/(d['totalUserDeltaNs']+d['totalSystemDeltaNs'])))
log=(root/'app-codec.txt').read_text()
events={}
for name,needle in [('allocate','allocate(c2.android.aac.encoder)'),('created','Created component [c2.android.aac.encoder]'),('watchdog','previous call to allocate exceeded timeout'),('initializedError','while in state 2/INITIALIZED'),('configureReleased','currently at Released state')]:
 line=next(x for x in log.splitlines() if needle in x);events[name]=float(line.split()[0])
inst=(root/'instrumentation.txt').read_text()
wall=[int(v) for v in re.findall(r'INSTRUMENTATION_STATUS: recorder_stage_wall_ms=(\d+)',inst)]
elapsed=[int(v) for v in re.findall(r'INSTRUMENTATION_STATUS: recorder_stage_elapsed_ms=(\d+)',inst)]
assert len(wall)==len(elapsed) and max(w-e for w,e in zip(wall,elapsed))-min(w-e for w,e in zip(wall,elapsed))<=2
offset=wall[0]-elapsed[0]
window=[]
for i,(x,y) in enumerate(zip(s,s[1:]),1):
 start=(x['hostWallNs']/1e6-offset)/1000;end=(y['hostWallNs']/1e6-offset)/1000
 if end < events['allocate'] or start > events['configureReleased']:continue
 d=y.get('hvfThread',{}).get('anonymousCpuDelta',{})
 window.append(dict(index=i,relativeStartMs=round((start-events['allocate'])*1000,1),relativeEndMs=round((end-events['allocate'])*1000,1),status=d.get('status','unavailable')))
result=dict(source=dict(artifactId=17630733852,runId=51253188726,jobId=158317274965,sha256='ef8dcf197da6a369eeeb69ccf4101e602a8aaf1acee5f71d6b9ba03d57313ba7'),runtime=dict(emulator=runtime['packages']['emulator']['revision'],image=runtime['packages']['systemImage']['revision'],guestCpus=runtime['guestOnlineCpus'],api=runtime['guest']['ro.build.version.sdk']),samples=len(s),sampleStatuses=statuses,topOneCoreFraction=dict(median=statistics.median(x[1] for x in intervals),minimum=min(x[1] for x in intervals),maximum=max(x[1] for x in intervals),medianShareAnonymousCpu=statistics.median(x[2] for x in intervals)),allocationWindow=window,codecEventsRelativeMs={k:round((v-events['allocate'])*1000,1) for k,v in events.items()},cases=len(report['cases']),queuedInputs=report['encoderFailure']['queuedInputs'],passed=report['passed'],scope='Anonymous dominant thread not identified as vCPU; missing measurement during allocation; not causal proof.')
print(json.dumps(result,indent=2))
