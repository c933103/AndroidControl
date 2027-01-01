"""Replay the service thread's receipt-to-reply time, not new device acceptance.
Run python3 -B service.py 11.zip 21.zip. Use Actions 53129438046 artifacts 18397742955
and 18398337251 as in README.md with the sibling encoder ledger present.
Same guest timestamps and 30 matched calls. Counts in nanoseconds.

The two-vCPU guest passed despite spending 1080.038 ms in the 30 service
windows, 888.835 ms in call 7 alone. Only 95.351 ms of 1080.038 was scheduled
to the receiving service thread. 482.280 ms followed preemptions, 40.971 ms
followed state 0, 259.415 ms preceded wakes from state 2 and 202.021 ms
followed those wakes. Compare 12.337 ms, all scheduled, on the failing
one-vCPU trial. Do not add these costs to delivery waits as if both were
part of delivery. Guest scheduling is not host processing or proof of cause.

Both trace SystemInfo records identify kernel 6.6.50-android15-8-g8adecb593e9b.
At https://android.googlesource.com/kernel/common/+/8adecb593e9b745427da9d61c3cc8bc4857de209/
include/trace/events/sched.h:204 reports TASK_REPORT_MAX on preemption;
include/linux/sched.h:128 and :1667 yield (0x7f + 1) << 1 = 256.
State 2 does not identify which resource a task was waiting for.
"""
from collections import Counter,defaultdict
import sys,zipfile,itertools,json
import occupancy
assert __debug__ and len(sys.argv)==3
E=occupancy.encoder
for i,path in enumerate(sys.argv[1:]):
 d=E.run(path,i+1)
 assert json.loads(json.dumps(d))==json.loads((occupancy.parent/'observed.json').read_text())[i]
 start=d['started_ms']*10**6
 sched,wakes,tx,rx,names,processes,ids,_=E.compare.extract(zipfile.ZipFile(path).read('arm/guest-scheduler-binder.pftrace'))
 tasks=defaultdict(list); joins=defaultdict(list)
 for cpu,q in sched.items():
  for (a,p,_),(b,_,s) in itertools.pairwise(q):tasks[p].append((a-start,b-start,s,cpu))
 for q in tasks.values():q.sort()
 for k,(a,p,_,_) in tx.items():
  if k in rx:joins[(a-start,rx[k][0]-start)].append((p,rx[k][1]))
 def pieces(t,a,b):
  z=Counter()
  for x,y,s,c in tasks[t]:z['on']+=max(0,min(y,b)-max(x,a))
  for (_,x,s,c),(y,_,_,v) in itertools.pairwise(tasks[t]):
   m=max(a,x);n=min(y,b)
   if n<=m:continue
   w=[t1-start for t1 in wakes[t] if x<=t1-start<=y]
   if s==0 and not w:z['out0_wakes_0']+=n-m
   elif s==2 and len(w)==1:
    mid=min(n,max(m,w[0]));z['before_wake_'+str(s)]+=mid-m;z['after_wake']+=n-mid
   elif s==256 and not w:z['preempted']+=n-m
   else:raise AssertionError('unexpected switch-out')
  assert sum(z.values())==b-a
  return {k:v for k,v in z.items() if v}

 sums=Counter()
 calls=[]
 for row in d['ordered'][:30]:
  j,st,a,b,c=row[:5]
  (sender,t),=joins[(st,a)]
  assert joins[(b,c)]==[(t,sender)]
  assert all(l[1]<=r[0] for l,r in itertools.pairwise(tasks[t]))
  parts=pieces(t,a,b)
  sums.update(parts)
  calls.append((b-a,j,parts))
 assert sum(sums.values())==[12337000,1080038000][i]
 assert max(calls)[1]==7
 assert sums['before_wake_2']==[0,259415000][i] and sums['after_wake']==[0,202021000][i]
 assert sums['on']==[12337000,95351000][i]
 assert sums['preempted']==[0,482280000][i]
 print('vCPUs',i+1,'service_totals_ns',dict(sums),'longest_ns',max(calls))
