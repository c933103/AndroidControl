"""Two pinned one-vCPU API35 synthetic guest receipts. No log or audio extraction.
Usage: python3 replay.py 10  (new untraced) or python3 replay.py 11 (traced).
"""
import hashlib,json,sys,zipfile,re
from pathlib import Path
assert __debug__
assert len(sys.argv)==2 and sys.argv[1] in ('10','11')
key=sys.argv[1]
ncpu,tr=key
artifacts={
    "10": ["4e790193c5b055275bc00e4885759d658e977e766270eb5edd10f33fd8c5c08f",31663,18401281902],
    "11": ["68e8b12fe6b989d33e6ad6eaae636a0b6b3d3fff39a7ee4b20211cfa41475d5d",753056,18397742955]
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
assert b['totalCeilingAdhered'] and b['executionSeconds']==180 and b['totalCeilingSeconds']==370
assert o['passed'] is False and b['finalPassVerified'] is False and b['exitCode']!=0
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

assert n==1 and len(z.namelist())==48
assert exit_reason==[10,21] and 'invalidStartPredicates' not in ent
assert r['passed'] is False and r['cases']==[] and read('allocation-phases')['windows']==[]
assert b['exitCode']==1 and o['passed'] is False and not b['finalPassVerified']
assert stages==['run-start','encoder-create-request','encoder-created','encoder-configure-request',
                'encoder-failure-progress','encoder-release-request','encoder-released']
assert 'Released state' in r['failure']
v,=r['encoderObservations']
assert v['codec'].split('/')[0]=='c2.android.aac.encoder' and v['outcome']=='failure'
assert v['queuedFrames']==v['mediaPackets']==0 and not v['inputEos'] and not v['outputEos']
setup=None
if tr=='0':
    setup=json.loads(z.read('image-setup.json'))
    assert setup=={'seconds':39.993,'stage':'installed-rev9'}
    assert b'Failure-only exit predicate parser: 6b40481fad5a04682aba04b7e45f6d5c8dd42ccf' in z.read('host-diagnostic-source.txt')
else:
    assert 'image-setup.json' not in z.namelist()
logs=arm('app-codec.txt').decode().splitlines()
events={}
for name,needle in [
    ('allocate','allocate(c2.android.aac.encoder)'),
    ('component','Created component [c2.android.aac.encoder]'),
    ('type','read media type: audio/mp4a-latm'),
    ('watchdog','[c2.android.aac.encoder] previous call to allocate exceeded timeout'),
    ('queryLog','query failed after returning 10 values (BAD_INDEX)'),
    ('released','configure() is valid only at Initialized state; currently at Released state')]:
    line,=[l for l in logs if needle in l]
    at,pid,thread=line.split()[:3]
    assert re.fullmatch(r'\d+\.\d{3}',at) and int(pid)==r['pid']
    events[name]=(int(at.replace('.','')),int(thread))
assert len({t for k,(u,t) in events.items() if k in ('allocate','component','type','queryLog')})==1
assert events['watchdog'][1]!=events['allocate'][1]
stamps={k:u for k,(u,t) in events.items()}
assert list(stamps.values())==sorted(set(stamps.values()))
life={q['event']:q['elapsedMs'] for q in r['lifecycle']}
assert life['encoder-create-request']<=stamps['allocate']<stamps['watchdog']<stamps['queryLog']<=life['encoder-created']<=life['encoder-configure-request']<=stamps['released']<=life['encoder-failure-progress']
# Report only guest monotonic timing deltas. Do not expose any kernel/application identifiers.
stats=[json.loads(x) for x in arm('scheduler-numeric.jsonl').splitlines()]
assert len(stats)==24 and all(x['sources']['uptime']['state']=='observed' for x in stats)
samples=[[int(k.replace('.','')) for k in x['sources']['uptime']['rows'][0].split()] for x in stats]
assert len(set(y[1] for y in samples))==1 and all(y[0]>x[0] for x,y in zip(samples,samples[1:]))
print(json.dumps(dict(artifact=artifact,sha256=digest,bytes=size,entries=len(z.namelist()),setup=setup,
    trace=bool(int(tr)),cpus=n,pre_sample_ms=(samples[-1][0]-samples[0][0])*10,
    pre_sample_idle_ms=0,precommand_ms=elapsed//10**6,precommand_idle_ns=idle,exit_codes=exit_reason,
    relative_to_allocate_ms={k:v-stamps['allocate'] for k,v in stamps.items()},
    app_create_ms=life['encoder-created']-life['encoder-create-request'],
    encoder_queued_frames=v['queuedFrames'],checks=len(r['cases']),host_timeout=b['timedOut'],
    host_execution_ms=round(b['executionDurationNs']/1e6,3)),indent=2,sort_keys=True))
