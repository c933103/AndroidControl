import pathlib,hashlib,json,zipfile
from perfetto.trace_processor import TraceProcessor
root=pathlib.Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(root/'result.zip')=='c23171c5684d99f2a4ea36a20411c8c4f243d328905c522d2c4a0ac0f54191d0'
d=root/'data'
with zipfile.ZipFile(root/'result.zip') as z:
 assert all((d/f.filename).read_bytes()==z.read(f) for f in z.infolist() if not f.is_dir())
apk=json.loads((d/'apk-identity.json').read_text())
out={'run':52076145401,'artifact':17967155019,'sha256':sha(root/'result.zip'),'arms':[]}
for arm in sorted(d.glob('arm-*')):
 report=json.loads((arm/'report.json').read_text());rec=json.loads((arm/'media-command.json').read_text());runtime=json.loads((arm/'runtime-identity.json').read_text());mode=int((arm/'trace-original-mode.txt').read_text())
 assert json.loads((arm/'apk-identity.json').read_text())==apk and rec['nonce']==report['runNonce'] and rec['pid']==report['pid']
 assert int((arm/'original-exit.txt').read_text())==rec['exitCode']
 a={'arm':arm.name,'cpu':runtime['guestOnlineCpus'],'trace':mode,'runtime_identity':runtime,'apk_identity':apk,'exit':rec['exitCode'],'cases':len(report['cases']),'failure':report.get('failure'),'encoders':report['encoderObservations'],'trace_windows':[]}
 if mode:
  trace=arm/'guest-scheduler-binder.pftrace';meta=json.loads((arm/'guest-scheduler-binder.json').read_text())
  assert meta['trace_sha256']==sha(trace) and meta['trace_bytes']==trace.stat().st_size and meta['trace_started'] and meta['trace_stop_verified'] and meta['pull_verified'] and meta['original_exit']==a['exit'] and meta['idle_gate_matches_terminal_identity']
  with TraceProcessor(trace=str(trace)) as tp:
   def q(sql):return [r.__dict__ for r in tp.query(sql)]
   bounds=q('select * from trace_bounds')[0];clocks=q("select * from clock_snapshot where clock_name='BOOTTIME' limit 1")
   losses=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0")
   assert clocks and clocks[0]['ts']==clocks[0]['clock_value']
   a['trace_receipt']={'sha':sha(trace),'bounds':bounds,'clock':clocks,'losses':losses}
   tp.query('INCLUDE PERFETTO MODULE android.binder')
   for obs in report['encoderObservations']:
    codec=obs['codec'];tid=obs['callerScheduler']['callerTid'];pid=report['pid']
    first=next(z['elapsedMs'] for z in report['lifecycle'] if z['event']=='encoder-started' and z['details']==codec)*1000000
    last=next(z['elapsedMs'] for z in report['lifecycle'] if z['event'] in ('encoder-output','encoder-failure-progress') and z['details'].startswith(codec))*1000000
    assert bounds['start_ts']<=first<last<=bounds['end_ts']
    rows=q(f"select t.tid,t.utid,t.name from thread t join process p using(upid) where p.pid={pid} and (t.tid={tid} or t.name in ('MediaCodec_loop','CCodecWatchdog','CCodec','CodecLooper')) order by 1")
    record=[]
    for row in rows:
     states=q(f"select state,count(*) n,sum(min(ts+dur,{last})-max(ts,{first})) ns from thread_state where utid={row['utid']} and dur>0 and ts<{last} and ts+dur>{first} group by state order by state")
     if not states:continue
     record.append({**row,'states':states,'covered_ns':sum(x['ns'] for x in states)})
    binder=q(f'select client_thread,server_process,count(*) n,sum(client_dur) client_ns,sum(server_dur) server_ns,max(client_dur) max_ns from android_binder_txns where client_pid={pid} and is_sync=1 and client_ts>={first} and client_ts+client_dur<={last} group by 1,2 order by client_ns desc')
    server=q(f"select coalesce(p.name,t.name) process,t.name thread,sum(min(s.ts+s.dur,{last})-max(s.ts,{first})) ns from sched s join thread t using(utid) left join process p using(upid) where s.dur>0 and s.utid!=0 and s.ts<{last} and s.ts+s.dur>{first} group by 1,2 order by 3 desc limit 15")
    a['trace_windows'].append({'codec':codec,'first':first,'last':last,'window_ns':last-first,'threads':record,'binder':binder,'top_cpu':server})
 out['arms'].append(a)
(root/'trace-analysis.json').write_text(json.dumps(out,indent=2))
for a in out['arms']:
 print(a['arm'],a['cpu'],a['trace'],a['exit'],a['cases'])
 for v in a['trace_windows']:
  print(v['codec'],'wall',round(v['window_ns']/1e9,4),'losses',a['trace_receipt']['losses'])
  for t in v['threads']:print(t['tid'],t['name'],round(t['covered_ns']/1e9,4),[(s['state'],round(s['ns']/1e9,4)) for s in t['states']])
  print('binder',[(b['client_thread'],b['server_process'],b['n'],round(b['client_ns']/1e9,3),round(b['max_ns']/1e6,2)) for b in v['binder'][:10]])
  print('cpu',[(s['process'],s['thread'],round(s['ns']/1e9,3)) for s in v['top_cpu'][:7]])
