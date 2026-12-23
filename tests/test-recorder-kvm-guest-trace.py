#!/usr/bin/env python3
"""Host replay of the bounded collection wrapper, not an installed gate."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

p=Path(__file__).with_name('recorder-kvm-guest-trace.py')
spec=importlib.util.spec_from_file_location('trace',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
command=['python3','tests/recorder-command.py','org.androidcontrol.app','integration','org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderControlInstrumentation']
env={'GITHUB_ACTIONS':'true','GITHUB_REPOSITORY':'c933103/AndroidControl','GITHUB_EVENT_NAME':'push',
     'GITHUB_REF':m.BRANCH,'RUNNER_ENVIRONMENT':'github-hosted','RUNNER_OS':'Linux','ImageOS':'ubuntu24',
     'RUNNER_TEMP':'/fixture','RECORDER_KVM_ACL_SCOPE':'recorder32-standard-ubuntu24',
     'RECORDER_KVM_ACL_CPU':'1','RECORDER_KVM_ACL_APPLICATION':'control',
     'RECORDER_KVM_TRACE_MODE':'on','RECORDER_EMULATOR_COMPARISON':'37.3.10-kvm1',
     'RECORDER_DIAGNOSTIC_HOST_PRESSURE':'1'}

def scenario(original_rc, start='good',stop='good',pull='good'):
    calls=[];remote=None;stopped=False
    def fake_adb(*a,**kw):
        nonlocal remote,stopped
        calls.append(a)
        r=0;stdout=b'';stderr=b''
        if a==('shell','getprop','ro.kernel.qemu'):stdout=b'1\n'
        elif a==('shell','getprop','ro.build.version.sdk'):stdout=b'35\n'
        elif a[:3]==('shell','perfetto','--background-wait'):
            remote=a[-1]
            assert a[3:7]==('--txt','-c','-','-o') and kw['stdin']==m.CONFIG
            if start=='error':raise subprocess.CalledProcessError(1,a)
            stdout=b'123\n' if start!='invalid-pid' else b'123;456'
        elif a[0]=='shell' and a[1].startswith('if [ ! -d /proc/'):
            if stopped:
                if stop=='unknown':r=1;stderr=b'device offline'
                else:stdout=b'RECORDER_TRACE_ABSENT'
            elif start=='wrong-pid':stdout=b'not-perfetto\x00'
            else:stdout=b'/system/bin/perfetto\x00-o\x00'+remote.encode()+b'\x00'
        elif a[:3]==('shell','kill','-INT'):
            assert a[3]=='123';stopped=True
        elif a[0]=='pull':
            assert a[1]==remote and stopped
            if pull=='error':raise subprocess.CalledProcessError(1,a)
            Path(a[2]).write_bytes(b'fixture-only-trace')
        elif a[:2]==('shell','rm'):assert a[2]==remote
        else:raise AssertionError(a)
        return subprocess.CompletedProcess(a,r,stdout,stderr)
    def original(cmd):
        calls.append(tuple(cmd));assert cmd==command
        return subprocess.CompletedProcess(cmd,original_rc)
    cwd=os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            os.chdir(tmp)
            # Advance mock monotonic clock in 2s increments; unknown transport
            # must terminate by deadline without treating it as trace completion.
            ticks=iter(range(0,1000,2))
            with patch.dict(os.environ,env,clear=True),patch.object(m,'adb',fake_adb),patch.object(m.subprocess,'run',original),patch.object(m.time,'monotonic',lambda:next(ticks)),patch.object(m.time,'sleep',lambda _:None):
                rc=m.run(command)
            report=json.loads(Path('recorder-media-results/guest-scheduler-binder.json').read_text())
            assert report['original_exit']==original_rc
            assert calls.count(tuple(command))==1
            return rc,report,calls
        finally:os.chdir(cwd)

for rc in (0,1,17):
    got,d,c=scenario(rc)
    assert got==rc and d['pull_verified'] and d['trace_bytes']==18
for stage in ['error','invalid-pid','wrong-pid']:
    for rc in (0,17):
        got,d,c=scenario(rc,start=stage)
        assert got==(rc or 2) and not d['pull_verified'] and not any(a[:3]==('shell','kill','-INT') for a in c)
for stage in ['unknown']:
    for rc in (0,17):
        got,d,c=scenario(rc,stop=stage)
        assert got==(rc or 2) and not d['trace_stop_verified'] and not any(a[0]=='pull' for a in c)
for rc in (0,17):
    got,d,c=scenario(rc,pull='error')
    assert got==(rc or 2) and d['trace_stop_verified'] and not d['pull_verified']
# Scope/command rejection before any guest interaction.
with patch.dict(os.environ,{},clear=True),patch.object(m,'adb',side_effect=AssertionError('unexpected adb')):
    try:m.safe_start(command)
    except ValueError:pass
    else:raise AssertionError('scope guard failed')
with patch.dict(os.environ,env,clear=True),patch.object(m,'adb',side_effect=AssertionError('unexpected adb')):
    try:m.safe_start(command+['--extra'])
    except ValueError:pass
    else:raise AssertionError('command guard failed')
for bad in env:
    with patch.dict(os.environ,{**env,bad:'wrong'},clear=True),patch.object(m,'adb',side_effect=AssertionError('unexpected adb')):
        try:m.safe_start(command)
        except ValueError:pass
        else:raise AssertionError('scope guard did not reject '+bad)
with patch.dict(os.environ,env,clear=True),patch.object(m,'adb',side_effect=AssertionError('unexpected adb')):
    try:m.safe_start(command[:-1]+['org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation'])
    except ValueError:pass
    else:raise AssertionError('mismatched application accepted')
from recorder_kvm_trace_scope import scoped
for app in ('manager','control'):
    for cpu in ('1','2'):
        for mode in ('off','on'):
            selected={**env,'RECORDER_KVM_ACL_APPLICATION':app,'RECORDER_KVM_ACL_CPU':cpu,
                      'RECORDER_EMULATOR_COMPARISON':'37.3.10-kvm'+cpu,'RECORDER_KVM_TRACE_MODE':mode}
            with patch.dict(os.environ,selected,clear=True):
                assert scoped(app,cpu,mode)
                assert not scoped('control' if app=='manager' else 'manager',cpu,mode)
                assert not scoped(app,str(3-int(cpu)),mode)
                assert not scoped(app,cpu,'off' if mode=='on' else 'on')
print('29 behavior/scope controls and 32 exact matrix scope controls passed; only synthetic host replay')


