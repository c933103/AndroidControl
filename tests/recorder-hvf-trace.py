#!/usr/bin/env python3
"""Matched HVF diagnostic wrapper; never changes installed media command."""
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
def identity_valid(r,api,version,expected_cpus=1):
    if expected_cpus not in (1,2):return False
    img,inc,fp=EXPECTED[api]
    return (r.get('complete') is True and r.get('guestOnlineCpus')==expected_cpus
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
TRACED=b'python3 tests/recorder-guest-trace.py -- '+ORIGINAL

def trace_runner(raw):
    if hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()!=RUNNER_BLOB:
        raise ValueError('original runner Git blob differs')
    if raw.count(ORIGINAL)!=2:raise ValueError('unexpected command count')
    traced=raw.replace(ORIGINAL,TRACED)
    if traced.replace(TRACED,ORIGINAL)!=raw:raise ValueError('runner changed beyond exact command wrapper')
    return traced

MATRIX={('35',app,trace) for app in ('manager','control') for trace in ('on','off')}

def run(api,app,trace):
    if (api,app,trace) not in MATRIX:raise ValueError('not a matched API35 diagnostic cell')
    assert os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl'
    assert os.environ.get('GITHUB_EVENT_NAME')=='push'
    assert os.environ.get('GITHUB_REF')=='refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223'
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('RUNNER_OS')=='macOS'
    p=Path(__file__).with_name('recorder-runtime-identity.py');b=p.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()==BASE
    spec=importlib.util.spec_from_file_location('runtime',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    root=Path(os.environ['ANDROID_HOME']);out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    r=m.collect(root,api,min_cpus=1)
    version=subprocess.run([str(root/'emulator/emulator'),'-no-window','-version'],capture_output=True,timeout=10,check=True).stdout.decode()
    r['emulator_version_verified']=identity_valid(r,api,version)
    (out/'matched-pinned-identity.json').write_text(json.dumps(r,indent=2)+'\n')
    if not r['emulator_version_verified']:
        raise ValueError('pinned HVF identity differs from qualified comparison')
    # Clock anchors outside the runner; traced mode records guest metadata inside the command.
    rec={'scope':'host/guest boot clock bracketing; trace evidence is separate; no inferred vCPU identity',
         'before':None,'original_command':['bash','tests/run-recorder-media-checks.sh',app,'integration','1'],
         'original_exit':None,'after':None}
    rc=2
    rec['trace_mode']=trace
    def stack_capture():
        spec=importlib.util.spec_from_file_location('stack',Path(__file__).with_name('recorder-hvf-stack.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        return module.capture()
    os.environ.pop('RECORDER_HVF_STACK_ATTESTATION',None)
    initial=stack_capture()
    if initial: os.environ['RECORDER_HVF_STACK_ATTESTATION']=json.dumps(initial)
    rec['stack_attribution_before']=bool(initial)
    rec['before']=anchor()
    try:
        if trace=='on':
            raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
            generated=trace_runner(raw)
            (out/'traced-runner.sha256').write_text(hashlib.sha256(generated).hexdigest()+'\n')
            # The source runner remains byte-identical; only the two alternative
            # recorder-command call sites get the same wrapper in this copy.
            with tempfile.TemporaryDirectory() as tmp:
                f=Path(tmp)/'runner.sh';f.write_bytes(generated)
                cmd=['bash',str(f),app,'integration','1']
                rc=subprocess.run(cmd).returncode
        else:rc=subprocess.run(rec['original_command']).returncode
        rec['original_exit']=rc
    finally:
        os.environ.pop('RECORDER_HVF_STACK_ATTESTATION',None)
        try:rec['after']=anchor()
        except (ValueError,OSError,subprocess.SubprocessError) as e:rec['after_error']=type(e).__name__
        final=stack_capture()
        rec['stack_attribution_after']=bool(final)
        rec['stack_attribution_same_thread']=bool(initial and final and initial==final)
        (out/'matched-clock-anchors.json').write_text(json.dumps(rec,indent=2)+'\n')
    # Missing comparison witness cannot be reported as qualified; retain original exit.
    return rc if rc else (0 if rec['after'] else 2)
def selftest():
    assert len(MATRIX)==4 and ('35','manager','on') in MATRIX and ('35','manager','off') in MATRIX
    assert ('33','manager','on') not in MATRIX and ('35','manager','other') not in MATRIX
    assert read_uptime('123.45 12.00\n')==123450000000
    for raw in ('1.2 2.0','NaN 1.00','1.00','1.00 2.00\n3.00 4.00'):
        try:read_uptime(raw)
        except ValueError:pass
        else:raise AssertionError('invalid sample accepted')
    ver='Android emulator version 37.3.10.0 (build_id 16970787) '
    for a,(i,j,k) in EXPECTED.items():
        r={'complete':True,'guestOnlineCpus':1,'packages':{'emulator':{'revision':'37.3.10'},'systemImage':{'revision':i}},'guest':{'ro.build.version.incremental':j,'ro.build.fingerprint':k,'ro.build.version.sdk':a,'ro.product.cpu.abi':'x86_64'}}
        assert identity_valid(r,a,ver)
        assert not identity_valid(r,a,ver.replace('16970787','16970788'))
        assert not identity_valid(r,a,ver,expected_cpus=2)
        r['guestOnlineCpus']=2;assert not identity_valid(r,a,ver)
        assert identity_valid(r,a,ver,expected_cpus=2)
        assert not identity_valid(r,a,ver.replace('16970787','16970788'),expected_cpus=2)
        assert not identity_valid(r,a,ver,expected_cpus=3)
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
    generated=trace_runner(raw)
    assert generated.count(TRACED)==2 and generated.replace(TRACED,ORIGINAL)==raw
    try:trace_runner(raw+b'\n')
    except ValueError:pass
    else:raise AssertionError('changed runner was accepted')
    print('HVF identity, clock and exact runner-splice controls passed')
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif len(sys.argv)==5 and sys.argv[1]=='run':sys.exit(run(*sys.argv[2:]))
    else:sys.exit(2)
