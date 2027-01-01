"""Offline receipt regression, not device evidence. From repo root run with Python 3.10+ and PyYAML:
python3 verification/recorder32/20270101-idle-measure/check.py 1cpu.zip 2cpu.zip
Only the original synthetic workflow archives 18162739243 and 18163400373 are accepted.
Idle counters and trace-off arms are synthetic; neither archive is changed.
"""
import sys
assert __debug__ and len(sys.argv)==3
import yaml,subprocess,json,zipfile,tempfile,os,hashlib
from pathlib import Path
workflow=Path('.github/workflows/recorder-precommand-scheduler.yml').read_bytes()
assert hashlib.sha256(workflow).hexdigest()=='02d01ef164ee86e1125357367d1c7d96418ea65c5aaac0a78647fd5eec97b19b'
steps=yaml.safe_load(workflow)['jobs']['paired']['steps']
code=next(q for q in steps if q.get('name','').startswith("Retain original"))['run'].split("<<'PY'\n")[1].split('\nPY\n')[0]
for n in (1,2):
 path=Path(sys.argv[n])
 assert hashlib.sha256(path.read_bytes()).hexdigest()==['d835cfddf78f261b02a62af304ae2aecbcdb0d068d2274aabdda80907a18a6b3','6dbb3db817ea08044fc2c0dde3a6faf6a6ce2997ec1be27238464abf314b989a'][n-1]
 with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as root:
  p=Path(root)/'pair';a=p/'arm';a.mkdir(parents=True)
  for name in z.namelist():
   x=Path(name)
   if (x.parent==Path('arm') and x.suffix in ['.json','.txt','.jsonl','.pftrace'] or name=='apk-identity.json') and x.name in code:
    (p/name).write_bytes(z.read(name))
  r=a/'guest-scheduler-binder.json';d=json.loads(r.read_bytes())
  for trace in [1,0]:
   if not trace:
    (a/'guest-scheduler-binder.pftrace').unlink()
    d.update(trace_requested=False,trace_started=False,pull_verified=False,trace_stop_verified=False)
    (a/'trace-original-mode.txt').write_text('0')
   src=code.replace('$'+'{{ matrix.cpu }}',str(n)).replace('$'+'{{ matrix.trace }}',str(trace)).replace('$'+'{{ matrix.gpu }}','swiftshader')
   for fault in ('ok','zero','wrong','missing','excess'):
    q=d.copy()
    idle=0 if n==1 else 15_000_000_000
    q.update(precommand_idle_cpu_start_ns=30_000_000,precommand_idle_cpu_end_ns=30_000_000+idle,precommand_idle_cpu_ns=idle)
    if fault=='zero':q['precommand_guest_end_ns']=q['precommand_guest_start_ns']
    if fault=='wrong':q['precommand_idle_cpu_ns']+=10_000_000
    if fault=='missing':del q['precommand_idle_cpu_start_ns']
    if fault=='excess':q.update(precommand_idle_cpu_end_ns=100_030_000_000,precommand_idle_cpu_ns=100_000_000_000)
    r.write_text(json.dumps(q))
    k=subprocess.run([sys.executable,'-I','-c',src],capture_output=True,cwd=root)
    a1=json.loads((p/'quiet-trace-contrast-outcomes.json').read_text())['arms']['arm']
    assert a1['passed']==(n==2) and a1['precommand_receipt_verified']==(fault=='ok') and (k.returncode==0)==(n==2 and fault=='ok'),(n,trace,fault,k.returncode,a1['passed'],a1['precommand_receipt_verified'])
    if fault=='ok':print(n,trace,'original pass',a1['passed'],'fixture guest idle share',a1['guest_idle_share'])
print('20 synthetic validator checks on prior artifacts pass')
