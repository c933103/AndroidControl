from pathlib import Path
import ast
import json
import re
import yaml
base=Path('base/.github/workflows/recorder-media.yml').read_text()
now=Path('.github/workflows/recorder-media.yml').read_text()
w=yaml.load(now,Loader=yaml.BaseLoader)
old=yaml.load(base,Loader=yaml.BaseLoader)
branch='diagnostic/recorder32-hvf-ccodec-identity'
assert branch in w['on']['push']['branches']
assert set(w['on']['push']['branches']) - {branch} == set(old['on']['push']['branches'])
assert w['permissions']==old['permissions']=={'contents':'read'}
job=w['jobs']['installed-media']
matrix=job['strategy']['matrix']['include']
rows=[json.loads(m) for m in re.findall(r"'(\[.*?\])'",matrix)]
orig=[json.loads(m) for m in re.findall(r"'(\[.*?\])'",old['jobs']['installed-media']['strategy']['matrix']['include'])]
assert rows[1:]==orig
assert rows[0]==[{'api':35,'runner':'macos-15-intel','acceleration-options':'-accel on','application':'manager','artifact-suffix':'-ccodec-identity','mode':'integration'}]
assert matrix.index(branch)<matrix.index('diagnostic/recorder-aac-decode-832ac432')
emu=next(s['with'] for s in job['steps'] if 'android-emulator-runner@' in s.get('uses',''))
oldemu=next(s['with'] for s in old['jobs']['installed-media']['steps'] if 'android-emulator-runner@' in s.get('uses',''))
assert all(emu[k]==v for k,v in oldemu.items() if k!='emulator-build')
assert f"refs/heads/{branch}' && '16970787'" in emu['emulator-build']
upload=next(s for s in job['steps'] if 'upload-artifact@' in s.get('uses',''))
assert upload['if']=='always()' and upload['with']['path']=='recorder-media-results'
runner=Path('tests/run-recorder-media-checks.sh').read_text()
baseline=Path('base/tests/run-recorder-media-checks.sh').read_text()
assert runner.split('# Post-run only:',1)[0]==baseline.rsplit('exit "$status"',1)[0]
assert runner.rstrip().endswith('exit "$status"')
media=Path('manager/src/androidTest/java/org/androidcontrol/app/regression/RecorderMediaChecks.kt').read_text()
assert media.count('retainCodecMapsAfterFailure(report)') == 2
for p in (Path('tests/recorder-readiness-fixture/check.py'),Path('tests/recorder-ccodec-identity.py')):
    ast.parse(p.read_bytes())
print('PASS exact three normal integration lanes and existing KVM lane unchanged; dedicated API35 HVF build 16970787, full checks followed by identity, and artifact on failure')
