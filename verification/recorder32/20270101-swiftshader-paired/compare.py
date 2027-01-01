"""Replay only numeric Linux scheduler and IPC measurements on the two pinned synthetic guest captures.
Offline Python 3.10+. Arguments: the 1-CPU and 2-CPU artifact ZIPs, in that order.
"""
from collections import Counter,defaultdict
import sys,json,zipfile,hashlib,itertools
assert __debug__
NS=1_000_000
expected=['d835cfddf78f261b02a62af304ae2aecbcdb0d068d2274aabdda80907a18a6b3','6dbb3db817ea08044fc2c0dde3a6faf6a6ce2997ec1be27238464abf314b989a']
def var(buf,i):
 v=0
 for shift in range(0,70,7):
  b=buf[i];i+=1;v|=(b&127)<<shift
  if b<128:return v,i
 raise ValueError('oversized varint')
def fields(b):
 i=0
 while i<len(b):
  tag,i=var(b,i);f,w=divmod(tag,8)
  if w==0:v,i=var(b,i)
  else:
   if w==2:n,i=var(b,i)
   else:n={1:8,5:4}[w]
   v=b[i:i+n];i+=n;assert i<=len(b)
  yield f,v
def packed(b):
 i=0
 while i<len(b):
  v,i=var(b,i);yield v
def extract(raw):
 sched=defaultdict(list);wakes=defaultdict(list);tx={};rx={};stats=Counter()
 names=defaultdict(Counter);procs=defaultdict(set);ids=defaultdict(set)
 for tag,packet in fields(raw):
  assert tag==1
  for tag,b in fields(packet):
   if tag==50:raise ValueError('compressed packets')
   if tag==2:
    for k,p in fields(b):
     if k==1:
      pid=dict(fields(p))[1]
      procs[pid].add(next((x.decode(errors='replace') for i,x in fields(p) if i==3),'?'))
      ids[pid].add(pid)
     if k==2:
      t=dict(fields(p));ids[t[1]].add(t[3])
   if tag!=1:continue
   d=list(fields(b));rec=dict(d);cpu=rec[1];stats['bundles']+=1
   assert not rec.get(3,0) and not rec.get(5,0) and 8 not in rec
   for f,v in d:
    if f==4:
     groups=defaultdict(list)
     for k,m in fields(v):
      if k==5:groups[5].append(m.decode(errors='replace'))
      else:groups[k].extend(packed(m))
     for t,pid,st,idx in zip(itertools.accumulate(groups[1]),groups[3],groups[2],groups[6],strict=True):
      sched[cpu].append((t,pid,st))
      names[pid][groups[5][idx]]+=1
     for t,pid in zip(itertools.accumulate(groups[7]),groups[8],strict=True):wakes[pid].append(t)
    if f==2:
     ev=dict(fields(v));assert 4 not in ev and 20 not in ev
     if 50 in ev:
      a=dict(fields(ev[50]));assert a[1] not in tx
      tx[a[1]]=(ev[1],ev[2],a[3],a.get(5,0))
     if 51 in ev:
      key=dict(fields(ev[51]))[1];assert key not in rx
      rx[key]=(ev[1],ev[2])
 for s in sched.values():assert all(a[0]<=b[0] for a,b in itertools.pairwise(s))
 stats.update(switches=sum(map(len,sched.values())),wakes=sum(map(len,wakes.values())),transactions=len(tx),receives=len(rx))
 return sched,wakes,tx,rx,names,procs,ids,stats

def analyze(n,path):
 from pathlib import Path
 assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==expected[n-1]
 z=zipfile.ZipFile(path);assert not z.testzip()
 read=lambda s:json.loads(z.read('arm/'+s+'.json'))
 proof=read('guest-scheduler-binder');report=read('report');meta=read('allocation-phases')
 assert proof['trace_started'] and proof['trace_stop_verified'] and not proof['errors'] and proof['pull_verified']
 assert proof['original_exit']==2-n and report['passed']==(n==2) and report['pid']==meta['pid']
 apk=read('apk-identity')
 assert [apk[q]['sha256'] for q in ['app','test']]==['35e3d941e3d557a82e06a577b595953bbf82cad33e4707a07de7db4315a1e86b','95ab7bcc98d77df39106fed0bca6863e98698b3fe562c5750196c24b0cc68485']
 assert z.read('arm/guest-cpu-topology.txt').decode().strip().splitlines()==[('0' if n==1 else '0-1')]*3
 assert b'SwiftShader' in z.read('arm/guest-renderer.txt')
 assert len(report['cases'])==(0 if n==1 else 11)
 rec=meta['windows'][0];assert rec['codec']=='c2.android.aac.decoder'
 assert report['encoderObservations'][0]['codec'].split('/')[0]=='c2.android.aac.encoder'
 raw=z.read('arm/guest-scheduler-binder.pftrace')
 assert proof['trace_bytes']==len(raw) and proof['trace_sha256']==hashlib.sha256(raw).hexdigest()
 assert proof['precommand_idle_qualified'] and proof['idle_gate_matches_terminal_identity']
 sched,wakes,tx,rx,names,procs,ids,stats=extract(raw)
 assert set(sched)==set(range(n))
 tid=rec['allocationTid'];uid=report['pid']
 t0=rec['media_type']*NS;t1=rec['query']*NS
 assert rec['allocateMs']<rec['created']<=rec['media_type']<rec['query']
 assert names[tid].most_common()[0][0]=='MediaCodec_loop' and ids[tid]=={uid}
 svc,=[p for p,q in procs.items() if q=={'media.swcodec'}]
 windows={'baseline':(proof['precommand_guest_start_ns'],proof['precommand_guest_end_ns']),
   'alloc_create':(rec['allocateMs']*NS,rec['created']*NS),
   'created_type':(rec['created']*NS,t0),'type_query':(t0,t1)}
 def measure(pair):
  a,b=pair;total=Counter();span=[];timeline=[]
  assert set(sched)==set(range(n)) and a<b
  for cpu,s in sched.items():
   assert s[0][0]<=a and s[-1][0]>=b
   for (ts,p,_),(e,_,state) in itertools.pairwise(s):
    dur=max(0,min(e,b)-max(ts,a))
    if dur:
     total['all']+=dur
     if p==0:total['idle']+=dur
     if ids[p]=={uid}:total['app']+=dur
     if ids[p]=={svc}:total['service']+=dur
     if p==tid:total['loop']+=dur
    if p==tid:timeline.append((ts,e,state))
  assert total['all']==n*(b-a)
  # prev_state=0: runnable deschedule; otherwise use last observed waking to next switch.
  for (ts,e,state),(run,_,_) in itertools.pairwise(sorted(timeline)):
   if run<=a or e>=b:continue
   assert run>=e
   if not state:total['preempted']+=max(0,min(b,run)-max(e,a))
   else:
    ws=[v for v in wakes[tid] if e<=v<=run]
    if ws:
     v=max(ws)
     total['waking']+=max(0,min(b,run)-max(v,a))
     total['beforeWake']+=max(0,min(b,v)-max(e,a))
    else: total['noWake']+=max(0,min(b,run)-max(e,a))
  total['wall']=b-a
  total['unclassified']=(b-a)-sum(total[k] for k in ('loop','preempted','waking','beforeWake','noWake'))
  assert total['unclassified']>=0
  return {k:round(total[k]/NS,4) for k in ('wall','all','idle','app','service','loop','preempted','waking','beforeWake','noWake','unclassified')}
 phases={k:measure(win) for k,win in windows.items()}
 pairs=[]
 for key,(t,s,p,r) in tx.items():
  if not(t0<=t<t1 and s==tid and p==svc and r==0):continue
  assert key in rx
  tr,receiver=rx[key];assert tr>=t
  pairs.append((t,tr,receiver))
 pairs.sort()
 # Only count unambiguous non-overlapping intervals between a request,
 # receipt on binder thread, that thread's reply, and receipt on the caller.
 legs=[]; unmatched=0; evidence=[]
 for i,(t,tr,receiver) in enumerate(pairs):
  end=pairs[i+1][0] if i+1<len(pairs) else t1
  replies=[(ts,rx[k][0]) for k,(ts,q,p,r) in tx.items() if tr<=ts<end and r==1 and q==receiver and p==uid and k in rx and rx[k][1]==tid and ts<=rx[k][0]<=end]
  evidence.append([t-t0,tr-t0,*([v-t0 for v in replies[0]] if len(replies)==1 else [])])
  if len(replies)!=1:
   unmatched+=1;continue
  ret,recv=replies[0]
  legs.append([tr-t,ret-tr,recv-ret,recv-t])
 assert sum(u[-1] for u in legs)<=t1-t0
 ipcs={'orderedHopsNs':evidence,'outbound':len(pairs),'uniquelyPaired':len(legs),'unmatched':unmatched,
   'allRequestToReceiveMs':round(sum(r-s for s,r,_ in pairs)/NS,4),
   'candidateRoundTripSumsMs':[round(sum(l)/NS,4) for l in zip(*legs)],
   'largestObservedRequestToReceiveMs':round(max(r-s for s,r,_ in pairs)/NS,4)}
 m=z.read('arm/aac-1.m4a');a=0;atoms={}
 while a<len(m):
  size=int.from_bytes(m[a:a+4],'big');name=m[a+4:a+8].decode('ascii');prefix=8
  if size==1:size=int.from_bytes(m[a+8:a+16],'big');prefix=16
  assert name not in atoms and size>=prefix and a+size<=len(m)
  atoms[name]=[size-prefix,hashlib.sha256(m[a+prefix:a+size]).hexdigest()];a+=size
 enc=report['encoderObservations'][0]
 assert enc['outputEos'] and enc['inputEos'] and enc['outcome']=='success'
 if n==1:
  assert rec['watchdog']<rec['query'] and rec['queuedInputs']==0 and not rec['configureReturned']
  assert 'Released state' in report['failure'] and report['decoderFailure']['loop']['status']=='not-started'
 else:assert rec['configureReturned'] and rec['startReturned'] and rec['queuedInputs']>0
 return {'cpus':n,'passed':report['passed'],'trace':stats,'sha256':expected[n-1],
   'encoder':{k:enc[k] for k in ('inputEos','outputEos','mediaPackets','encodedBytes','queuedFrames','outcome')},
   'atoms':atoms,'thread':tid,'decoder':{k:v for k,v in rec.items() if k!='callerScheduler'},'ms':phases,'binder':ipcs}
if __name__=='__main__':
 assert len(sys.argv)==3, 'Expected 1cpu.zip then 2cpu.zip'
 a,b=[analyze(i,p) for i,p in enumerate(sys.argv[1:],1)]
 assert a['encoder']==b['encoder'] and a['atoms']['mdat']==b['atoms']['mdat']
 print(json.dumps([a,b],indent=2,sort_keys=True))
