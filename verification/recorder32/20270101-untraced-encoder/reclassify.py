"""Reclassify archived synthetic guest status streams with two exact host readers.
No adb call, guest rerun, or change to a hosted test result. Python 3.10+.
Run with old.py, fixed.py and the five numbered artifact ZIPs listed below.
"""
import hashlib,importlib.util,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
assert __debug__
inputs=[
    (18398243048,'ff02c1e2bfc814fbc13b2bd9c4be5f7ce236e7ea9302cc31c0de3540d61e5ec8','missing-or-invalid-terminal'),
    (18397742955,'68e8b12fe6b989d33e6ad6eaae636a0b6b3d3fff39a7ee4b20211cfa41475d5d','terminal-fail'),
    (18398731149,'3065abb841845edb17a9e453ebde0f6a9855872fea2871f7e69baab6add99d41','terminal-pass'),
    (18398337251,'78bd07edfa57c1ed64832e98392d53eba3a1906687346fe48680312516c85de9','terminal-pass'),
    (18401281902,'4e790193c5b055275bc00e4885759d658e977e766270eb5edd10f33fd8c5c08f','terminal-fail')]
def reader(name,blob_id):
    p=Path(name+'.py')
    raw=p.read_bytes()
    assert hashlib.sha1(('blob '+str(len(raw))+'\0').encode()+raw).hexdigest()==blob_id
    spec=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def play(m,stream,receipt):
    args=['recorder-command.py','org.androidcontrol.app','integration',
          'org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation']
    real=subprocess.Popen
    def spawn(cmd,**kwargs):
        assert cmd[10]==receipt['nonce']
        return real([sys.executable,'-c','import sys;sys.stdout.buffer.write(open("stream.bin","rb").read())'],**kwargs)
    with tempfile.TemporaryDirectory() as directory:
        original=os.getcwd()
        try:
            os.chdir(directory)
            Path('recorder-media-results').mkdir()
            Path('stream.bin').write_bytes(stream)
            with patch.object(m.uuid,'uuid4') as fake, patch.object(m.subprocess,'Popen',spawn), patch.object(m,'cleanup',return_value=receipt['cleanup']),patch.object(m.sys,'argv',args):
                fake.return_value.hex=receipt['nonce']
                code=m.main()
            result=json.loads(Path('recorder-media-results/media-command.json').read_text())
            for k in ['pid','commandNativeExitCode','commandExitCode','exitCode','finalPassVerified','timedOut']:
                assert result[k]==receipt[k],k
            assert code==receipt['exitCode'] and result['totalCeilingAdhered']
            return result['outcome']
        finally:
            os.chdir(original)

old=reader('old','1b9bd70c65c92d878a71d1c8053a8131d39c148c')
fixed=reader('fixed','8564c67018eb1fa9735154f6654ef0a278d06d2c')
for artifact,digest,expected in inputs:
    path=Path(str(artifact)+'.zip')
    assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
        stream=z.read('arm/instrumentation.txt')
        cmd=json.loads(z.read('arm/media-command.json'))
        rep=json.loads(z.read('arm/report.json'))
        assert cmd['nonce']==rep['runNonce'] and cmd['pid']==rep['pid']
        assert cmd['commandNativeExitCode']==0 and cmd['cleanup']=='stopped-and-absent'
        assert not cmd['timedOut'] and cmd['totalCeilingAdhered']
        assert [cmd[k] for k in ('startupSeconds','executionSeconds','workCeilingSeconds','totalCeilingSeconds')]==[180,180,360,370]
        assert (rep.get('passed') is True)==(expected=='terminal-pass')
        if expected=='terminal-pass':assert len(rep['cases'])==11
        if expected=='terminal-fail':assert rep['passed'] is False and rep['cases']==[]
        before=play(old,stream,cmd)
        after=play(fixed,stream,cmd)
        assert before==cmd['outcome'] and after==expected
        print(artifact,before,after,cmd['exitCode'])
