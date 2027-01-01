"""Print a numeric summary of a pinned synthetic AndroidControl #32 receipt.
Usage: python3 review.py 10|11|20|21
Does not extract members. A real test failure is still a useful observation.
"""
import hashlib,json,sys,zipfile
from pathlib import Path
assert __debug__
assert len(sys.argv)==2 and sys.argv[1] in ('10','11','20','21')
key=sys.argv[1]
ncpu,tr=key
artifacts={
  "10": [
    "ff02c1e2bfc814fbc13b2bd9c4be5f7ce236e7ea9302cc31c0de3540d61e5ec8",
    29157,
    18398243048
  ],
  "11": [
    "68e8b12fe6b989d33e6ad6eaae636a0b6b3d3fff39a7ee4b20211cfa41475d5d",
    753056,
    18397742955
  ],
  "20": [
    "3065abb841845edb17a9e453ebde0f6a9855872fea2871f7e69baab6add99d41",
    45808,
    18398731149
  ],
  "21": [
    "78bd07edfa57c1ed64832e98392d53eba3a1906687346fe48680312516c85de9",
    3386291,
    18398337251
  ]
}
digest,size,artifact=artifacts[key]
file=Path(key+'.zip')
assert file.stat().st_size==size
assert ncpu in ('1','2') and tr in ('0','1')
assert hashlib.sha256(Path(file).read_bytes()).hexdigest()==digest
n=int(ncpu)
z=zipfile.ZipFile(file)
assert len(z.namelist())==len(set(z.namelist())) and z.testzip() is None
arm=lambda path:z.read('arm/'+path)
read=lambda name:json.loads(arm(name+'.json'))
out=json.loads(z.read('quiet-trace-contrast-outcomes.json'))
assert out['profiles_verified']
o=out['arms']['arm']
for criterion in ('sampler_qualified','precommand_receipt_verified','install_stages_verified','artifact_attested','gpu_contrast_qualified','profile_observed'):
    assert o[criterion],criterion
assert o['overlap_samples']==0 and o['gpu_requested']=='swiftshader'
assert b'swiftshader' in arm('guest-renderer.txt').lower()
assert arm('guest-cpu-topology.txt').decode().split()==[('0' if n==1 else '0-1')]*3
assert arm('trace-original-mode.txt').strip().decode()==tr
assert read('apk-identity')==json.loads(z.read('apk-identity.json'))
assert [read('apk-identity')[k]['sha256'] for k in ('app','test')]==['35e3d941e3d557a82e06a577b595953bbf82cad33e4707a07de7db4315a1e86b','95ab7bcc98d77df39106fed0bca6863e98698b3fe562c5750196c24b0cc68485']
a=read('guest-scheduler-binder');b=read('media-command');r=read('report')
assert not a['errors'] and a['original_exit']==b['exitCode']==int(o['original_exit'])
assert a['created_identity']['nonce']==b['nonce']==r['runNonce'] and a['created_identity']['pid']==b['pid']==r['pid']
assert a['trace_requested']==a['trace_started']==(tr=='1')
assert r['input']=='generated 440 Hz PCM, 48000 Hz stereo, one second' and r['sdk']==35 and r['mode']=='integration'
if tr=='1':
    raw=arm('guest-scheduler-binder.pftrace')
    assert a['trace_stop_verified'] and a['pull_verified'] and a['trace_bytes']==len(raw)
    assert hashlib.sha256(raw).hexdigest()==a['trace_sha256']
else:
    assert 'arm/guest-scheduler-binder.pftrace' not in z.namelist()
elapsed=a['precommand_guest_end_ns']-a['precommand_guest_start_ns']
assert elapsed==o['precommand_duration_ns']==a['precommand_guest_duration_ns'] and elapsed>=10**10
idle=a['precommand_idle_cpu_end_ns']-a['precommand_idle_cpu_start_ns']
assert idle==o['guest_idle_cpu_ns']==a['precommand_idle_cpu_ns']
assert 0<=idle<=n*elapsed+(n+1)*10000000 and idle/(n*elapsed)==o['guest_idle_share']
runtime=read('runtime-identity')
assert runtime['complete'] and not runtime['errors'] and runtime['guestOnlineCpus']==n
assert runtime['packages']=={'emulator':{'revision':'37.3.10'},'systemImage':{'revision':'9'}}
assert runtime['guest']['ro.build.fingerprint']=='google/sdk_gphone64_x86_64/emu64xa:15/AE3A.240806.043/12960925:userdebug/dev-keys'
assert arm('integration-source.txt').decode().splitlines()[:2]==['6f5d142ecfe6601a9f8f587c696be4cef63143f7','137ebe8cb132b517a16fb2cc66001ee88a41e453']
assert arm('host-install-stages.txt').decode().splitlines()==['app-install start','app-install exit 0','test-install start','test-install exit 0','registration start','registration exit 0']
trace_idle=None
if tr=='1':
    import itertools
    path=Path(__file__).resolve().parent.parent/'20270101-swiftshader-paired'
    assert hashlib.sha256((path/'compare.py').read_bytes()).hexdigest()=='d9dbd06084767103bdac6d25188fba9a947f99dc0cff1ea16c087c5eb1429762'
    sys.path.insert(0,str(path))
    from compare import extract
    sched=extract(raw)[0]
    assert set(sched)==set(range(n))
    start,end=a['precommand_guest_start_ns'],a['precommand_guest_end_ns']
    trace_idle=0
    for line in sched.values():
        assert line[0][0]<=start<end<=line[-1][0]
        trace_idle+=sum(max(0,min(rgt[0],end)-max(lft[0],start)) for lft,rgt in itertools.pairwise(line) if lft[1]==0)
assert b['totalCeilingAdhered'] and b['executionSeconds']==180 and b['totalCeilingSeconds']==370
assert o['passed']==b['finalPassVerified']==(b['exitCode']==0)==(n==2)
assert not b['timedOut']
stages=[x['event'] for x in r['lifecycle']]
assert stages[0]=='run-start'
exit_reason=None
if n==1:
    e=read('app-exit-info')
    ent,=e['records']
    assert e['result']=='matched' and e['pid']==r['pid']==ent['pid']
    assert ent['package']==e['package']=='org.androidcontrol.app'
    assert e['startedMs']<=ent['timestampMs']<=e['observedThroughMs']
    exit_reason=[ent['reason'],ent['subreason']]
    assert b['outcome']=='missing-or-invalid-terminal'
if key=='10':
    assert exit_reason==[13,13] and stages==['run-start']
    assert not {'passed','cases','encoderObservations','failure'}.intersection(r)
    assert b'shortMsg=Process crashed.' in arm('instrumentation.txt')
    assert not arm('app-codec.txt').strip()
    phase='system-invalid-start-no-terminal'
elif key=='11':
    assert exit_reason==[10,21] and r['passed'] is False and r['cases']==[]
    assert 'Released state' in r['failure']
    assert b'[c2.android.aac.encoder] previous call to allocate exceeded timeout' in arm('app-codec.txt')
    assert stages[1:5]==['encoder-create-request','encoder-created','encoder-configure-request','encoder-failure-progress']
    assert r['encoderObservations'][0]['queuedFrames']==0
    phase='aac-encoder-watchdog'
else:
    assert r['passed'] is True and b['outcome']=='terminal-pass'
    phase='passed'
cases=[c['case'] for c in r.get('cases',[])]
expected=[name+'-'+suffix for name in ('aac','opus') for suffix in ('roundtrip-1','roundtrip-2','truncated','empty','mismatch')]+['aac-unseekable-output-rejected']
assert cases==expected[:len(cases)]
if n==2:assert cases==expected and not b['timedOut'] and o['encoder_gate']
def ms(v):return None if v is None else round(v/1000000,3)
def caller(row):
    x=row.get('callerScheduler') or {}
    return [ms(x.get(k)) for k in ['windowWallNs','cpuNs','runqueueWaitNs']]
w=[]
if 'arm/allocation-phases.json' in z.namelist():
    p=read('allocation-phases')
    assert p['nonce']==b['nonce'] and p['pid']==b['pid']
    for c in p.get('windows',[]):
        w.append([c.get('case'),c.get('allocateToCreatedMs'),c.get('mediaTypeToFirstQueryMs'),ms(c.get('createWallNs')),c.get('configureReturned'),c.get('queuedInputs'),c.get('watchdog') is not None,caller(c)])
enc=[[q['codec'].split('/')[0],q['outcome'],q['inputEos'],q['outputEos'],q['queuedFrames'],caller(q)] for q in r.get('encoderObservations',[])]
print(json.dumps(dict(artifact=artifact,phase=phase,exit_reason=exit_reason,trace_idle_cpu_ns=trace_idle,cpus=n,trace=bool(int(tr)),sha256=digest,count=len(z.namelist()),guest_elapsed_ms=ms(elapsed),guest_idle_cpu_ms=ms(idle),host_execution_ms=ms(b['executionDurationNs']),timed_out=b['timedOut'],passed=r.get('passed'),cases=len(cases) if 'cases' in r else None,encoders=enc,decoder_windows=w),sort_keys=True))
