#!/usr/bin/env python3
import json, sys, zipfile, hashlib
from pathlib import Path
p=Path(sys.argv[1])
data=p.read_bytes()
with zipfile.ZipFile(p) as z:
    assert z.testzip() is None
    def read(name):return json.loads(z.read(name+'.json'))
    summary={'zipSha256':hashlib.sha256(data).hexdigest(),'entryCount':len(z.namelist()),
      'identity':read('runtime-identity'),'acceleration':read('acceleration'),
      'installWitness':read('test-install-witness'),'installs':{}}
    assert summary['installWitness']['mediaStarted'] is False
    assert 'media-command.json' not in z.namelist()
    for which in ('app-install','test-install'):
        x=read(which+'-host-pressure')
        a,b=x['samples'][0],x['samples'][-1]
        d={k:b['cpuTicks'][k]-a['cpuTicks'][k] for k in a['cpuTicks']}
        assert all(v>=0 for v in d.values())
        assert x['commandExitCode']==(0 if which=='app-install' else 1)
        summary['installs'][which]={'exit':x['commandExitCode'],'samples':len(x['samples']),
            'elapsedSeconds':(b['hostMonotonicNs']-a['hostMonotonicNs'])/1e9,
            'cpuTicksDelta':d,'hostIdleFraction':d['idle']/sum(d.values())}
print(json.dumps(summary,sort_keys=True,indent=2))
