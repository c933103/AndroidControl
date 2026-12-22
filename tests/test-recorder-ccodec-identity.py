#!/usr/bin/env python3
"""Run the exact installed-media shell entry point against controlled API35 fixtures."""
from pathlib import Path
import json
import runpy
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATHS = ("/apex/com.android.media.swcodec@12/lib64/libcodec2_soft_opusenc.so",
         "/system/lib64/libstagefright_ccodec.so",
         "/apex/com.android.media.swcodec/lib64/libcodec2_soft_aacenc.so")
FAKE = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ['MOCK_LOG'], 'a') as f:
    print(json.dumps(args), file=f)
scenario = os.environ['SCENARIO']
if args[:2] == ['shell', 'getprop']:
    p = args[-1]
    if p == 'ro.kernel.qemu' and scenario == 'collector-error':
        history = open(os.environ['MOCK_LOG']).read().splitlines()
        if sum(json.loads(row) == args for row in history) > 1:
            print(0)
            sys.exit()
    print({'ro.kernel.qemu':'1', 'ro.build.version.sdk':'35',
           'ro.build.fingerprint':'a/b/c:15/x/x:userdebug/test-keys',
           'ro.build.version.incremental':'12960925','ro.product.cpu.abi':'x86_64',
           'debug.stagefright.ccodec_timeout_mult':'2'}.get(p,''))
elif args == ['shell','cat','/sys/devices/system/cpu/online']:
    print('0')
elif args == ['shell','pm','list','instrumentation']:
    print('instrumentation:org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation')
elif args == ['shell','cat','/apex/apex-info-list.xml']:
    if scenario == 'invalid-xml':
        print('<apex-info-list malformed')
    else:
        print('<apex-info-list><apex-info moduleName="com.android.media.swcodec" versionCode="12000" versionName="12" modulePath="/system/apex/com.android.media.swcodec.apex" isActive="true" isFactory="true"/><apex-info moduleName="com.google.android.media" isActive="false" versionCode="9999"/><apex-info moduleName="not-allowed" isActive="true"/></apex-info-list>')
elif args[:2] == ['shell','pidof']:
    if args[-1] == 'media.swcodec':
        print('222')
    else:
        sys.exit(1)
elif args[-1].startswith('/proc/333/'):
    sys.exit(1)  # exact runner has already stopped the instrumentation process
elif args[-1] == '/proc/222/stat':
    print('222 (media.swcodec) S ' + ' '.join(['0'] * 18) + ' 321 0')
elif args[-1] == '/proc/222/cmdline':
    if scenario == 'pid-reuse':
        history = open(os.environ['MOCK_LOG']).read().splitlines()
        if sum(json.loads(row) == args for row in history) > 1:
            print('unknown-process', end='\0')
            sys.exit()
    print('media.swcodec', end='\0')
elif args[-1] == '/proc/222/maps':
    print('1000-2000 r-xp 0000000 fe:00 21 /apex/com.android.media.swcodec@12/lib64/libcodec2_soft_opusenc.so')
    print('1000-2000 r-xp 0000000 fe:00 22 /apex/com.android.media.swcodec@12/lib64/libcodec2_soft_aacenc.so (deleted)')
    print('1000-2000 r-xp 0000000 fe:00 23 /data/user/private.so')
    print('1000-2000 r-xp 0000000 fe:00 24 /system/../../libstagefright_ccodec.so')
elif args[:1] == ['shell'] and 'sha256sum' in args[-1]:
    for path in ('/apex/com.android.media.swcodec@12/lib64/libcodec2_soft_opusenc.so',
                 '/system/lib64/libstagefright_ccodec.so', '/data/user/private.so'):
        print('a'*64, path)
elif args[:1] == ['exec-out']:
    name = args[-1].rsplit('/',1)[-1]
    if name == 'report.json':
        cases = [f'{c}-{s}' for c in ('aac', 'opus') for s in ('roundtrip-1','roundtrip-2','truncated','empty','mismatch')] + ['aac-unseekable-output-rejected']
        print(json.dumps(dict(runNonce=('b' if scenario == 'wrong-run' else 'a')*32,pid=333,sdk=35,mode='integration',passed=scenario not in ('acceptance-failure','wrong-run'),cases=[{'case':c} for c in cases],ccodecApplicationSnapshot=dict(status='matched',paths=['/system/lib64/libstagefright_ccodec.so'],elapsedStartMs=577021,elapsedEndMs=577023))))
    else:
        print('OggS' if name.endswith('.ogg') else '0000ftyp')
elif args[:1] == ['install']:
    is_test = '-t' in args
    if (scenario == 'app-install-failure' and not is_test) or (scenario == 'test-install-failure' and is_test):
        print('INSTALL_FAILED_VERIFICATION_FAILURE: Integrity verification timed out', file=sys.stderr)
        sys.exit(7 if not is_test else 9)
elif args[:3] == ['logcat','-b','system']:
    print('W/PackageManager: org.androidcontrol.app.test integrity verification timed out')
    print('a private arbitrary string that must not be retained')
elif args[:1] != ['logcat']:
    raise SystemExit(99)
'''

COMMAND = r'''from pathlib import Path
import json, os
root=Path('recorder-media-results')
ok=os.environ['SCENARIO'] not in ('acceptance-failure','wrong-run')
(root/'instrumentation.txt').write_text('INSTRUMENTATION_STATUS: recorder_media_pid=333\nINSTRUMENTATION_STATUS: recorder_media_started_ms=125\nINSTRUMENTATION_STATUS: recorder_application_class=org.androidcontrol.app.ShizukuApplication\n' +
  f'INSTRUMENTATION_RESULT: recorder_media={"PASS" if ok else "FAIL"}\n')
(root/'media-command.json').write_text(json.dumps(dict(schema=2,exitCode=0 if ok else 1,finalPassVerified=ok,cleanup='unavailable' if os.environ['SCENARIO'] == 'cleanup-failed' else 'stopped-and-absent',totalCeilingAdhered=True,nonce='a'*32,pid=333)))
raise SystemExit(0 if ok else 1)
'''


class EntryPoint(unittest.TestCase):
    def run_case(self, scenario, pressure=False):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/'tests').mkdir()
            for name in ('run-recorder-media-checks.sh', 'recorder-runtime-identity.py','recorder-ccodec-identity.py','recorder-host-pressure.py','recorder-install-witness.py'):
                shutil.copyfile(ROOT/'tests'/name, root/'tests'/name)
            (root/'tests'/'recorder-command.py').write_text(COMMAND)
            for name in ('filter-recorder-crash.py','recorder-exit-info.py','collect-recorder-anr.py'):
                (root/'tests'/name).write_text('pass\n')
            adb = root/'adb'
            adb.write_text(FAKE)
            adb.chmod(0o755)
            for name in ('emulator', 'system-images/android-35/google_apis/x86_64'):
                package = root/'sdk'/name
                package.mkdir(parents=True)
                (package/'source.properties').write_text('Pkg.Revision=1\n')
            for name in ('manager/build/outputs/apk/debug', 'manager/build/outputs/apk/androidTest/debug'):
                base = root/name
                base.mkdir(parents=True)
                (base/'dummy.apk').touch()
            results = root/'recorder-media-results'
            results.mkdir()
            (results/'acceleration.json').write_text(json.dumps(dict(
                usable=True,required=True,requestedMode='on',requestedApi='35',hostSystem='Darwin',hypervisor='hvf',hostArch='x86_64')))
            env = os.environ | {'ANDROID_HOME':str(root/'sdk'),'PATH':f'{root}:{os.environ["PATH"]}',
                                'MOCK_LOG':str(root/'adb-calls.jsonl'),'SCENARIO':scenario,
                                'RECORDER_EMULATOR_COMPARISON':'',
                                'RECORDER_DIAGNOSTIC_HOST_PRESSURE':'1' if pressure else ''}
            p = subprocess.run(['bash','tests/run-recorder-media-checks.sh','manager','integration','1'],
                               cwd=root, env=env, capture_output=True, text=True, timeout=15)
            if scenario in ('app-install-failure','test-install-failure'):
                phase = 'app-install' if scenario == 'app-install-failure' else 'test-install'
                expected_rc = 7 if phase == 'app-install' else 9
                self.assertEqual(p.returncode, expected_rc, p.stderr)
                self.assertFalse((results/'host-pressure.json').exists())
                self.assertFalse((results/'instrumentation.txt').exists())
                self.assertFalse((results/'registered-instrumentation.txt').exists())
                self.assertEqual((results/f'{phase}-host-pressure.json').exists(), pressure)
                self.assertEqual((results/f'{phase}-witness.json').exists(), pressure)
                if pressure:
                    host = json.loads((results/f'{phase}-host-pressure.json').read_text())
                    self.assertEqual(host['commandExitCode'], expected_rc)
                    self.assertEqual(host['samples'][0]['phase'], 'before')
                    self.assertEqual(host['samples'][-1]['phase'], 'after')
                    witness = (results/f'{phase}-witness.json').read_text()
                    self.assertNotIn('private arbitrary', witness)
                    data = json.loads(witness)
                    self.assertEqual(data['failedPhase'], phase)
                    self.assertEqual(data['installExitCode'], expected_rc)
                    self.assertFalse(data['mediaStarted'])
                    self.assertEqual(data['matches']['integrityVerification'], 1)
                    self.assertEqual(data['matches']['verificationTimeout'], 1)
                calls = [json.loads(line) for line in (root/'adb-calls.jsonl').read_text().splitlines()]
                self.assertEqual(len([c for c in calls if c[0]=='install']), 1 if phase=='app-install' else 2)
                self.assertFalse(any(c[:3]==['shell','pm','list'] for c in calls))
                return p.returncode, calls
            pressure_path = results/'host-pressure.json'
            self.assertEqual(pressure_path.exists(), pressure)
            if pressure:
                for phase in ('app-install','test-install'):
                    host_install = json.loads((results/f'{phase}-host-pressure.json').read_text())
                    self.assertEqual(host_install['commandExitCode'], 0)
                    self.assertFalse((results/f'{phase}-witness.json').exists())
                host = json.loads(pressure_path.read_text())
                expected_rc = 1 if scenario in ('acceptance-failure','wrong-run') else 0
                self.assertEqual(host['commandExitCode'], expected_rc)
                self.assertEqual(host['samples'][0]['phase'], 'before')
                self.assertEqual(host['samples'][-1]['phase'], 'after')
            report_path = results/'ccodec-identity.json'
            self.assertTrue(report_path.exists(), p.stderr + p.stdout)
            report = json.loads(report_path.read_text())
            adb_calls = [json.loads(line) for line in (root/'adb-calls.jsonl').read_text().splitlines()]
            return p.returncode, report, adb_calls

    def test_pass_receipt_and_explicit_distinction(self):
        code, report, calls = self.run_case('pass')
        self.assertEqual(code, 0)
        self.assertEqual(report['activeMediaApex'][0]['versionCode'], '12000')
        self.assertEqual(len(report['activeMediaApex']), 1)
        self.assertEqual(report['watchdogMultiplierProperty']['value'], '2')
        self.assertEqual(report['applicationFailureSnapshot']['status'], 'snapshot-not-emitted')
        self.assertFalse(report['fileHashes'][PATHS[1]]['observedInFailedApp'])
        self.assertEqual(report['mappingSnapshots'][0]['processStartTicks'], '321')
        self.assertEqual(report['mappingSnapshots'][0]['deletedMappingRows'], 1)
        self.assertTrue(report['fileHashes'][PATHS[0]]['observedInPostRunMaps'])
        self.assertFalse(report['fileHashes'][PATHS[1]]['observedInPostRunMaps'])
        self.assertNotIn('/data/user/private.so', str(report))
        self.assertGreater(calls.index(['shell','cat','/apex/apex-info-list.xml']),
                           max(i for i,c in enumerate(calls) if c[0]=='exec-out'))

    def test_host_pressure_preserves_acceptance_and_guest_calls(self):
        for scenario in ('pass', 'acceptance-failure'):
            normal = self.run_case(scenario)
            diagnostic = self.run_case(scenario, pressure=True)
            self.assertEqual(normal, diagnostic)

    def test_install_failure_stays_failure_with_or_without_diagnostic(self):
        for scenario in ('app-install-failure','test-install-failure'):
            with self.subTest(scenario=scenario):
                code, normal = self.run_case(scenario)
                diag_code, diagnostic = self.run_case(scenario, pressure=True)
                self.assertEqual(code, diag_code)
                self.assertEqual(normal, diagnostic[:-1])
                self.assertEqual(diagnostic[-1][:3], ['logcat','-b','system'])

    def test_failure_stays_failure(self):
        code, report, _ = self.run_case('acceptance-failure')
        self.assertEqual(code, 1)
        self.assertEqual(report['apexStatus'], 'matched')
        self.assertEqual(report['commandExitCode'], 1)
        self.assertEqual(report['applicationFailureSnapshot']['status'], 'matched')
        self.assertEqual(report['applicationFailureSnapshot']['elapsedStartMs'], 577021)
        self.assertTrue(report['fileHashes'][PATHS[1]]['observedInFailedApp'])

    def test_identity_failure_stays_non_gating(self):
        code, report, _ = self.run_case('collector-error')
        self.assertEqual(code, 0)
        self.assertEqual(report['status'], 'collector-failed')

    def test_cleanup_failed_prevents_any_new_guest_calls(self):
        code, report, calls = self.run_case('cleanup-failed')
        self.assertEqual(code, 1)
        self.assertEqual(report['status'], 'not-collected-no-cleanup-receipt')
        self.assertNotIn(['shell','cat','/apex/apex-info-list.xml'], calls)

    def test_stale_snapshot_not_attributed(self):
        code, report, _ = self.run_case('wrong-run')
        self.assertEqual(code, 1)
        self.assertEqual(report['applicationFailureSnapshot']['status'], 'run-report-unavailable-or-mismatched')
        self.assertFalse(report['fileHashes'][PATHS[1]]['observedInFailedApp'])

    def test_bad_xml_not_a_match(self):
        code, report, _ = self.run_case('invalid-xml')
        self.assertEqual(code, 0)
        self.assertEqual(report['apexStatus'], 'invalid-xml')

    def test_pid_reuse_not_a_mapped_match(self):
        code, report, _ = self.run_case('pid-reuse')
        self.assertEqual(code, 0)
        self.assertEqual(report['mappingSnapshots'][0]['status'], 'process-changed')
        self.assertNotIn(PATHS[0], report['fileHashes'])


class InstallWitness(unittest.TestCase):
    def test_bounded_structured_counts_only(self):
        mod = runpy.run_path(str(ROOT/'tests'/'recorder-install-witness.py'))
        def runner(command, **kwargs):
            self.assertEqual(command, mod['LOG_COMMAND'])
            self.assertEqual(kwargs['timeout'], 8)
            lines = ['org.androidcontrol.app integrity verification timed out'] * 101
            lines += ['unrelated secret test example'] * 201
            lines += ['org.androidcontrol.app.test integrity verification response']
            return subprocess.CompletedProcess(command, 0, '\n'.join(lines), '')
        receipt = mod['collect']('test-install', 9, runner)
        self.assertEqual(receipt['linesObserved'], 200)
        self.assertEqual(receipt['matches']['targetPackage'], 1)
        self.assertEqual(receipt['matches']['verificationTimeout'], 0)
        self.assertEqual(receipt['matches']['verificationResponse'], 1)
        self.assertNotIn('secret test', json.dumps(receipt))
        self.assertFalse(receipt['mediaStarted'])

    def test_timeout_remains_unavailable(self):
        mod = runpy.run_path(str(ROOT/'tests'/'recorder-install-witness.py'))
        def runner(command, **kwargs):
            raise subprocess.TimeoutExpired(command, kwargs['timeout'])
        receipt = mod['collect']('app-install', 7, runner)
        self.assertEqual(receipt['logStatus'], 'unavailable')
        self.assertEqual(receipt['installExitCode'], 7)
        self.assertNotIn('matches', receipt)


if __name__ == '__main__':
    unittest.main(verbosity=2)

