from sample import parse,FILES,MAX_OUTPUT
values={'stat':'cpu  42 0 36 1 0 0 3 0 0 0\ncpu0 42 0 36 1 0 0 3 0 0 0',
'schedstat':'version 15\ntimestamp 1000\ncpu0 0 0 0 0 0 0 200 10 8\ndomain0 01 0 1 2',
'uptime':'77.12 0.43',
'softirqs':'CPU0       CPU1\nTIMER: 100 200\nNET_RX: 14 24\nSCHED: 777 555',
'interrupts':'CPU0 CPU1\n  12:  80 200   IO-APIC example\n LOC:  123 456 Local timer interrupts\nsecret command line ignored\nERR: 0'}
def wire(vals=values,status={}):
 return '\n'.join(f'@@BEGIN:{k}\n{v}\n@@END:{k}:{status.get(k,0)}' for k,v in vals.items())
r=parse(wire());assert set(r)==set(FILES) and all(x['state']=='observed' for x in r.values())
assert r['stat']['rows'][-1]=='cpu0 42 0 36 1 0 0 3 0 0 0'
assert r['schedstat']['rows'][-1]=='cpu0 0 0 0 0 0 0 200 10 8'
assert r['interrupts']['rows']==['CPU0 CPU1','12: 80 200','LOC: 123 456','ERR: 0']
assert r['softirqs']['rows']==['CPU0       CPU1','TIMER: 100 200','NET_RX: 14 24','SCHED: 777 555']
r=parse(wire(status={'schedstat':1,'interrupts':1}));assert r['schedstat']['state']=='unavailable' and r['interrupts']['rows']==[]
r=parse(wire({**values,'interrupts':''}));assert r['interrupts']['state']=='empty' and r['interrupts']['exit']==0
assert parse(wire().replace('@@END:stat:0','@@END:uptime:0'))['sampleError']=='invalid-markers'
assert parse(wire({k:v for k,v in values.items() if k!='softirqs'}))['sampleError']=='missing-markers'
assert parse(wire()+wire())['sampleError']=='invalid-markers'
assert parse('x'*(MAX_OUTPUT+1))['sampleError']=='oversize'
r=parse(wire({**values,'softirqs':'TIMER: 1 2\n'*513}));assert r['softirqs']['truncated'] and len(r['softirqs']['rows'])==512
print('10 parser controls passed')
