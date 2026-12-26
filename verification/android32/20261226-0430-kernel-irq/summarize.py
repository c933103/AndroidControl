import zipfile,json,hashlib,argparse
from pathlib import Path
expected={'17846103759':'b0abdb24227444d646ec807ba135e273a52487f589bb303f5c13c97f478b93ca','17846437360':'2b12a85683ced946008d6bd8a78617759169c17df8ea94d637b9e3bb219c91c0'}
ap=argparse.ArgumentParser();ap.add_argument('artifacts',nargs=2,type=Path);args=ap.parse_args()
out=[]
for (ident,sha),p in zip(expected.items(),args.artifacts):
 assert hashlib.sha256(p.read_bytes()).hexdigest()==sha
 with zipfile.ZipFile(p) as z:
  assert not z.testzip()
  for n in (1,2):
   base=f'cpu-{n}/'
   rows=[json.loads(x) for x in z.read(base+'scheduler-numeric.jsonl').splitlines()]
   start=int(z.read(base+'original-start-ns.txt'))
   end=int(z.read(base+'original-end-ns.txt'))
   fields=['user','nice','system','idle','iowait','irq','softirq','steal','guest','guest_nice']
   def parse(r):
    assert 'sampleError' not in r
    pairs={y.split()[0]:list(map(int,y.split()[1:])) for y in r['cpu']}
    assert set(pairs)=={'cpu',*(f'cpu{i}' for i in range(n))}
    # aggregate sample and per-core snapshots may be rounded to individual units
    assert all(abs(pairs['cpu'][i]-sum(pairs[f'cpu{c}'][i] for c in range(n)))<=n for i in range(10))
    return pairs
   def summary(rs):
    a,b=rs[0],rs[-1];A,B=parse(a),parse(b)
    seconds=(b['hostWallNs']-a['hostWallNs'])/1e9
    uptime=float(b['uptime'].split()[0])-float(a['uptime'].split()[0])
    assert seconds>0 and abs(uptime-seconds)<8.0
    deltas={k:[y-x for x,y in zip(A[k],B[k])] for k in A}
    assert all(all(y>=0 for y in v) for v in deltas.values())
    # Guest and guest_nice are included in user/nice; never add them again.
    cpus={k:{'ticks':sum(v[:8]),'ticks_per_host_s':sum(v[:8])/seconds,'system':v[2],'softirq':v[6],'idle':v[3],'steal':v[7]} for k,v in deltas.items()}
    return {'samples':len(rs),'host_seconds':seconds,'guest_uptime_seconds':uptime,'cpu':cpus,'cpu1_softirq_share':cpus['cpu1']['softirq']/sum(cpus[f'cpu{i}']['softirq'] for i in range(n)) if n==2 and cpus['cpu']['softirq'] else None}
   a=[r for r in rows if r['hostWallNs']<start]
   b=[r for r in rows if start<=r['hostWallNs']<=end]
   assert len(a)>=20 and len(b)>=5
   out.append({'artifact':ident,'sha256':sha,'cpus':n,'apk_pair':json.loads(z.read(base+'apk-identity.json')),'original_exit':int(z.read(base+'original-exit.txt')),'all':summary(rows),'pre_original':summary(a),'within_original':summary(b)})
Path('per-cpu-accounting.json').write_text(json.dumps(out,indent=2)+'\n')
for x in out:
 print(x['artifact'],x['cpus'],x['original_exit'])
 for stage in ('all','pre_original','within_original'):
  q=x[stage];print(stage,round(q['host_seconds'],1),[(k,round(v['ticks_per_host_s'],2),v['softirq']) for k,v in q['cpu'].items()],q['cpu1_softirq_share'])
