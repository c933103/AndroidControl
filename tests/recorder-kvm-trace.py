#!/usr/bin/env python3
"""Matched scoped Linux KVM diagnostic wrapper; original installed media command unchanged."""
import decimal
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import tempfile
from recorder_kvm_trace_scope import scoped

BASE='e461abc11b09721b14cae28a4f8757c28eb62627'
EXPECTED={
'33':('17','12342917','google/sdk_gphone64_x86_64/emu64x:13/TE1A.240213.009/12342917:userdebug/dev-keys'),
'35':('9','12960925','google/sdk_gphone64_x86_64/emu64xa:15/AE3A.240806.043/12960925:userdebug/dev-keys')}
def read_uptime(s):
    parts=s.strip().split()
    if len(parts)!=2 or not all(re.fullmatch(r'\d+\.\d{2}',x) for x in parts):
        raise ValueError('invalid guest uptime')
    # Kernel /proc/uptime first field is boot elapsed time; centisecond resolution.
    return int(decimal.Decimal(parts[0])*1_000_000_000)
def identity_valid(r,api,version,cpu):
    img,inc,fp=EXPECTED[api]
    return (r.get('complete') is True and r.get('guestOnlineCpus')==int(cpu)
            and r.get('packages',{}).get('emulator',{}).get('revision')=='37.3.10'
            and r.get('packages',{}).get('systemImage',{}).get('revision')==img
            and r.get('guest',{}).get('ro.build.version.incremental')==inc
            and r.get('guest',{}).get('ro.build.fingerprint')==fp
            and r.get('guest',{}).get('ro.build.version.sdk')==api
            and r.get('guest',{}).get('ro.product.cpu.abi')=='x86_64'
            and re.search(r'Android emulator version 37\.3\.10\.0 \(build_id 16970787\)',version) is not None)
def anchor():
    samples=[]
    for _ in range(3):
        wall0=time.time_ns();h0=time.monotonic_ns()
        p=subprocess.run(['adb','shell','cat','/proc/uptime'],capture_output=True,timeout=10,check=True)
        h1=time.monotonic_ns();wall1=time.time_ns()
        g=read_uptime(p.stdout.decode())
        samples.append({'host_mono_before_ns':h0,'host_mono_after_ns':h1,'host_wall_before_ns':wall0,'host_wall_after_ns':wall1,
                        'guest_uptime_ns':g,'guest_precision_ns':10_000_000,
                        'host_minus_guest_lower_ns':h0-g-10_000_000,
                        'host_minus_guest_upper_ns':h1-g})
    return samples
RUNNER_BLOB='d258aa4fb65ce6b0144517829fd5b517f01acb97'
ORIGINAL=b'python3 tests/recorder-command.py "$package" "$media_mode" "$runner"'
TRACED=b'python3 tests/recorder-kvm-guest-trace.py -- '+ORIGINAL

def trace_runner(raw):
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=RUNNER_BLOB:
        raise ValueError('original runner Git blob differs')
    if raw.count(ORIGINAL)!=2:raise ValueError('unexpected command count')
    traced=raw.replace(ORIGINAL,TRACED)
    if traced.replace(TRACED,ORIGINAL)!=raw:raise ValueError('runner changed beyond exact command wrapper')
    return traced

def original_command(app,cpu):
    return ['bash','tests/run-recorder-media-checks.sh',app,'integration',cpu,'kvm-control']

def run(trace,command):
    if len(command)!=6 or command != original_command(command[2],command[4]) or not scoped(command[2],command[4],trace):
        raise ValueError('not the qualified diagnostic command')
    app,cpu=command[2],command[4]
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=RUNNER_BLOB:
        raise ValueError('original runner Git blob differs')
    api='35'
    p=Path(__file__).with_name('recorder-runtime-identity.py');b=p.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==BASE
    spec=importlib.util.spec_from_file_location('runtime',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    root=Path(os.environ['ANDROID_HOME']);out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    r=m.collect(root,api,min_cpus=int(cpu))
    version=subprocess.run([str(root/'emulator/emulator'),'-no-window','-version'],capture_output=True,timeout=10,check=True).stdout.decode()
    r['emulator_version_verified']=identity_valid(r,api,version,cpu)
    (out/'matched-pinned-identity.json').write_text(json.dumps(r,indent=2)+'\n')
    if not r['emulator_version_verified']:
        raise ValueError('pinned KVM identity differs from qualified comparison')
    # Clock anchors outside the runner; traced mode records guest metadata inside the command.
    rec={'scope':'host/guest boot clock bracketing; trace evidence is separate; no inferred vCPU identity',
         'before':anchor(),'original_command':command,
         'original_exit':None,'after':None}
    rc=2
    rec['trace_mode']=trace
    try:
        if trace=='on':
            generated=trace_runner(raw)
            (out/'traced-runner.sha256').write_text(hashlib.sha256(generated).hexdigest()+'\n')
            # The source runner remains byte-identical; only the two alternative
            # recorder-command call sites get the same wrapper in this copy.
            with tempfile.TemporaryDirectory() as tmp:
                f=Path(tmp)/'runner.sh';f.write_bytes(generated)
                cmd=['bash',str(f),app,'integration',cpu,'kvm-control']
                rc=subprocess.run(cmd).returncode
        else:rc=subprocess.run(rec['original_command']).returncode
        rec['original_exit']=rc
    finally:
        try:rec['after']=anchor()
        except (ValueError,OSError,subprocess.SubprocessError) as e:rec['after_error']=type(e).__name__
        (out/'matched-clock-anchors.json').write_text(json.dumps(rec,indent=2)+'\n')
    # Missing comparison witness cannot be reported as qualified; retain original exit.
    return rc if rc else (0 if rec['after'] else 2)
def selftest():
    assert read_uptime('123.45 12.00\n')==123450000000
    for raw in ('1.2 2.0','NaN 1.00','1.00 2.00\n3.00 4.00'):
        try:read_uptime(raw)
        except ValueError:pass
        else:raise AssertionError('invalid sample accepted')
    ver='Android emulator version 37.3.10.0 (build_id 16970787) '
    i,j,k=EXPECTED['35']
    for cpu in ('1','2'):
        r={'complete':True,'guestOnlineCpus':int(cpu),'packages':{'emulator':{'revision':'37.3.10'},'systemImage':{'revision':i}},'guest':{'ro.build.version.incremental':j,'ro.build.fingerprint':k,'ro.build.version.sdk':'35','ro.product.cpu.abi':'x86_64'}}
        assert identity_valid(r,'35',ver,cpu)
        assert not identity_valid(r,'35',ver.replace('16970787','16970788'),cpu)
        assert not identity_valid(r,'35',ver,str(3-int(cpu)))
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
    generated=trace_runner(raw)
    assert generated.count(TRACED)==2 and generated.replace(TRACED,ORIGINAL)==raw
    try:trace_runner(raw+b'\n')
    except ValueError:pass
    else:raise AssertionError('changed runner was accepted')
    print('KVM identity, clock and exact runner-splice controls passed')
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif len(sys.argv)==9 and sys.argv[2]=='--':sys.exit(run(sys.argv[1],sys.argv[3:]))
    else:sys.exit(2)
