import json,hashlib,sys,zipfile,re,statistics
from pathlib import Path
z=Path(sys.argv[1]);out=Path(sys.argv[2]);assert hashlib.sha256(z.read_bytes()).hexdigest()=='3aaae285428d555d00319e0dbe00eb6dcc4942c5f83e56528cfdc930b4bfbaf5';a=zipfile.ZipFile(z);assert a.testzip() is None
j=lambda n:json.loads(a.read(n));r=j('report.json');cmd=j('media-command.json');idn=j('runtime-identity.json');assert r['runNonce']==cmd['nonce'] and r['pid']==cmd['pid'] and idn['guestOnlineCpus']==1 and not r['passed'] and cmd['exitCode']==1 and cmd['cleanup']=='stopped-and-absent';f=r['encoderFailure'];assert f['queuedFrames']==46080 and f['queuedInputs']==48 and not f['inputEos'] and not f['outputEos'] and len(r['cases'])==0
inst=a.read('instrumentation.txt').decode();assert 'Encoder timeout: c2.android.aac.encoder' in inst and 'recorder_media=FAIL' in inst
steps={x['event']:x['elapsedMs'] for x in r['lifecycle']};
def interval(samples):
 x,y=samples[0],samples[-1];ticks={k:y['cpuTicks'][k]-x['cpuTicks'][k] for k in x['cpuTicks']};assert all(v>=0 for v in ticks.values()) and sum(ticks.values())>0
 return {'samples':len(samples),'durationSeconds':(y['hostMonotonicNs']-x['hostMonotonicNs'])/1e9,'idleShare':ticks['idle']/sum(ticks.values()),'load1Range':[min(q['loadAverage'][0] for q in samples),max(q['loadAverage'][0] for q in samples)]}
phases={}
for p in ('app-install-host-pressure.json','test-install-host-pressure.json','host-pressure.json'):
 d=j(p);s=d['samples'];phases[p]={'exit':d['commandExitCode'],**interval(s)}
# Guest elapsed→guest wall: cross-check multiple explicit instrumentation anchors.
# Host and guest clock synchronization is not proven, so this is approximate
# only; not an exact inter-machine event attribution.
anchors=[]
for m in re.finditer(r'recorder_media_stage=([^\n]+)\nINSTRUMENTATION_STATUS: recorder_stage_elapsed_ms=(\d+)\nINSTRUMENTATION_STATUS: recorder_stage_wall_ms=(\d+)',inst):anchors.append((m.group(1),int(m.group(2)),int(m.group(3))))
assert len(anchors)>=2;offs=[wall-elapsed for _,elapsed,wall in anchors];mid=statistics.median(offs);minoff,maxoff=min(offs),max(offs)
s=j('host-pressure.json')['samples'];l=(steps['encoder-started']+mid)*1e6;h=(steps['encoder-failure-progress']+mid)*1e6;win=[q for q in s if l<=q['hostWallNs']<=h];assert len(win)>2
outj={'run':51194312449,'artifact':17607330322,'sha256':hashlib.sha256(z.read_bytes()).hexdigest(),'hostPhases':phases,'encoderStartToFailureSeconds':(steps['encoder-failure-progress']-steps['encoder-started'])/1000,'operationsWallSeconds':sum(x['totalNs'] for x in f['operations'])/1e9,'sampledCallerCpuSeconds':sum(x['cpuTotalNs'] for x in f['operations'])/1e9,'queueWallSeconds':next(x['totalNs']/1e9 for x in f['operations'] if x['name']=='inputQueue'),'queueCallerCpuSeconds':next(x['cpuTotalNs']/1e9 for x in f['operations'] if x['name']=='inputQueue'),'approximateGuestWallAlignment':{'anchorOffsetsMs':[minoff,maxoff],'approximateWindow':interval(win),'warning':'Host/guest clock synchronization not established; aggregate CPU samples only.'},'progress':{k:f[k] for k in ('queuedFrames','queuedInputs','inputEos','outputEos','outputBuffers','mediaPackets','inputUnavailable','outputUnavailable')},'supervisorOutcome':cmd['outcome'],'guestIdentity':idn,'appExitInfo':j('app-exit-info.json'),'scope':'same pinned synthetic media diagnostic; no production or installed-call acceptance'}
out.write_text(json.dumps(outj,indent=2)+'\n');print(json.dumps(outj,indent=2))
