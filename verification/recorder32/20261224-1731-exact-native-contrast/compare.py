import json,zipfile,hashlib
paths=['../android32-1433-native/result.zip','../android32-1700-hvf/artifact.zip','hvf.zip']
out={}
for f,tag in zip(paths,['kvm','hvf-previous','hvf-exact'],strict=True):
 with zipfile.ZipFile(f) as z:
  assert z.testzip() is None
  s=json.loads(z.read('guest-native-summary.json'));i=json.loads(z.read('guest-progress-identity.json'))
  assert s['guestBinarySha256']==s['deviceBinarySha256'] and i['complete'] and i['guestOnlineCpus']==1
  if tag=='hvf-exact':
   r=json.loads(z.read('shared-guest-receipt.json'))
   assert r['guest_sha256']==s['guestBinarySha256'] and r['guest_size']==7640
  rows=[]
  for r,(n,c) in zip(s['rows'],[(150000000,678899),(300000000,325376)],strict=True):
   g=r['guest'];assert r['exit']==0 and g['iterations']==n and g['checksum']==c
   rows.append({k:g[k] for k in ['iterations','checksum','guestElapsedSec','guestTaskRuntimeSec','guestTaskRunnableWaitSec','taskIterationsPerSchedulerRuntimeSec','aggregateTicksPerGuestSec','guestTaskSlices'] }|{'hostBefore':r['hostNativeBefore']['iterationsPerCpuSec'],'hostAfter':r['hostNativeAfter']['iterationsPerCpuSec']})
  out[tag]={'archiveSha256':hashlib.sha256(open(f,'rb').read()).hexdigest(),'guestBinarySha256':s['guestBinarySha256'],'guest':i['guest'],'image':i['packages'],'rows':rows}
assert out['hvf-exact']['guestBinarySha256']==out['kvm']['guestBinarySha256']!=out['hvf-previous']['guestBinarySha256']
assert out['hvf-exact']['guest']==out['kvm']['guest']
out['ratios']=[{'iterations':h['iterations'],'hvfToKvmElapsed':h['guestElapsedSec']/k['guestElapsedSec'],'hvfToKvmScheduledWorkRate':h['taskIterationsPerSchedulerRuntimeSec']/k['taskIterationsPerSchedulerRuntimeSec'],'hvfToKvmRunnableWait':h['guestTaskRunnableWaitSec']/k['guestTaskRunnableWaitSec']} for h,k in zip(out['hvf-exact']['rows'],out['kvm']['rows'],strict=True)]
print(json.dumps(out,indent=2))
