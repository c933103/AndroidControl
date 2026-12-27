import importlib.util, json, subprocess, sys, tempfile, unittest, hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent
from qualify_anr_timeline import read_json
def load(path):
    spec=importlib.util.spec_from_file_location(path.stem,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
old=load(ROOT/'collect-recorder-anr.py');candidate=load(ROOT/'collect-recorder-anr-candidate.py')
def perform(module, wire, evidence=None, cat_success=True):
    base=json.loads((ROOT/'wire/short.json').read_bytes())
    if evidence is None:
        evidence={k:base[k] for k in ('package','pid','startedMs','observedThroughMs')}
        evidence['result']='matched'
        evidence['records']=[{k:base[k] for k in ('package','pid','timestampMs','reason')}]
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);(root/'app-exit-info.json').write_text(json.dumps(evidence))
        def exec_mock(args, **kwargs):
            if args[:4]==['adb','shell','am','instrument']:
                assert args==['adb','shell','am','instrument','-w','-e','anr_pid',str(base['pid']),
                    '-e','anr_started',str(base['startedMs']),'-e','anr_observed',str(base['observedThroughMs']),
                    '-e','anr_timestamp',str(base['timestampMs']),base['package']+'.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation']
                assert kwargs['timeout']==60
                return subprocess.CompletedProcess(args,0)
            assert args==['adb','exec-out','run-as',base['package'],'cat','cache/recorder-media/anr-threads.json']
            assert kwargs['timeout']==10 and kwargs['check']
            if not cat_success: raise subprocess.CalledProcessError(1,args)
            return subprocess.CompletedProcess(args,0,stdout=wire,stderr=b'')
        with patch.object(module,'ROOT',root),patch.object(module.subprocess,'run',side_effect=exec_mock) as run,patch.object(sys,'argv',['collector']):
            module.main()
        f=root/'anr-threads.json';receipt=json.loads((root/'anr-diagnostic.json').read_text())
        data=f.read_bytes() if f.exists() else None
        analysis=None
        if f.exists():
            try: analysis=read_json(f)
            except ValueError: pass
        return receipt,data,analysis,run.call_count
class Tests(unittest.TestCase):
    def test_actual_serializer_results(self):
        for f in sorted((ROOT/'wire').glob('*.json')):
            with self.subTest(name=f.stem):
                wire=f.read_bytes();a,was,legacy,n=perform(old,wire);b,now,parsed,m=perform(candidate,wire)
                self.assertEqual(a,b);self.assertEqual(n,m);self.assertEqual(n,2)
                self.assertEqual(json.loads(was),json.loads(wire))
                self.assertEqual(now,wire);self.assertEqual(parsed,json.loads(wire))
                if f.stem=='multibyte':
                    self.assertIsNone(legacy)
                    self.assertGreater(len(was),65536)
                else: self.assertEqual(legacy,parsed)
                print(f'{f.stem}\t{len(wire)}\t{len(was)}\t{len(now)}\t{legacy is not None}')
    def test_exact_bound(self):
        wire=(ROOT/'wire/short.json').read_bytes();exact=wire+b' '*(65536-len(wire))
        self.assertEqual(perform(candidate,exact)[1],exact)
    def test_above_bound(self):
        wire=(ROOT/'wire/short.json').read_bytes();big=wire+b' '*(65537-len(wire))
        for m in old,candidate:
            r,a,_,_=perform(m,big);self.assertEqual(r['result'],'diagnostic-unavailable');self.assertIsNone(a)
    def test_wrong_identity(self):
        p=json.loads((ROOT/'wire/short.json').read_bytes());p['pid']+=1
        for m in old,candidate:
            r,a,_,_=perform(m,json.dumps(p).encode());self.assertEqual(r['result'],'diagnostic-unavailable');self.assertIsNone(a)
    def test_malformed(self):
        for m in old,candidate:
            r,a,_,_=perform(m,b'{');self.assertEqual(r['result'],'diagnostic-unavailable');self.assertIsNone(a)
    def test_non_utf8(self):
        r,a,_,_=perform(candidate,b'\xff');self.assertEqual(r['result'],'diagnostic-unavailable');self.assertIsNone(a)
    def test_adb_failure(self):
        for m in old,candidate:
            r,a,_,_=perform(m,b'',cat_success=False);self.assertEqual(r['result'],'diagnostic-unavailable');self.assertIsNone(a)
    def test_not_applicable(self):
        for m in old,candidate:
            r,a,_,calls=perform(m,b'',evidence={'result':'no-match'});self.assertEqual(r['result'],'not-applicable');self.assertIsNone(a);self.assertEqual(calls,0)
if __name__=='__main__':unittest.main(verbosity=2)
