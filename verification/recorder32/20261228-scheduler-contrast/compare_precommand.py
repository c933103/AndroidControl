"""Replay the four traced arms from AndroidControl workflow 52240365848.
Unpack original GitHub artifact ZIPs into ROOT/<artifact ID>/ and pass
the official Perfetto v60 executable and ROOT.  No target-app changes.
"""
import argparse, pathlib,json,csv,io,subprocess,hashlib
p=argparse.ArgumentParser()
p.add_argument('--tp',required=True)
p.add_argument('--root',type=pathlib.Path,required=True)
p.add_argument('--out',type=pathlib.Path,required=True)
args=p.parse_args()
def q(t,s):return list(csv.DictReader(io.StringIO(subprocess.check_output([args.tp,'query','--no-agent','--format','csv',str(t),s],stderr=subprocess.DEVNULL,text=True))))
out=[]
for id,name,n in [('18028078670','HVF1',1),('18027648243','HVF2',2),('18027532644','KVM1',1),('18028282050','KVM2',2)]:
 p=args.root/id/'arm'; t=p/'guest-scheduler-binder.pftrace'; r=json.loads((p/'guest-scheduler-binder.json').read_text()); report=json.loads((p/'report.json').read_text())
 assert hashlib.sha256(t.read_bytes()).hexdigest()==r['trace_sha256']
 bounds=q(t,'select * from trace_bounds')[0]; stats=q(t,"select name,severity,value from stats where value>0 and severity!='info'")
 tid=q(t,f"select t.tid from thread t join process p using(upid) where p.pid={report['pid']} and t.name='Instrumentation'")
 assert len(tid)==1; tid=int(tid[0]['tid'])
 def first(ev):return next((i['elapsedMs']*1000000 for i in report['lifecycle'] if i['event']==ev and 'audio/mp4a-latm' in i['details']),None)
 windows=[('precommand',r['precommand_guest_start_ns'],r['precommand_guest_end_ns']),('create',first('encoder-create-request'),first('encoder-created')),('configure',first('encoder-configure-request'), first('encoder-configured') or first('encoder-failure-progress')),('encode',first('encoder-started'),first('encoder-output'))]
 for phase,a,b in windows:
  if a is None or b is None:continue
  assert int(bounds['start_ts'])<=a<b<=int(bounds['end_ts']),(name,phase,bounds,a,b)
  x=f'(min(s.ts+s.dur,{b})-max(s.ts,{a}))';c=f's.ts<{b} AND s.ts+s.dur>{a} AND s.dur>0'
  cpu=q(t,f"select s.cpu,round(sum({x})/1e6,3) covered_ms, round(sum(case when t.tid=0 then {x} else 0 end)/1e6,3) idle_ms from sched s join thread t using(utid) where {c} group by s.cpu")
  top=q(t,f"select coalesce(p.name,t.name,'unknown') process,round(sum({x})/1e6,3) ms from sched s join thread t using(utid) left join process p using(upid) where {c} and t.tid!=0 group by 1 order by ms desc limit 15")
  def tf():return q(t,f"select s.state,round(sum({x})/1e6,3) ms from thread_state s join thread t using(utid) where t.tid={tid} and {c} group by 1 order by ms desc")
  def binder():return q(t,f"select s.name,round(sum({x})/1e6,3) overlap_ms,count(*) n from slice s join thread_track tt on s.track_id=tt.id join thread t using(utid) where t.tid={tid} and s.name like 'binder%' and {c} group by 1")
  out.append(dict(arm=name,artifact=id,phase=phase,window_ms=(b-a)/1e6,bounds=bounds,cpu=cpu,top=top,caller_tid=tid,caller_states=tf() if phase!='precommand' else [],binder=binder() if phase!='precommand' else [],stats=stats))
args.out.write_text(json.dumps(out,indent=2)+'\n')
