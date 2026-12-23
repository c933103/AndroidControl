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
def identity_valid(r,api,version):
    img,inc,fp=EXPECTED[api]
    return (r.get('complete') is True and r.get('guestOnlineCpus')==1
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
def run(api,app):
    assert (api,app) in (('33','manager'),('35','manager'),('35','control'))
    assert os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl'
    assert os.environ.get('GITHUB_EVENT_NAME')=='push'
    assert os.environ.get('GITHUB_REF')=='refs/heads/diagnostic/recorder32-hvf-matched-20261223'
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
    # Bracket only outside the original runner; no added ADB sampling during media.
    rec={'scope':'host/guest boot clock bracketing; no vCPU identity or Binder attribution',
         'before':anchor(),'original_command':['bash','tests/run-recorder-media-checks.sh',app,'integration','1'],
         'original_exit':None,'after':None}
    rc=2
    try:
        rc=subprocess.run(rec['original_command']).returncode
        rec['original_exit']=rc
    finally:
        try:rec['after']=anchor()
        except (ValueError,OSError,subprocess.SubprocessError) as e:rec['after_error']=type(e).__name__
        (out/'matched-clock-anchors.json').write_text(json.dumps(rec,indent=2)+'\n')
    # Missing comparison witness cannot be reported as qualified; retain original exit.
    return rc if rc else (0 if rec['after'] else 2)
def selftest():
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
        r['guestOnlineCpus']=2;assert not identity_valid(r,a,ver)
    print('HVF matched identity and clock parser controls passed')
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif len(sys.argv)==4 and sys.argv[1]=='run':sys.exit(run(*sys.argv[2:]))
    else:sys.exit(2)
