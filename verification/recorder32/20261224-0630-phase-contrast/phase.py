import json, pathlib, sys, statistics, hashlib
from collections import Counter
root=pathlib.Path(sys.argv[1]); rows=[]
for arm in ('on','off'):
    clock=json.loads((root/arm/'matched-clock-anchors.json').read_text())
    assert clock['stack_attribution_same_thread'] is True
    cross_phase_ids=set()
    for fname in ('app-install-host-pressure.json','test-install-host-pressure.json','host-pressure.json'):
        p=root/arm/fname; raw=p.read_bytes(); s=json.loads(raw)['samples']; metrics=[]
        ids={(x['hvfThread']['pid'],x['hvfThread']['startSeconds'],x['hvfThread']['startMicros']) for x in s}; assert len(ids)==1; cross_phase_ids.update(ids)
        for a,b in zip(s,s[1:]):
            ah,bh=a['hvfThread'],b['hvfThread']; t=bh['hostMonotonicNs']-ah['hostMonotonicNs']; assert t>0
            d=bh['stackAttestedCpuDelta']; assert d['status']=='observed'
            u,k=d['userDeltaNs'],d['systemDeltaNs']; assert u>=0 and k>=0
            top=bh['anonymousCpuDelta']['top']; matched=[i for i in top if (i['userDeltaNs'],i['systemDeltaNs'])==(u,k)]; assert len(matched)==1
            assert matched[0]['slot']==26 and top[0]['slot']==26
            cpu={j:b['cpuTicks'][j]-a['cpuTicks'][j] for j in b['cpuTicks']}; assert all(v>=0 for v in cpu.values()); assert sum(cpu.values())>0
            metrics.append((t,u,k,sum(cpu.values())-cpu['idle'],sum(cpu.values())))
        t,u,k,b,total=map(sum,zip(*metrics)); rows.append(dict(arm=arm,phase=fname,sha256=hashlib.sha256(raw).hexdigest(),intervals=len(metrics),pid=list(ids)[0][0],durationS=t/1e9,threadUserS=u/1e9,threadSystemS=k/1e9,threadPct=(u+k)/t*100,systemShare=k/(u+k)*100,hostBusyPct=b/total*100,minThreadPct=min((u+k)/t*100 for t,u,k,_,_ in metrics),maxThreadPct=max((u+k)/t*100 for t,u,k,_,_ in metrics)))
    assert len(cross_phase_ids)==1
print(json.dumps(rows,indent=2))
