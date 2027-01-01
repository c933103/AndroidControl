"""Verify the compact event summary against both earlier ledgers. Python 3.10+."""
import json,copy
from pathlib import Path
assert __debug__
read=lambda n:json.loads(Path(n+'.json').read_bytes())
parent=read('observed')
peer=read('precommand')
result=read('priorities')

def check(data):
    assert len(data)==2
    for i,(z,r,p) in enumerate(zip(data,parent,peer,strict=True)):
        groups=z['directions']
        assert set(groups)==set(r)|set(p['encoder'])
        assert all(0<=x[2]<=i and 0<=x[3]<=i and x[4]>=0 for v in groups.values() for x in v)
        for g in ['early','first30']:
            assert [x[3:] for x in groups[g]]==[[x['next_cpu'],x['to_ns']-x['from_ns']] for x in r[g]]
        for g,pr in [('SensorService',89),('android.ui',118),('system_server',118)]:
            assert [x[4] for x in groups[g]]==[end-begin for begin,end in p['encoder'][g]['pairs']]
            assert all(x[:2]==[pr,pr] for x in groups[g])
        assert len(groups['early'])==28 and len(groups['first30'])==50
        assert all(x[:2]==[110,110] for x in groups['first30'])
        assert sum(x[2]!=x[3] for x in groups['first30'])==[0,4][i]
        assert sum(z['occupancy_ns'].values())==sum(x[4] for x in groups['first30'])
        assert z['occupancy_ns']['numeric_gt_110']==[1151125000,179034000][i]
        assert len(z['long'])==sum(x[4]>=20000000 for x in groups['first30'])==[26,5][i]
        assert all(0<t['under_1ms']<=t['larger_numeric'] and not t.get('same_numeric') for t in z['long'])
        assert sum(t['under_1ms'] for t in z['long'])==[273,31][i]
    assert [x[:2] for x in data[0]['directions']['early']]==[x[:2] for x in data[1]['directions']['early']]
check(result)
for i in range(7):
    d=copy.deepcopy(result)
    if i==0:d[0]['directions']['early'].pop()
    if i==1:d[0]['directions']['first30'][0][0]=89
    if i==2:d[1]['occupancy_ns']['numeric_gt_110']+=1
    if i==3:d[1]['long'].pop()
    if i==4:d[0]['long'][0]['under_1ms']=0
    if i==5:d[0]['directions']['SensorService'][0][1]=110
    if i==6:d[0]['directions']['android.ui'][0][2]=1
    try:check(d)
    except AssertionError:pass
    else:raise AssertionError(i)
print('78 matched directions per guest. 26 versus 5 long software-codec waits. Seven rejection controls passed.')
