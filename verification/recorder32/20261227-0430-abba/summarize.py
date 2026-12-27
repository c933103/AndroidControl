import pathlib,zipfile,hashlib,json,re,sys
zpath=pathlib.Path(sys.argv[1]);root=pathlib.Path(sys.argv[2])
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(zpath.read_bytes())=='83d5af8b529f9da7143dfc6ed422829cf8e0d37b3e01e655db0f75db419a9780'
with zipfile.ZipFile(zpath) as z:
 for f in z.infolist():
  if not f.is_dir():assert (root/f.filename).read_bytes()==z.read(f)
out={'run':52047702250,'artifact':17954665936,'archive_sha256':sha(zpath.read_bytes()),'arms':{}}
base=runtime=None
for a,n in [('arm-1-off',0),('arm-2-on',1),('arm-3-on',1),('arm-4-off',0)]:
 d=root/a;j=lambda f:json.loads((d/f).read_text())
 apk=j('apk-identity.json');rt=j('runtime-identity.json')
 if base is None:base=apk;runtime=rt
 assert apk==base and rt==runtime and rt['complete'] and rt['guestOnlineCpus']==1 and int((d/'trace-original-mode.txt').read_text())==n
 m=j('media-command.json');p=j('premarker-identity.json');orig=int((d/'original-exit.txt').read_text());assert orig==m['exitCode']==1
 o={'trace':n,'apk':apk,'runtime':rt,'premarker':p,'command':m,'original_exit':orig,'allocation':j('allocation-phases.json'),'anr':j('anr-diagnostic.json')}
 if (d/'report.json').exists():
  r=j('report.json');assert r['runNonce']==m['nonce'] and r['pid']==m['pid'] and not r['passed']
  x=r['encoderFailure'];o.update(failure=r['failure'],cases=r['cases'],encoder_failure=x)
  q=x['callerScheduler'];o['failure_window']={'wallNs':q['windowWallNs'],'cpuNs':q['cpuNs'],'runqueueNs':q['runqueueWaitNs'],'residualNs':q['windowWallNs']-q['cpuNs']-q['runqueueWaitNs'],'queuedFrames':x['queuedFrames'],'mediaPackets':x['mediaPackets'],'outputEos':x['outputEos']}
 if n:
  t=j('guest-scheduler-binder.json');raw=(d/'guest-scheduler-binder.pftrace').read_bytes();assert t['trace_sha256']==sha(raw) and t['trace_bytes']==len(raw) and t['trace_started'] and t['trace_stop_verified'] and t['pull_verified'] and t['original_exit']==orig
  o['trace_receipt']=t
 if (d/'anr-threads.json').exists():
  x=j('anr-threads.json');assert x['pid']==m['pid'] and x['result']=='matched';o['main_anr_stack']=x['threads'][:20]
 out['arms'][a]=o
print(json.dumps(out,indent=2,sort_keys=True))
