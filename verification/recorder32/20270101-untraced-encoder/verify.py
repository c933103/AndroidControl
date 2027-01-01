import json
from pathlib import Path
assert __debug__
a,b=[json.loads(Path(k+'.json').read_text()) for k in ('10','11')]
assert a['setup']=={'stage':'installed-rev9','seconds':39.993} and b['setup'] is None
assert a['trace'] is False and b['trace'] is True
for r,dt in zip((a,b),(71,935)):
    t=r['relative_to_allocate_ms']
    assert t['allocate']==0<t['component']<t['type']<t['watchdog']<t['queryLog']<t['released']
    assert t['queryLog']-t['watchdog']==dt
    assert r['exit_codes']==[10,21] and r['checks']==r['encoder_queued_frames']==0
    assert r['pre_sample_idle_ms']==r['precommand_idle_ns']==0
    assert r['entries']==48 and not r['host_timeout']
table=[line.split() for line in Path('result.txt').read_text().splitlines()]
assert len(table)==len(set(x[0] for x in table))==5
assert {int(i) for i,old,new,k in table if old!=new}=={a['artifact'],b['artifact']}
assert all((old=='terminal-pass')==(new=='terminal-pass')==(k=='0') for i,old,new,k in table)
assert [x[2] for x in table]==['missing-or-invalid-terminal','terminal-fail','terminal-pass','terminal-pass','terminal-fail']
print('Verified two timelines, five classifications and unchanged exits.')
