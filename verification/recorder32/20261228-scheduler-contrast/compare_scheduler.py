import argparse,json,pathlib,subprocess,csv,io,hashlib
parser=argparse.ArgumentParser(description='Analyze matched synthetic recorder traces using official Perfetto trace_processor v60.0')
parser.add_argument('--tp',type=pathlib.Path,required=True)
parser.add_argument('--hvf',type=pathlib.Path,required=True,help='unpacked HVF run 52213925584')
parser.add_argument('--kvm1',type=pathlib.Path,required=True,help='arm dir from artifact 18023736260')
parser.add_argument('--kvm2',type=pathlib.Path,required=True,help='arm dir from artifact 18023297638')
parser.add_argument('--out',type=pathlib.Path,required=True)
args=parser.parse_args()
root=args.out
root.mkdir(parents=True,exist_ok=True)
paths={
'hvf1-config-fail':args.hvf/'arm-1-traced-quiet-1cpu',
'hvf2-last-opus-fail':args.hvf/'arm-3-traced-quiet-2cpu',
'hvf1-aac-timeout':args.hvf/'arm-4-repeat-traced-quiet-1cpu',
'kvm1-pass':args.kvm1,
'kvm2-pass':args.kvm2}
def query(t,sql):
 p=subprocess.run([str(args.tp.resolve()),'query','--no-agent','--format','csv',str(t),sql],capture_output=True,text=True,check=True)
 return list(csv.DictReader(io.StringIO(p.stdout)))
def first(r,ev,match='audio/mp4a-latm'):
 return next((x['elapsedMs'] for x in r['lifecycle'] if x['event']==ev and match in x.get('details','')),None)
def hashfile(p):return hashlib.sha256(p.read_bytes()).hexdigest()
out=[]
for name,p in paths.items():
 trace=p/'guest-scheduler-binder.pftrace';r=json.loads((p/'report.json').read_text());bound=query(trace,'select start_ts,end_ts from trace_bounds')[0];start,end=int(bound['start_ts']),int(bound['end_ts'])
 receipt=json.loads((p/'guest-scheduler-binder.json').read_text());assert hashfile(trace)==receipt['trace_sha256']
 stats=query(trace,"SELECT name,severity,value FROM stats WHERE value>0 AND severity!='info'")
 # Use observed instrumentation TID or uniquely named thread in the app process.
 tid=r['encoderObservations'][0].get('callerScheduler',{}).get('callerTid')
 if tid is None:
  threads=query(trace,f"SELECT t.tid,t.name FROM thread t JOIN process p USING(upid) WHERE p.pid={r['pid']} AND t.name='Instrumentation'")
  assert len(threads)==1;tid=int(threads[0]['tid'])
 win=[('aac_config',first(r,'encoder-configure-request'),first(r,'encoder-configured') or first(r,'encoder-failure-progress')),('aac_encode',first(r,'encoder-started'),first(r,'encoder-output') or first(r,'encoder-failure-progress')),('opus2_decode',first(r,'decoder-started','opus-2.ogg'),first(r,'decoder-stop-request','opus-2.ogg'))]
 # Second Opus roundtrip gives the original caller's exact millisecond
 # loop markers rather than broad MediaCodec lifecycle bounds.
 d=r.get('decoderFailure') or next((c.get('decodeObservations') for c in r['cases'] if c.get('case')=='opus-roundtrip-2'),None)
 if d and d.get('timelineMs'):
  t=d['timelineMs'];win.append(('opus2_exact_loop',t['loopStart'],t['timeout'] if t['timeout']>=0 else t['lastProgress']))
 for n,s,e in win:
  if s is None or e is None:continue
  a,b=s*1000000,e*1000000
  if a<start or b>end:out.append(dict(arm=name,window=n,traceCovered=False,start=a,end=b,bounds=bound));continue
  cond=f'ts<{b} AND ts+dur>{a} AND dur>0'
  clipped=f'(min(ts+dur,{b})-max(ts,{a}))'
  state=query(trace,f"SELECT state, sum({clipped})/1e6 AS ms, count(*) n FROM thread_state JOIN thread USING(utid) WHERE tid={tid} AND {cond} GROUP BY state ORDER BY ms DESC")
  occupation=query(trace,f"SELECT coalesce(p.name,t.name,'unknown') process,round(sum({clipped})/1e6,3) AS ms,count(*) n FROM sched JOIN thread t USING(utid) LEFT JOIN process p USING(upid) WHERE {cond} GROUP BY process ORDER BY ms DESC")
  binder=query(trace,f"SELECT s.name, count(*) n, sum(min(s.ts+s.dur,{b})-max(s.ts,{a}))/1e6 AS overlap_ms, max(s.dur)/1e6 AS max_ms FROM slice s JOIN thread_track tt ON s.track_id=tt.id JOIN thread t USING(utid) WHERE t.tid={tid} AND s.name LIKE 'binder%' AND s.ts<{b} AND s.ts+s.dur>{a} AND s.dur>0 GROUP BY s.name")
  service=query(trace,f"SELECT t.tid,t.name,state,sum({clipped})/1e6 AS ms FROM thread_state JOIN thread t USING(utid) JOIN process p USING(upid) WHERE p.name='media.swcodec' AND {cond} AND state IN ('Running','R','R+') GROUP BY t.utid,state ORDER BY ms DESC")
  out.append(dict(arm=name,window=n,pid=r['pid'],callerTid=tid,traceCovered=True,trace_sha256=hashfile(trace),windowMs=e-s,states=state,topCpu=occupation,binder=binder,codecService=service,stats=stats))
(root/'scheduler-comparison.json').write_text(json.dumps(out,indent=2)+'\n')
for x in out:
 print(x['arm'],x['window'],x.get('windowMs'),x.get('callerTid'),x.get('states'),x.get('binder'), x.get('topCpu',[])[:6], 'stats',x.get('stats'))
