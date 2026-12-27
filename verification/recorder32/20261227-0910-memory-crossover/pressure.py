import json,pathlib
from perfetto.trace_processor import TraceProcessor
p=pathlib.Path(__file__).resolve().parent/'data'
for arm in [p/'arm-2-on',p/'arm-3-on']:
 report=json.loads((arm/'report.json').read_text()); obs=report['encoderObservations'][0]; codec=obs['codec']
 events={x['event']:x['elapsedMs']*1000000 for x in report['lifecycle'] if x['details']==codec or x['details'].startswith(codec+' ')}
 start,end=events['encoder-started'],events.get('encoder-output',events.get('encoder-failure-progress')); alloc=events['encoder-created']; req=next(x['elapsedMs']*1000000 for x in report['lifecycle'] if x['event']=='encoder-create-request')
 with TraceProcessor(trace=str(arm/'guest-scheduler-binder.pftrace')) as tp:
  def q(s):return [x.__dict__ for x in tp.query(s)]
  bounds=q('select * from trace_bounds')[0]
  print(arm.name, 'trace bounds',bounds,'pid',report['pid'])
  for label,begin,last in [('pre',max(bounds['start_ts'],req-20000000000),req),('create/configure',req,start),('encode',start,end),('post',end,min(bounds['end_ts'],end+10000000000))]:
   if last<=begin:continue
   print(label,round((last-begin)/1e9,3))
   for group,sql in [('kswapd',"t.name like 'kswapd%'"),('sensor',"p.name like '%sensors-service%'"),('trace',"p.name like '%traced_probes%'"),('codec',"p.name='media.swcodec'"),('all app',f'p.pid={report["pid"]}'),('idle','s.utid=0')]:
    x=q(f"select coalesce(sum(min(s.ts+s.dur,{last})-max(s.ts,{begin})),0) ns from sched s join thread t using(utid) left join process p using(upid) where s.dur>0 and s.ts<{last} and s.ts+s.dur>{begin} and {sql}")[0]['ns']
    print(' ',group,round(x/1e9,4))
