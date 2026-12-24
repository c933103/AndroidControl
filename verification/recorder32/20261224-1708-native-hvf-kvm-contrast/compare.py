import json,zipfile,hashlib,pathlib
p=pathlib.Path('.')
files={'kvm':p/'../android32-1433-native/result.zip','hvf':p/'artifact.zip'}
out={}
for mode,fn in files.items():
 with zipfile.ZipFile(fn) as z:
  assert z.testzip() is None
  a=json.loads(z.read('guest-native-summary.json')); i=json.loads(z.read('guest-progress-identity.json')); accel=json.loads(z.read('acceleration.json'))
  assert a['host']==mode and a['hostWitnessQualified'] and a['guestBinarySha256']==a['deviceBinarySha256']
  assert i['complete'] and i['guestOnlineCpus']==1 and i['packages']['emulator']['revision']=='37.3.10' and i['packages']['systemImage']['revision']=='9'
  assert accel['usable'] and accel['hypervisor']==mode
  data=[]
  for r,(n,checksum) in zip(a['rows'],[(150000000,678899),(300000000,325376)],strict=True):
   g=r['guest']; assert r['exit']==0 and g['iterations']==n and g['checksum']==checksum
   data.append(dict(iterations=n,checksum=checksum,elapsed_s=g['guestElapsedSec'],task_runtime_s=g['guestTaskRuntimeSec'],runnable_wait_s=g['guestTaskRunnableWaitSec'],work_per_task_cpu_s=g['taskIterationsPerSchedulerRuntimeSec'],aggregate_cpu_ticks_per_guest_second=g['aggregateTicksPerGuestSec'],context_slices=g['guestTaskSlices'],host_before_work_per_cpu_s=r['hostNativeBefore']['iterationsPerCpuSec'],host_after_work_per_cpu_s=r['hostNativeAfter']['iterationsPerCpuSec'],host_direct_guest=r.get('hostDirectGuestWitness',{})))
 out[mode]={'archive_sha256':hashlib.sha256(fn.read_bytes()).hexdigest(),'guest_identity':i,'guest_binary':a['guestBinarySha256'],'compiler':a['compiler'],'rows':data}
assert out['kvm']['guest_identity']['guest']==out['hvf']['guest_identity']['guest']
assert out['kvm']['guest_binary']!=out['hvf']['guest_binary']
out['contrast']=[{'work':k['iterations'],'hvf_kvm_elapsed_ratio':h['elapsed_s']/k['elapsed_s'],'hvf_kvm_task_cpu_ratio':h['work_per_task_cpu_s']/k['work_per_task_cpu_s'],'hvf_kvm_runnable_wait_ratio':h['runnable_wait_s']/k['runnable_wait_s']} for k,h in zip(out['kvm']['rows'],out['hvf']['rows'],strict=True)]
print(json.dumps(out,indent=2))
