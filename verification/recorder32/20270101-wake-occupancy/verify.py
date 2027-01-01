"""Check the archived numeric ledger; no trace or extra dependencies required."""
from pathlib import Path
from collections import Counter
import json,copy
assert __debug__
src=Path(__file__).resolve().parent
obs=json.loads((src.parent/'20270101-encoder'/'observed.json').read_bytes())
rows=json.loads((src/'observed.json').read_bytes())
def verify(rows):
 assert len(rows)==2
 for ix,guest in enumerate(rows):
  assert set(guest)=={'early','first30'}
  for name,m in [('early',23),('first30',30)]:
   orig=[x['early' if name=='early' else 'ordered'] for x in obs]
   if name=='early':orig=[x['ordered'] for x in orig]
   expected=[(j+1,bool(k)) for j in range(m) for k in range(2)
             if all(t[j][7+3*k]=='one_wake' for t in orig)]
   assert len(expected)==(28 if name=='early' else 50)
   assert [(x['ordinal'],x['reply']) for x in guest[name]]==expected
   for row in guest[name]:
    line=orig[ix][row['ordinal']-1]
    leg=int(row['reply']);start,end=line[1+2*leg:3+2*leg]
    dur=row['to_ns']-row['from_ns']
    assert start<=row['from_ns']<=row['to_ns']<=end and dur==line[5+3*leg]
    assert 0<=row['next_cpu']<=ix
    for key,count in [('receiver_cpu_ns',1),('other_cpu_ns',ix)]:
     assert all(type(t)==int and t>0 for t in row[key].values())
     assert sum(row[key].values())==count*dur
  allrows=guest['early']+guest['first30']
  assert all(a['to_ns']<=b['from_ns'] for a,b in zip(allrows,allrows[1:]))
  total=sum((Counter(t['receiver_cpu_ns']) for t in allrows),Counter())
  assert sum(total.values())==[2193588000,286344000][ix]
  assert total['idle']==0
def replay():
 verify(rows)
 for index in range(7):
  bad=copy.deepcopy(rows)
  w=bad[0]['first30']
  if index==0:w.pop()
  if index==1:w[0]['reply']=not w[0]['reply']
  if index==2:w[0]['receiver_cpu_ns']['idle']=1
  if index==3:w[0]['next_cpu']=1
  if index==4:w[0]['from_ns']-=1
  if index==5:w[0],w[1]=w[1],w[0]
  if index==6:bad[1]['first30'][0]['other_cpu_ns'].clear()
  try:verify(bad)
  except AssertionError:continue
  raise AssertionError(index)
 print('Both ledgers reconcile with the parent; 7 rejection controls passed.')
 for i,x in enumerate(rows):
  for name in ['early','first30']:
   totals=sum((Counter(t['receiver_cpu_ns']) for t in x[name]),Counter())
   print(i+1,name,len(x[name]),sum(totals.values()),dict(sorted(totals.items())))
if __name__=='__main__':replay()
