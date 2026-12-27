import importlib.util,pathlib
spec=importlib.util.spec_from_file_location('sampler',pathlib.Path(__file__).with_name('pair-sample.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def fixture(key,value,status=0):return f'@@BEGIN:{key}\n{value}\n@@END:{key}:{status}\n'
values={'stat':'cpu 1 2 3 4\ncpu0 1 2 3 4','schedstat':'version 17','uptime':'100.01 2.10','softirqs':'CPU0\nTIMER: 101','interrupts':'CPU0\n0: 123 unrelated endpoint','meminfo':'MemTotal:   3956332 kB\nMemAvailable:   1152632 kB\nSecret: this should not be retained','vmstat':'pgscan_kswapd 1210\npgsteal_kswapd 1102\npgmajfault 12\nprivate path','mempressure':'some avg10=1.10 avg60=2.30 avg300=3.70 total=123456\nfull avg10=0.01 avg60=0.03 avg300=0.05 total=1234'}
make=lambda overrides={}:''.join(fixture(k,*(overrides.get(k,(v,0)))) for k,v in values.items())
r=m.parse(make());assert r['meminfo']['state']=='observed' and len(r['meminfo']['rows'])==2
assert r['vmstat']['rows']==['pgscan_kswapd 1210','pgsteal_kswapd 1102','pgmajfault 12']
assert r['mempressure']['state']=='observed' and len(r['mempressure']['rows'])==2
assert r['interrupts']['rows']==['CPU0','0: 123']
r=m.parse(make({'mempressure':('',1)}));assert r['mempressure']=={'exit':1,'rows':[],'state':'unavailable','truncated':False}
r=m.parse(make({'meminfo':('invalid',0)}));assert r['meminfo']['state']=='empty'
assert m.parse(make().replace('@@END:meminfo:0',''))=={'sampleError':'invalid-markers'}
assert m.parse('a'*(m.MAX_OUTPUT+1))=={'sampleError':'oversize'}
r=m.parse(make({'vmstat':('\n'.join(f'counter{i} 1' for i in range(520)),0)}));assert r['vmstat']['truncated'] and len(r['vmstat']['rows'])==512
assert m.parse(make() + fixture('meminfo','MemTotal: 1 kB'))=={'sampleError':'invalid-markers'}
print('10 parser assertions passed')
