import json,hashlib,pathlib,zipfile
from perfetto.trace_processor import TraceProcessor
root=pathlib.Path('data')
d=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert d(pathlib.Path('new.zip'))=='e2c9b4a6c67f4e6c4f56cc0b5ecf28a7e07b4ff87af9b0cf16f8569721558f49'
assert zipfile.ZipFile('new.zip').testzip() is None
o=[]
for cpu in (1,2):
 arm=root/f'cpu-{cpu}'; t=arm/'post-replay-trace'
 load=lambda p:json.loads(p.read_text())
 orig=load(arm/'report.json'); r=load(t/'report.json'); replay=load(t/'post-replay-result.json'); meta=load(t/'guest-scheduler-binder.json')
 assert replay['originalNonce']==orig['runNonce'] and replay['replayNonce']==r['runNonce'] and replay['replayPid']==r['pid'] and orig['runNonce']!=r['runNonce']
 assert d(t/'guest-scheduler-binder.pftrace')==meta['trace_sha256']
 assert load(arm/'apk-identity.json')==load(root/'apk-identity.json')
 result={'cpu':cpu,'originalExit':replay['originalExit'],'originalCases':len(orig['cases']),'replayExit':replay['replayExit'],'replayCases':len(r['cases']),'replayFailure':r.get('failure'),'windows':[]}
 with TraceProcessor(trace=str(t/'guest-scheduler-binder.pftrace')) as tp:
  q=lambda s:[x.__dict__ for x in tp.query(s)]
  bounds=q('select * from trace_bounds')[0];cl=q("select * from clock_snapshot where clock_name='BOOTTIME' limit 1"); assert cl and cl[0]['ts']==cl[0]['clock_value']
  loss=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0")
  result['trace_losses']=loss;result['trace_bounds_ns']=bounds
  tp.query('INCLUDE PERFETTO MODULE android.binder')
  threads=q(f"select t.tid,t.utid,t.name,p.pid from thread t join process p using(upid) where p.pid={r['pid']}")
  result['app_threads']=threads
  life=r['lifecycle']; pairs=[('encoder-create-request','encoder-created'),('encoder-configure-request','encoder-configured' if cpu==2 else 'encoder-failure-progress')]
  for aevent,bevent in pairs:
   a=next(z['elapsedMs'] for z in life if z['event']==aevent)*1000000;b=next(z['elapsedMs'] for z in life if z['event']==bevent)*1000000
   assert bounds['start_ts']<=a<b<=bounds['end_ts']
   binder=q(f"select client_thread,server_process,count(*) n,sum(client_dur) client_ns,sum(server_dur) server_ns,max(client_dur) max_ns from android_binder_txns where client_pid={r['pid']} and is_sync=1 and client_ts>={a} and client_ts+client_dur<={b} group by 1,2 order by client_ns desc")
   states=q(f"select p.name process,t.name thread,t.tid,state,sum(min(ts+dur,{b})-max(ts,{a})) ns from thread_state s join thread t using(utid) join process p using(upid) where s.dur>0 and s.ts<{b} and s.ts+s.dur>{a} and ((p.pid={r['pid']} and (t.name like 'Instr:%' or t.name='MediaCodec_loop')) or (p.name='media.swcodec' and t.name like '%encoder%')) group by 1,2,3,4 order by 1,2,3,4")
   result['windows'].append(dict(start=a,end=b,stage=aevent,binder=binder,states=states))
 o.append(result)
print(json.dumps(o,indent=2,sort_keys=True))
