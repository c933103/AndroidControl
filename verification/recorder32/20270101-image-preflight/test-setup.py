"""Test only the bounded image-preparation step, without Android, a service or a network."""
import hashlib,json,os,pathlib,subprocess,tempfile,yaml
from pathlib import Path
assert __debug__
workflow=Path('.github/workflows/recorder-precommand-scheduler.yml').read_bytes()
doc=yaml.safe_load(workflow)
steps=doc['jobs']['paired']['steps']
assert doc['permissions']=={'contents':'read','actions':'read'}
assert doc['jobs']['paired']['timeout-minutes']==55
assert doc['jobs']['paired']['strategy']['matrix']['include']==[{'runner':'macos-26-intel','cpu':1,'trace':'0','gpu':'swiftshader'}]
idx,=[i for i,q in enumerate(steps) if q.get('id')=='arm']
step=steps[idx-1]
assert step['timeout-minutes']==6 and step['if']=="runner.os == 'macOS'"
assert steps[idx]['timeout-minutes']==35
i=workflow.index(b'    - name: Bound stable API 35 image')
j=workflow.index(b'    - name: Run one matched fresh guest',i)
assert hashlib.sha256(workflow[:i]+workflow[j:]).hexdigest()=='9fe252aa296e1bd5805e85052a5a6a19d269422c9433841d800c34ca49f7ca03'
shell=step['run']
assert shell.count('proc.wait(timeout=300)')==1
subprocess.run(['bash','-n'],input=shell,text=True,check=True)
# Use only a stand-in with the same command interface. No output or real SDK access.
stub="""#!/bin/sh
set -eu
test "$#" = 3 && test "$1" = '--install' && test "$2" = 'system-images;android-35;google_apis;x86_64' && test "$3" = '--channel=0' || exit 3
! read anything || exit 4
echo hidden-stdout
echo hidden-stderr >&2
touch called
dir="$ANDROID_HOME/system-images/android-35/google_apis/x86_64"
mkdir -p "$dir"
"""
cases=[
    ('existing', 'exit 1', 'already-present-rev9'),
    ('no-tool', '', 'no-sdkmanager'),
    ('success', 'echo Pkg.Revision=9 > "$dir/source.properties"; echo ok > "$dir/system.img"', 'installed-rev9'),
    ('timeout', 'sleep 30', 'installation-timeout'),
    ('failure','exit 4','installer-nonzero'),
    ('missing','exit 0','missing-or-wrong-revision'),
    ('stale','echo Pkg.Revision=8 > "$dir/source.properties"; echo ok > "$dir/system.img"','missing-or-wrong-revision'),
    ('empty','echo Pkg.Revision=9 > "$dir/source.properties"; touch "$dir/system.img"','missing-or-wrong-revision'),
    ('duplicate','printf "Pkg.Revision=9\\nPkg.Revision=9\\n" > "$dir/source.properties"; echo ok > "$dir/system.img"','missing-or-wrong-revision')]
for name,action,expect in cases:
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        (root/'pair').mkdir()
        if name=='existing':
            path=root/'system-images/android-35/google_apis/x86_64'
            path.mkdir(parents=True)
            (path/'source.properties').write_text('Pkg.Revision=9')
            (path/'system.img').write_bytes(b'ok')
        if name!='no-tool':
            tool=root/'cmdline-tools/latest/bin/sdkmanager'
            tool.parent.mkdir(parents=True)
            tool.write_text(stub+action+'\n')
            tool.chmod(0o700)
        cmd=shell.replace('proc.wait(timeout=300)','proc.wait(timeout=0.4)') if name=='timeout' else shell
        result=subprocess.run(['bash','-euc',cmd],timeout=10,cwd=d,env={'PATH':os.environ['PATH'],'ANDROID_HOME':d},capture_output=True)
        assert result.returncode==(0 if expect.endswith('rev9') else 1),name
        assert b'hidden' not in result.stdout+result.stderr
        receipt=json.loads((root/'pair/image-setup.json').read_text())
        assert receipt['stage']==expect and set(receipt)=={'stage','seconds'} and receipt['seconds']>=0,name
        assert (root/'called').exists()==(name not in ['no-tool','existing'])
        print('PASS',name,expect)
