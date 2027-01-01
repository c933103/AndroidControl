"""Audit saved numeric observations without the raw CI archive."""
import collections,copy,itertools,json
from pathlib import Path
assert __debug__

def check(pair):
    first,second=pair
    assert first['request_types']==second['request_types']
    assert [m['vcpus'] for m in pair]==[1,2]
    gap=first['gap']
    assert gap['after']==30 and gap['other_loop_tx']==0
    wd=first['watchdog_offset_ns']
    assert gap['start_ns']==first['ordered'][29][4] and gap['end_ns']==first['ordered'][30][1]
    assert gap['start_ns']+10**6<wd<gap['end_ns']-10**6
    assert any(u<wd+10**6 and v>wd for u,v in gap['watchdog_intervals'])
    assert all(v<=wd or u>wd+10**6 for u,v in gap['loop_intervals'])
    assert len(gap['loop_waking_ns'])==1
    wake,=gap['loop_waking_ns']
    assert wd+10**6<wake<gap['loop_intervals'][-1][0]
    assert gap['loop_intervals'][-1][0]-wake==90753000
    for n,m in enumerate(pair,1):
        same=json.loads((Path('../20270101-idle-contrast')/(str(n)+'1.json')).read_text())
        assert m['sha256']==same['sha256'] and m['pre_idle_ns']==same['trace_idle_cpu_ns']==0
        assert m['passed']==same['passed']==(n==2) and m['cases']==same['cases']
        window=m['window_ns']
        assert window==(m['finished_ms']-m['started_ms'])*10**6
        assert sum(m['on_core_ns'].values())==window*n
        rows=m['ordered']
        assert len(rows)==m['service_requests']==len(m['request_types'])==47
        assert [x[0] for x in rows]==list(range(1,48))
        for row in rows:
            assert 0<=row[1]<=row[2]<=row[3]<=row[4]<=window
            for start,j in ((1,5),(3,8)):
                assert min(row[j:j+2])>=0 and sum(row[j:j+2])<=row[start+1]-row[start]
                assert (row[j+2]=='one_wake' or row[j]==0)
        assert all(l[4]<=r[1] for l,r in itertools.pairwise(rows))
        for field,start,j in [('outgoing',1,5),('returning',3,8)]:
            data=m[field]
            assert data['count']==47
            assert collections.Counter(x[j+2] for x in rows)==data['match']
            assert sum(x[start+1]-x[start] for x in rows)==data['span_ns']
            assert sum(x[j] for x in rows)==data['wake_to_switch_ns']
    a,b=[q['early'] for q in pair]
    assert a['targets']==b['targets'] and a['request_types']==b['request_types']
    assert a['targets'].count('H')==10 and a['targets'].count('G')==13
    matched=[(i,j) for i in range(23) for j in [5,8] if a['ordered'][i][j+2]==b['ordered'][i][j+2]=='one_wake']
    assert len(matched)==28
    for i,entry in enumerate(pair):
        prefix=entry['early'];rows=prefix['ordered']
        assert len(rows)==prefix['service_requests']==len(prefix['request_types'])==len(prefix['targets'])==23
        assert all(0<=r[1]<=r[2]<=r[3]<=r[4]<=entry['ordered'][0][1] for r in rows)
        assert all(l[4]<=r[1] for l,r in itertools.pairwise(rows))
        assert all(0<=r[5]<=r[2]-r[1] and 0<=r[8]<=r[4]-r[3] for r in rows)
        dur=[sum(r[4]-r[1] for r,t in zip(rows,prefix['targets']) if t==dest) for dest in 'HG']
        assert dur==[[1000748000,404836000],[179749000,55418000]][i]
        subset=sum(rows[j][k] for j,k in matched)
        assert subset==[835487000,74161000][i]
        assert sum(r[3]-r[2] for r in rows)==[5548000,4098000][i]
        for k,side in ((1,'outgoing'),(3,'returning')):
            assert sum(r[k+1]-r[k] for r in rows)==prefix[side]['span_ns']
    results=[]
    for limit in [gap['after'],47]:
        common=[(i,j) for i in range(limit) for j in (5,8)
                if all(m['ordered'][i][j+2]=='one_wake' for m in pair)]
        for m in pair:
            rows=m['ordered'][:limit]
            first_send=rows[0][1]
            transport=sum(x[2]-x[1]+x[4]-x[3] for x in rows)
            service=sum(x[3]-x[2] for x in rows)
            intervals=sum(y[1]-x[4] for x,y in itertools.pairwise(rows))
            elapsed=first_send+transport+service+intervals
            assert elapsed==rows[-1][4]
            matched=sum(rows[i][j] for i,j in common)
            results.append([m['vcpus'],limit,len(common),first_send,transport,service,intervals,elapsed,matched])
    assert [v[2] for v in results]==[50,50,81,81]
    assert [v[-1] for v in results]==[1358101000,212183000,1959572000,398613000]
    return results

if __name__=='__main__':
    pair=json.loads(Path('observed.json').read_text())
    print('vCPU requests common_legs before_first_ms transit_ms inside_service_ms gaps_ms to_last_receipt_ms matched_wait_ms')
    for row in check(pair):
        print(*row[:3],*(f'{v/1e6:.3f}' for v in row[3:]))
    for section,k in [('request_types',3),('ordered',4),('ordered',1),('early','targets'),('gap','start_ns'),('gap','loop_waking_ns'),('on_core_ns','codec_loop'),('outgoing','span_ns')]:
        bad=copy.deepcopy(pair)
        if section=='request_types':bad[0][section][k][0]+=1
        elif section=='ordered':bad[0][section][k][k]=-1
        else:bad[0][section][k]=[] if k=='loop_waking_ns' else 0
        try:check(bad)
        except AssertionError:continue
        raise AssertionError(f'undetected change: {section}/{k}')
    print('8 negative controls passed.')
