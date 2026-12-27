"""Verify exact original hosted diagnostic artifacts, then inspect successful original traces."""
import pathlib,hashlib,json,zipfile
from perfetto.trace_processor import TraceProcessor
root=pathlib.Path(__file__).parent
ids={'17949817237':'f75926f3ade3d9812951fe775e295f754e9b06073d58a8a3a735cd1ac5a4d2a7','17949465816':'7d06d334d8e63782bd8923843e5caf4831411d87fff0b95d25c2b10af32b8967','17949097387':'45a82dc60f19bed715172ea14245aff6b6ebe665b7633e2f14efefccc29048a5'}
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
out={'run':52038993118,'source_head':'a98b49b03b534c2c051444ca9c7d5c8d1418ee88','arms':[]}
for aid,expected in ids.items():
 archive=root/f'recorder-{aid}.zip'; assert sha(archive)==expected
 directory=root/f'recorder-{aid}'
 with zipfile.ZipFile(archive) as z:
  for f in z.infolist():
   path=pathlib.PurePosixPath(f.filename)
   assert not path.is_absolute() and '..' not in path.parts
   if not f.is_dir(): assert (directory/path).read_bytes()==z.read(f)
 apk=json.loads((directory/'apk-identity.json').read_text())
 for cpu in (1,2):
  arm=directory/f'cpu-{cpu}'; trace_mode=int((arm/'trace-original-mode.txt').read_text()); report=json.loads((arm/'report.json').read_text()); rec=json.loads((arm/'media-command.json').read_text()); assert json.loads((arm/'apk-identity.json').read_text())==apk and rec['nonce']==report['runNonce'] and rec['pid']==report['pid']
  assert int((arm/'original-exit.txt').read_text()) == rec['exitCode']
  a={'artifact':aid,'sha':expected,'cpu':cpu,'trace':trace_mode,'apk_identity':apk,'runtime_identity':json.loads((arm/'runtime-identity.json').read_text()),'exit':int((arm/'original-exit.txt').read_text()),'cases':len(report['cases']),'passed':report.get('passed'),'failure':report.get('failure'),'allocation':json.loads((arm/'allocation-phases.json').read_text()),'encoders':report['encoderObservations'],'trace_observations':[]}
  if trace_mode:
   trace=arm/'guest-scheduler-binder.pftrace'; meta=json.loads((arm/'guest-scheduler-binder.json').read_text());assert meta['trace_sha256']==sha(trace) and meta['trace_bytes']==trace.stat().st_size and meta['trace_started'] and meta['trace_stop_verified'] and meta['pull_verified'] and meta['original_exit']==a['exit']
   with TraceProcessor(trace=str(trace)) as tp:
    def q(sql):return [row.__dict__ for row in tp.query(sql)]
    bounds=q('select * from trace_bounds')[0];clocks=q("select * from clock_snapshot where clock_name='BOOTTIME' limit 1")
    losses=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0")
    a['trace_receipt']={'sha':sha(trace),'bounds':bounds,'clock':clocks,'losses':losses}
    assert clocks and clocks[0]['ts']==clocks[0]['clock_value']
    tp.query('INCLUDE PERFETTO MODULE android.binder')
    for obs in report['encoderObservations']:
     codec=obs['codec'];tid=obs['callerScheduler']['callerTid'];pid=report['pid']
     first=next(z['elapsedMs'] for z in report['lifecycle'] if z['event']=='encoder-started' and z['details']==codec)*1000000
     last=next(z['elapsedMs'] for z in report['lifecycle'] if z['event'] in ('encoder-output','encoder-failure-progress') and z['details'].startswith(codec))*1000000
     assert bounds['start_ts']<=first<last<=bounds['end_ts']
     row=q(f'select t.tid,t.utid,p.pid from thread t join process p using(upid) where t.tid={tid} and p.pid={pid}');assert len(row)==1
     states=q(f"select state,count(*) n,sum(min(ts+dur,{last})-max(ts,{first})) ns from thread_state where utid={row[0]['utid']} and dur>0 and ts<{last} and ts+dur>{first} group by state order by state")
     overlap=sum(x['ns'] for x in states)
     binder=q(f'select client_thread,server_process,count(*) n,sum(client_dur) client_ns,sum(server_dur) server_ns,max(client_dur) max_ns from android_binder_txns where client_pid={pid} and is_sync=1 and client_ts>={first} and client_ts+client_dur<={last} group by 1,2 order by client_ns desc')
     a['trace_observations'].append({'codec':codec,'window_ns':last-first,'caller_known_ns':overlap,'caller_states':states,'binder':binder,'complete':overlap==last-first and not losses})
  out['arms'].append(a)
print(json.dumps(out,indent=2,sort_keys=True))
