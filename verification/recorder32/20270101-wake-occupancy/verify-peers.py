"""Cross-check nested peer dispatches with the original receiver intervals."""
import copy,hashlib,json,sys
from pathlib import Path
assert __debug__
root=Path(__file__).resolve().parent
bound=lambda file,sha: hashlib.sha256((root/file).read_bytes()).hexdigest()==sha
assert bound('observed.json','8caf79425d8115904c800ff8b850648d872c5afcc92e7f77cddee9d2e6977e2d')
assert bound('../20270101-encoder/observed.json','a5929920ef6867dce9d54c0c8ed0cb5062ba6dcf0473119f73a96793462fdb88')
parents=json.loads((root/'observed.json').read_bytes())
bounds=json.loads((root.parent/'20270101-encoder/observed.json').read_bytes())
peer=json.loads((root/'precommand.json').read_bytes())
def check(samples,show=False):
    assert len(samples)==2
    for index,(guest,base,control) in enumerate(zip(samples,parents,bounds,strict=True)):
        assert set(guest)=={'baseline','encoder'}
        until=control['ordered'][29][4]
        windows=[r for stage in ['early','first30'] for r in base[stage]]
        assert len(windows)==78
        assert all(0<=r['from_ns']<=r['to_ns']<=until for r in windows)
        assert all(a['to_ns']<=b['from_ns'] for a,b in zip(windows,windows[1:]))
        long=[r for r in windows if r['to_ns']-r['from_ns']>=20_000_000]
        assert len(long)==[37,5][index]
        for arm,limit in [('baseline',10_000_000_000),('encoder',until)]:
            assert set(guest[arm])=={'SensorService','android.ui','system_server'}
            for name,x in guest[arm].items():
                pairs=x['pairs']
                assert all(0<=a<=b<limit for a,b in pairs)
                assert all(x[1]<y[0] for x,y in zip(pairs,pairs[1:]))
                assert 0<len(pairs)<=x['wakes']
                waits=sorted(b-a for a,b in pairs)
                assert x['p50_ns']==waits[(len(waits)-1)//2]
                assert x['p95_ns']==waits[(95*len(waits)-1)//100]
                assert x['over20ms']==sum(t>=20_000_000 for t in waits)
                if arm=='baseline':
                    if name=='SensorService':assert len(pairs)==149 and x['wakes']==150
                    continue
                nested=[(i,b-a) for i,r in enumerate(long) for a,b in pairs if r['from_ns']<a<=b<r['to_ns']]
                summary=(len(nested),len({i for i,t in nested}),sum(t<=1000000 for i,t in nested),max(t for i,t in nested))
                if name=='SensorService':assert summary==[(30,25,30,241000),(2,2,2,520000)][index]
                if show:print('vCPUs',index+1,'long waits',len(long),name,'nested/distinct/<=1ms/max_ns',summary)
        if index==0:
            hit,=[r for r in base['early'] if r['ordinal']==3 and r['reply']]
            assert (hit['ordinal'],hit['reply'],hit['from_ns'],hit['to_ns'])==(3,True,436370000,576442000)
            assert [478122000,478309000] in guest['encoder']['SensorService']['pairs']
check(peer,True)
for variant in range(7):
    data=copy.deepcopy(peer)
    x=data[0]['encoder']['SensorService']
    if variant==0:x['pairs'][0][0]=-1
    if variant==1:x['pairs'][0][0]=x['pairs'][0][1]+1
    if variant==2:x['p95_ns']+=1
    if variant==3:x['pairs'].reverse()
    if variant==4:x['over20ms']+=1
    if variant==5:data.reverse()
    if variant==6:data[1]['baseline']['SensorService']['wakes']=149
    try:check(data)
    except AssertionError:pass
    else:raise AssertionError(variant)
print('Seven peer receipt mutations rejected')
