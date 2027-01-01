"""Cross-check saved, numeric-only results, independent of ZIP retention."""
import json
from pathlib import Path
assert __debug__
rows={k:json.loads(Path(k+'.json').read_text()) for k in ('10','11','20','21')}
assert sum(q['count'] for q in rows.values())==188
assert len({q['sha256'] for q in rows.values()})==4
for key,r in rows.items():
    assert key==str(r['cpus'])+str(int(r['trace']))
    assert not r['timed_out'] and r['guest_elapsed_ms']>=10000
    assert r['guest_idle_cpu_ms']==0
    assert r['trace_idle_cpu_ns']==(0 if r['trace'] else None)
    if r['cpus']==2:
        assert r['passed'] is True and r['cases']==11 and r['phase']=='passed'
        assert all(c[1:5]==['success',True,True,48000] for c in r['encoders'])
        assert len(r['encoders'])==2 and len(r['decoder_windows'])==4
    else:
        assert r['decoder_windows']==[]
    print(key,r['artifact'],r['phase'])
x=rows['10']
assert x['passed'] is None and x['cases'] is None and not x['encoders']
assert x['exit_reason']==[13,13] and x['phase']=='system-invalid-start-no-terminal'
y=rows['11']
assert y['passed'] is False and y['cases']==0 and y['phase']=='aac-encoder-watchdog'
assert y['encoders'][0][:5]==['c2.android.aac.encoder','failure',False,False,0]
