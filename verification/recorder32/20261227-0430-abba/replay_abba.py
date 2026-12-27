import sys,pathlib,json,hashlib
from perfetto.trace_processor import TraceProcessor
root=pathlib.Path('/tmp/android0430/unpack')
out={}
for arm,pid in [('arm-2-on',4015),('arm-3-on',4506)]:
 d=root/arm; t=d/'guest-scheduler-binder.pftrace';meta=json.loads((d/'guest-scheduler-binder.json').read_text()); assert hashlib.sha256(t.read_bytes()).hexdigest()==meta['trace_sha256'] and t.stat().st_size==meta['trace_bytes']
 with TraceProcessor(trace=str(t)) as tp:
  def q(sql):return [r.__dict__ for r in tp.query(sql)]
  b=q('select * from trace_bounds')[0]; c=q("select * from clock_snapshot where clock_name in ('BOOTTIME','REALTIME') limit 12")
  losses=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0")
  p=q(f'select * from process where pid={pid}')
  th=q(f'select t.tid,t.utid,t.name,t.start_ts,t.end_ts from thread t join process p using(upid) where p.pid={pid} order by t.tid')
  s=q(f'select t.tid,t.name,state,count(*) n,sum(s.dur) ns,min(s.ts) start,max(s.ts+s.dur) end from thread_state s join thread t using(utid) join process p using(upid) where p.pid={pid} and s.dur>0 group by 1,2,3 order by 1,3')
  top=q('select coalesce(p.name,t.name) process,t.name thread,t.tid,sum(s.dur) ns from sched s join thread t using(utid) left join process p using(upid) where s.dur>0 and s.utid!=0 group by 1,2,3 order by 4 desc limit 20')
  out[arm]={'bounds':b,'clock':c,'losses':losses,'process':p,'threads':th,'states':s,'top_cpu':top}
print(json.dumps(out,indent=2))
