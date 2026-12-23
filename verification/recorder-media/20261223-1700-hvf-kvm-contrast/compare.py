#!/usr/bin/env python3
"""Compare archived installed recorder runs. No runtime or policy changes."""
import hashlib,json,pathlib,sys,zipfile,statistics
ROOT=pathlib.Path(sys.argv[1]); META=json.loads(pathlib.Path(__file__).with_name('artifact-metadata.json').read_text())
rows=[]
for a in META:
    f=ROOT / f"{a['id']}.zip"
    b=f.read_bytes(); assert hashlib.sha256(b).hexdigest()==a['digest'].split(':')[1]
    with zipfile.ZipFile(f) as z:
        assert z.testzip() is None
        def read(n):return json.loads(z.read(n+'.json'))
        report,identity,accel,host,command=[read(n) for n in ('report','runtime-identity','acceleration','host-resources','media-command')]
        assert report['runNonce']==command['nonce'] and report['pid']==command['pid']
        assert (report['sdk']==35)==('api-35' in a['name'])
        events=report['lifecycle']
        def time(n):return next(x['elapsedMs'] for x in events if x['event']==n) 
        outcome=report.get('encoderFailure') or report.get('decoderFailure')
        enc_done=next((x for x in events if x['event']=='encoder-output'),None)
        decode=report['cases'][0]['decodeObservations'] if report['cases'] else report.get('decoderFailure')
        queue=next((x for x in decode['sampleOperations'] if x['name']=='queueInputBuffer'),None) if decode else None
        rows.append({'artifact':a['id'],'name':a['name'],'exactHead':a['head'],'sha256':a['digest'].split(':')[1],
          'systemImage':identity['packages']['systemImage']['revision'],'fingerprint':identity['guest']['ro.build.fingerprint'],
          'emulator':identity['packages']['emulator']['revision'],'guestCpus':identity['guestOnlineCpus'],'hypervisor':accel['hypervisor'],
          'hostLoad':host['loadAverage'],'hostCpus':host['logicalCpus'],'buildDaemonsAbsent':host['buildDaemonsAbsent'],
          'passed':report['passed'],'cases':len(report['cases']), 'exit':command['exitCode'],'cleanup':command['cleanup'],
          'aacCreateMs':time('encoder-created')-time('encoder-create-request'),
          'aacEncodeMs':(enc_done['elapsedMs'] if enc_done else time('encoder-failure-progress'))-time('encoder-started'),
          'aacCodecOutput':enc_done['details'] if enc_done else outcome,
          'firstDecoderLoopMs':decode['loop']['wallNs']/1e6 if decode else None,
          'firstDecoderCpuMs':decode['loop']['callerCpuNs']/1e6 if decode else None,
          'firstDecoderRunqueueMs':decode['callerScheduler']['runqueueWaitNs']/1e6 if decode else None,
          'firstDecoderQueueMeanMs':queue['totalNs']/queue['count']/1e6 if queue else None,
          'firstDecoderQueueMaxMs':queue['maxNs']/1e6 if queue else None,
          'firstDecoderInputEos':decode['inputEos'] if decode else None,
          'firstDecoderOutputEos':decode['outputEos'] if decode else None,
          'firstDecoderFrames':decode['outputFrames'] if decode else None,
          'hostStartupMs':command['startupDurationNs']/1e6,'hostExecutionMs':command['executionDurationNs']/1e6})
assert len(rows)==7
kvm=[r for r in rows if r['hypervisor']=='kvm'];hvf35=[r for r in rows if r['hypervisor']=='hvf' and r['systemImage']=='9']
assert len(kvm)==4 and len(hvf35)==2 and all(r['passed'] and r['cases']==11 and r['exit']==0 for r in kvm)
assert len(set(r['fingerprint'] for r in kvm+hvf35))==1
assert {r['guestCpus'] for r in kvm}=={1,2} and {r['guestCpus'] for r in hvf35}=={1}
assert all(not r['passed'] and not r['cases'] and r['exit']==1 for r in hvf35)
assert all(r['cleanup']=='stopped-and-absent' for r in rows)
print(json.dumps({'rows':rows}, indent=2))
