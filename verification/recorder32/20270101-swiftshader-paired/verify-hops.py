"""Verify both endpoint intervals against already published raw Binder timing rows."""
import hashlib,json
from pathlib import Path
from collections import Counter
assert __debug__
root=Path(__file__).parent
raw=(root/'results.json').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='de4e85a1c595b5e9b43df1b1909b091553d0d97b25b57dab66a5469e45f7e48c'
original=json.loads(raw)
both=[]
for n,prev in enumerate(original,1):
    d=json.loads((root/f'hops-{n}.json').read_bytes())
    assert d['sha256']==prev['sha256'] and d['vcpus']==prev['cpus']==n
    assert d['passed']==prev['passed'] and d['trace_idle_cpu_ns']==round(prev['ms']['baseline']['idle']*1e6)
    q=d['first_decoder']
    assert q['requests']==45 and q['unpaired']==[45]
    assert q['request_types']==[[5,16]]*43+[[4,16],[3,16]]
    assert q['window_ns']==prev['ms']['type_query']['wall']*1e6
    rows=q['ordered']
    assert len(rows)==44
    for i,row in enumerate(rows,1):
        assert row[0]==i and row[1:5]==prev['binder']['orderedHopsNs'][i-1]
        assert row[1:5]==sorted(row[1:5]) and row[1]>=0 and row[4]<=q['window_ns']
        if i>1:assert row[1]>=rows[i-2][4]
        for j,k in [(5,1),(8,3)]:
            assert 0<=row[j]+row[j+1]<=row[k+1]-row[k]
            assert row[j]>=0 and row[j+1]>=0 and not (row[j] and row[j+1])
            assert row[j]==0 or row[j+2]=='one_wake'
            assert row[j+1]==0 or row[j+2]=='runnable_prev_state_zero'
    for name,j,k in [('outgoing',5,1),('returning',8,3)]:
        expected=dict(count=44,match=Counter(r[j+2] for r in rows),
                      span_ns=sum(r[k+1]-r[k] for r in rows),
                      wake_to_switch_ns=sum(r[j] for r in rows),
                      runnable_return_ns=sum(r[j+1] for r in rows))
        assert q[name]==expected
    both.append(rows)
delta=0
for j,count in [(5,38),(8,39)]:
    same=[(a,b) for a,b in zip(*both,strict=True) if a[j+2]==b[j+2]=='one_wake']
    assert len(same)==count
    slow,fast=[sum(pair[s][j] for pair in same) for s in range(2)]
    print(count,'matched deliveries:',slow/1e6,fast/1e6,'ms')
    delta+=slow-fast
assert delta==1257302000
assert [r[-1][5] for r in both]==[100409000,108000]
print('Matched wake-to-switch difference:',delta/1e6,'ms across 77 of 88 legs')
