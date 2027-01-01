"""Check archived hop receipts without requiring trace tools, account access or the original ZIPs."""
import json
from pathlib import Path
assert __debug__
one,two=json.loads(Path('results.json').read_bytes())
assert (one['cpus'],two['cpus'])==(1,2)
assert one['encoder']==two['encoder']
assert one['encoder']==dict(inputEos=True,outputEos=True,mediaPackets=46,encodedBytes=3928,queuedFrames=48000,outcome='success')
assert one['atoms']['mdat']==two['atoms']['mdat']==[3926,'bd785b7e097d98ed39aca07d1b8e7a7f27e9c7a54553380782bdda961b9b11af']
assert one['atoms']['moov']!=two['atoms']['moov']
for d in (one,two):
 a=d['decoder'];p=d['ms']['type_query'];q=d['binder']
 assert a['query']-a['media_type']==p['wall'] and a['created']-a['allocateMs']==a['allocateToCreatedMs']
 assert abs(sum(p[k] for k in ('loop','preempted','waking','beforeWake','noWake','unclassified'))-p['wall'])<.001
 assert p['all']==p['wall']*d['cpus']
 hops=q['orderedHopsNs']
 assert len(hops)==q['outbound']==45 and q['uniquelyPaired']==44 and q['unmatched']==1
 for i,row in enumerate(hops):
  assert len(row)==(4 if i<44 else 2)
  assert row==sorted(row) and row[0]>=0
  assert row[-1]<=(hops[i+1][0] if i<44 else p['wall']*1000000)
 delta=lambda a,b:round(sum(x[b]-x[a] for x in hops[:-1])/1000000,4)
 assert [delta(0,1),delta(1,2),delta(2,3),delta(0,3)]==q['candidateRoundTripSumsMs']
 assert round(sum(x[1]-x[0] for x in hops)/1000000,4)==q['allRequestToReceiveMs']
 print(d['cpus'],'vCPU; type to query',p['wall'],'ms; first 44 request/receipt to response/receipt runs',q['candidateRoundTripSumsMs'])
assert one['decoder']['query']-one['decoder']['watchdog']==21
assert not one['passed'] and not one['decoder']['configureReturned'] and one['decoder']['queuedInputs']==0
assert two['passed'] and two['decoder']['queuedInputs']==46
print("Same AAC payload. First decoder initialization failed in the 1-CPU sample only.")
