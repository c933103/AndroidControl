#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Exercise shell arguments and the diagnostic workflow selection, without adb."""
from pathlib import Path
import runpy
import os
import subprocess

source = Path(__file__).with_name('run-recorder-media-checks.sh').read_text()
setup = source.split('results=recorder-media-results', 1)[0]
command = source.split('python3 tests/recorder-command.py ', 1)[1].split(' || status=1', 1)[0]
assert 'instrument_args' not in source  # Bash 3 nounset rejects empty-array expansion.
assert 'startup180s + execution180s' in source
for application, mode, expected in (
    ('manager', 'integration', 'RecorderMediaInstrumentation'),
    ('control', 'integration', 'RecorderControlInstrumentation'),
    ('manager', 'decoder-only', 'RecorderMediaInstrumentation'),
    ('control', 'decoder-only', None),
    ('manager', 'invalid', None),
    ('invalid', 'integration', None),
):
    script = setup + '\nobserve() { printf "%s\\0" "$@"; }\nobserve ' + command
    result = subprocess.run(['bash', '-c', script, 'argument-fixture', application, mode],
                            capture_output=True, timeout=10)
    if expected is None:
        assert result.returncode != 0, (application, mode)
    else:
        assert result.returncode == 0, result.stderr.decode()
        words = result.stdout.split(b'\0')
        assert words == [b'org.androidcontrol.app',
                         mode.encode(), ('org.androidcontrol.app.test/org.androidcontrol.app.regression.' + expected).encode(), b''], words
    print('PASS instrument arguments', application, mode)
# Do not accidentally inherit an authorized workflow's identity in negative
# fixtures when these tests run inside the control matrix row itself.
scope_keys=('GITHUB_ACTIONS','GITHUB_REPOSITORY','GITHUB_EVENT_NAME','GITHUB_REF',
            'RUNNER_ENVIRONMENT','RUNNER_OS','ImageOS','RUNNER_TEMP',
            'RECORDER_KVM_ACL_SCOPE','RECORDER_KVM_ACL_CPU','RECORDER_KVM_ACL_APPLICATION')
fixture_env={k:v for k,v in os.environ.items() if k not in scope_keys}
for profile, application, mode, cores, control, valid in (
    ('37.3.10-kvm1', 'manager', 'integration', '1', 'kvm-control', True),
    ('37.3.10-kvm2', 'manager', 'integration', '2', 'kvm-control', True),
    ('37.3.10-kvm2', 'manager', 'integration', '1', 'kvm-control', False),
    ('37.3.10-kvm2', 'control', 'integration', '2', 'kvm-control', False),
    ('37.3.10-kvm2', 'manager', 'decoder-only', '2', 'kvm-control', False),
    ('37.3.10-kvm2', 'manager', 'integration', '2', 'unknown', False),
):
    env = dict(fixture_env, RECORDER_EMULATOR_COMPARISON=profile, RECORDER_DIAGNOSTIC_HOST_PRESSURE='1')
    result = subprocess.run(['bash', '-c', setup + '\ntrue', 'argument-fixture', application, mode, cores, control],
                            env=env, capture_output=True, timeout=10)
    assert (result.returncode == 0) == valid, (profile, application, mode, cores, control)
# Positive contrast is narrowly confined to exactly the scoped hosted branch.
# It must select the real control runner; every changed identity rejects before adb.
contrast = dict(GITHUB_ACTIONS='true', GITHUB_REPOSITORY='c933103/AndroidControl',
                GITHUB_EVENT_NAME='push', GITHUB_REF='refs/heads/diagnostic/recorder32-kvm-scoped-acl',
                RUNNER_ENVIRONMENT='github-hosted', RUNNER_OS='Linux', ImageOS='ubuntu24',
                RUNNER_TEMP='/fixture', RECORDER_KVM_ACL_SCOPE='recorder32-standard-ubuntu24',
                RECORDER_KVM_ACL_APPLICATION='control', RECORDER_DIAGNOSTIC_HOST_PRESSURE='1')
negative_contrast_controls=0
for cores in ('1','2'):
    scoped_env=dict(fixture_env, **contrast, RECORDER_KVM_ACL_CPU=cores, RECORDER_EMULATOR_COMPARISON='37.3.10-kvm'+cores)
    script=setup + '\nobserve() { printf "%s\\0" "$@"; }\nobserve ' + command
    args=['bash','-c',script,'argument-fixture','control','integration',cores,'kvm-control']
    result=subprocess.run(args,env=scoped_env,capture_output=True,timeout=10)
    assert result.returncode==0,result.stderr.decode()
    assert result.stdout.split(b'\0') == [b'org.androidcontrol.app',b'integration',b'org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderControlInstrumentation',b'']
    for key in (*contrast, 'RECORDER_KVM_ACL_CPU', 'RECORDER_EMULATOR_COMPARISON'):
        for wrong in ('','wrong'):
            bad=dict(scoped_env,**{key:wrong})
            result=subprocess.run(args,env=bad,capture_output=True,timeout=10)
            assert result.returncode!=0,(cores,key,wrong)
            negative_contrast_controls+=1
    for idx,bad_value in ((4,'invalid'),(5,'decoder-only'),(6,'3'),(7,'unknown')):
        bad_args=args.copy();bad_args[idx]=bad_value
        assert subprocess.run(bad_args,env=scoped_env,capture_output=True,timeout=10).returncode!=0
        negative_contrast_controls+=1
print(f'PASS 2 scoped control selections and {negative_contrast_controls} negative scope/argument controls')
print('PASS isolated diagnostic application, mode, CPU and profile controls')
print(subprocess.check_output(['bash', '--version'], text=True).splitlines()[0])

# Validate the workflow before building or starting an emulator. A changed host
# must not silently select a paid runner or change the normal integration gates.
root = Path(__file__).resolve().parents[1]
workflow = (root / '.github/workflows/recorder-media.yml').read_text()
contract = runpy.run_path(str(root / 'tests/recorder-workflow-matrix.py'))
contract['validate_workflow'](workflow)
contract['negative_controls'](workflow)
print('PASS exact diagnostic selectors, pins and unchanged normal matrix')
