import hashlib,json,sys,zipfile,re,statistics
from pathlib import Path
z=Path(sys.argv[1]);out=Path(sys.argv[2]);a=zipfile.ZipFile(z);digest=hashlib.sha256(z.read_bytes()).hexdigest();assert digest=='3e1281266838a0453f3b164f6fd61daeaa0c0b20a3667821543b68a84fdaf7af' and a.testzip() is None and len(a.infolist())==15
j=lambda n:json.loads(a.read(n))
r,cmd,identity=j('report.json'),j('media-command.json'),j('runtime-identity.json');steps={x['event']:x['elapsedMs'] for x in r['lifecycle']};f=r['encoderFailure'];inst=a.read('instrumentation.txt').decode();log=a.read('app-codec.txt').decode()
assert r['runNonce']==cmd['nonce'] and r['pid']==cmd['pid'] and identity['guestOnlineCpus']==1 and not r['passed'] and cmd['exitCode']==1 and cmd['cleanup']=='stopped-and-absent'
assert f['queuedFrames']==f['queuedInputs']==f['mediaPackets']==0 and not f['inputEos'] and not f['outputEos'] and not r['cases']
assert 'previous call to allocate exceeded timeout' in log and 'while in state 2/INITIALIZED' in log and 'currently at Released state' in r['failure']
assert 'INSTRUMENTATION_RESULT: recorder_media=FAIL' in inst and 'INSTRUMENTATION_CODE: 0' in inst and cmd['outcome']=='missing-or-invalid-terminal'
def interval(samples):
 x,y=samples[0],samples[-1];ticks={k:y['cpuTicks'][k]-x['cpuTicks'][k] for k in x['cpuTicks']};assert all(v>=0 for v in ticks.values()) and sum(ticks.values())>0
 return {'samples':len(samples),'durationSeconds':(y['hostMonotonicNs']-x['hostMonotonicNs'])/1e9,'idleShare':ticks['idle']/sum(ticks.values()),'load1Range':[min(q['loadAverage'][0] for q in samples),max(q['loadAverage'][0] for q in samples)]}
phases={}
for p in ('app-install-host-pressure.json','test-install-host-pressure.json','host-pressure.json'):
 d=j(p);phases[p]={'exit':d['commandExitCode'],**interval(d['samples'])}
events={}
for name,pattern in [('allocate','allocate(c2.android.aac.encoder)'),('component','Created component'),('type','read media type'),('watchdog','previous call to allocate exceeded timeout'),('query','query failed after returning'),('error','Codec reported err'),('configure','configure() is valid only')]:
 line=next(x for x in log.splitlines() if pattern in x);events[name]=float(line.split()[0])
assert events['allocate']<events['component']<events['type']<events['watchdog']<events['query']<events['error']<events['configure']
anchors=[(int(m.group(1)),int(m.group(2))) for m in re.finditer(r'recorder_stage_elapsed_ms=(\d+)\nINSTRUMENTATION_STATUS: recorder_stage_wall_ms=(\d+)',inst)];offsets=[b-a for a,b in anchors];mid=statistics.median(offsets);s=j('host-pressure.json')['samples'];l=(steps['encoder-create-request']+mid)*1e6;h=(steps['encoder-failure-progress']+mid)*1e6;win=[q for q in s if l<=q['hostWallNs']<=h];w=interval(win) if len(win)>1 else None
result={'run':51203728252,'job':158152880247,'artifact':17610428720,'sha256':digest,'hostPhases':phases,'guestCreateSeconds':(steps['encoder-created']-steps['encoder-create-request'])/1000,'guestConfigureSeconds':(steps['encoder-failure-progress']-steps['encoder-configure-request'])/1000,'codecLogMonotonicSeconds':events,'allocationToWatchdogSeconds':round(events['watchdog']-events['allocate'],3),'watchdogAfterReadMediaTypeSeconds':round(events['watchdog']-events['type'],3),'progress':{k:f[k] for k in ('queuedFrames','queuedInputs','inputEos','outputEos','outputBuffers','mediaPackets')},'receiptOriginalOutcome':cmd['outcome'],'terminalFailureMatches':True,'approximateHostWindow':w,'anchorOffsetsMs':[min(offsets),max(offsets)],'hostGuestSynchronization':'Not qualified. Host aggregate idle does not establish guest vCPU thread scheduling.','guestIdentity':identity,'appExitInfo':j('app-exit-info.json'),'scope':'source and hosted synthetic fixture only; no runtime fix, timeout changes, permission changes or production acceptance'}
out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
