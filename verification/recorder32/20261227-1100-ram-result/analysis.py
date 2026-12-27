import json,hashlib,zipfile,pathlib,re
from perfetto.trace_processor import TraceProcessor
root=pathlib.Path('/tmp/ac1100');d=root/'unpacked';z=root/'result.zip'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(z)=='7a28f6c554d6802801d12c711ff1c93b7acac81fdf5149684b0dafdbdea638ed'
with zipfile.ZipFile(z) as archive:
 assert archive.testzip() is None
 for f in archive.infolist():
  if not f.is_dir():assert (d/f.filename).read_bytes()==archive.read(f)
 files=sum(not f.is_dir() for f in archive.infolist())
out={'artifact':17971140727,'sha':sha(z),'members':files,'arms':[]}
apk=json.loads((d/'apk-identity.json').read_text())
for arm in sorted(d.glob('arm-*')):
 rows=list(map(json.loads,(arm/'scheduler-numeric.jsonl').read_text().splitlines()))
 def nums(r,k):
  vals={}
  for row in r['sources'][k]['rows']:
   m=re.match(r'^(\w+):?\s+(\d+)',row)
   if m:vals[m[1]]=int(m[2])
  return vals
 mem=[nums(r,'meminfo') for r in rows if r['sources']['meminfo']['state']=='observed']
 vm=[nums(r,'vmstat') for r in rows if r['sources']['vmstat']['state']=='observed']
 keys=['pgscan_kswapd','pgscan_direct','pgsteal_kswapd','pgsteal_direct','pswpin','pswpout','allocstall_normal','allocstall_movable','oom_kill']
 vdelta={k:vm[-1][k]-vm[0][k] for k in keys if k in vm[0] and k in vm[-1]}
 assert len(set(m['MemTotal'] for m in mem))==1
 assert json.loads((arm/'apk-identity.json').read_text())==apk
 a={'arm':arm.name,'sample_count':len(rows),'elapsed':rows[-1]['hostElapsed']-rows[0]['hostElapsed'],'memtotal_kib':mem[0]['MemTotal'],'min_available_kib':min(m['MemAvailable'] for m in mem),'last_available_kib':mem[-1]['MemAvailable'],'psi_observations':sum(r['sources']['mempressure']['state']=='observed' for r in rows),'vmstat_delta':vdelta}
 rpath=arm/'report.json';meta=json.loads((arm/'guest-scheduler-binder.json').read_text())
 if not rpath.exists():
  a['no_report']=True;a['anr']=json.loads((arm/'app-exit-info.json').read_text());a['anr_threads']=json.loads((arm/'anr-threads.json').read_text())['threads'];a['trace_qualification']=meta['outcome'];out['arms'].append(a);continue
 r=json.loads(rpath.read_text());rec=json.loads((arm/'media-command.json').read_text())
 assert rec['nonce']==r['runNonce'] and rec['pid']==r['pid'] and rec['exitCode']==1
 a['cases']=len(r['cases']);a['failure']=r['failure'];e=r['encoderObservations'][0];a['encoder']={k:e.get(k) for k in ['queuedFrames','mediaPackets','inputEos','outputEos','callerScheduler','codec']}
 trace=arm/'guest-scheduler-binder.pftrace';assert meta['trace_sha256']==sha(trace) and meta['trace_bytes']==trace.stat().st_size and meta['trace_started'] and meta['trace_stop_verified'] and meta['pull_verified'] and meta['idle_gate_matches_terminal_identity']
 with TraceProcessor(trace=str(trace)) as tp:
  def q(sql):return [v.__dict__ for v in tp.query(sql)]
  b=q('select * from trace_bounds')[0];cl=q("select * from clock_snapshot where clock_name='BOOTTIME' limit 1");assert cl and cl[0]['ts']==cl[0]['clock_value']
  loss=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0")
  a['trace']={'bounds':b,'clock':cl,'losses':loss,'sha':sha(trace)}
  tp.query('INCLUDE PERFETTO MODULE android.binder')
  req=next(x['elapsedMs'] for x in r['lifecycle'] if x['event']=='encoder-create-request')*1000000
  start=next((x['elapsedMs'] for x in r['lifecycle'] if x['event']=='encoder-started'),None)
  fail=next(x['elapsedMs'] for x in r['lifecycle'] if x['event']=='encoder-failure-progress')*1000000
  windows=[('create/configure',req,start*1000000 if start else fail)]
  if start:windows.append(('encode',start*1000000,fail))
  a['trace_windows']=[]
  for name,s,e in windows:
   original_s, original_e=s,e; s=max(s,b['start_ts']); e=min(e,b['end_ts']);
   if e<=s: a['trace_windows'].append({'phase':name,'original_start':original_s,'original_end':original_e,'unobserved':True}); continue
   cpu={}
   for group,cond in [('kswapd',"t.name like 'kswapd%'"),('sensor',"p.name like '%sensors-service%'"),('trace',"p.name like '%traced_probes%'"),('codec',"p.name='media.swcodec'"),('app',f"p.pid={r['pid']}"),('idle','s.utid=0')]:
    cpu[group]=q(f"select coalesce(sum(min(s.ts+s.dur,{e})-max(s.ts,{s})),0) ns from sched s join thread t using(utid) left join process p using(upid) where s.dur>0 and s.ts<{e} and s.ts+s.dur>{s} and {cond}")[0]['ns']
   binder=q(f"select count(*) n,coalesce(sum(client_dur),0) client_ns,coalesce(sum(server_dur),0) server_ns from android_binder_txns where client_pid={r['pid']} and is_sync=1 and client_ts>={s} and client_ts+client_dur<={e}")[0]
   a['trace_windows'].append({'phase':name,'original_start':original_s,'original_end':original_e,'start':s,'end':e,'duration_ns':e-s,'cpu':cpu,'binder':binder})
 out['arms'].append(a)
(root/'analysis.json').write_text(json.dumps(out,indent=2))
for a in out['arms']:
 print(a['arm'],a['sample_count'],a['memtotal_kib'],a['min_available_kib'],a['psi_observations'],a['vmstat_delta'],a.get('encoder'),a.get('trace_qualification'))
 for w in a.get('trace_windows',[]):
  if w.get('unobserved'): print(w); continue
  print(w['phase'],round(w['duration_ns']/1e9,3),{k:round(v/1e9,3) for k,v in w['cpu'].items()},'binder',w['binder'])
