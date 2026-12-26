import importlib.util,json,os,pathlib,subprocess,tempfile,unittest,time
from unittest.mock import patch
p=pathlib.Path(__file__).with_name('recorder-post-replay-trace.py')
spec=importlib.util.spec_from_file_location('replay',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def scenario(self,kind,status=1):
  with tempfile.TemporaryDirectory() as temp:
   root=pathlib.Path(temp)/'recorder-media-results';root.mkdir()
   old={'nonce':'a'*32,'pid':101,'cleanup':'stopped-and-absent','totalCeilingAdhered':True,'exitCode':status}
   if kind=='badcleanup':old['cleanup']='unknown'
   (root/'media-command.json').write_text(json.dumps(old))
   (root/'report.json').write_text(json.dumps({'runNonce':'a'*32,'pid':101,'passed':status==0}))
   (root/'original-exit.txt').write_text(str(status))
   (root/'emulator-launch-start.txt').write_text(str(int(time.time())-(1600 if kind=='budget' else 1)))
   saved={x.name:x.read_bytes() for x in root.iterdir()}
   called=[]
   def runner(argv,**kw):
    called.append(argv)
    if argv[0]=='python3':
     if kind=='timeout':raise subprocess.TimeoutExpired(argv,450)
     replay_root=pathlib.Path(kw['cwd'])/'recorder-media-results'
     new={**old,'nonce':'b'*32,'pid':202,'exitCode':0}
     (replay_root/'media-command.json').write_text(json.dumps(new))
     trace=replay_root/'guest-scheduler-binder.pftrace';trace.write_bytes(b'fixture trace')
     (replay_root/'guest-scheduler-binder.json').write_text(json.dumps({'trace_started':True,'trace_stop_verified':True,'pull_verified':True,'original_exit':0,'trace_sha256':m.sha(trace) if kind!='badtrace' else 'x','trace_bytes':trace.stat().st_size}))
     return subprocess.CompletedProcess(argv,0)
    assert argv[:3]==['adb','exec-out','run-as']
    kw['stdout'].write(json.dumps({'runNonce':'a'*32 if kind=='stale' else 'b'*32,'pid':101 if kind=='stale' else 202,'passed':True}).encode())
    return subprocess.CompletedProcess(argv,0)
   with patch.dict(os.environ,m.SCOPE,clear=True),patch.object(m.subprocess,'run',runner):m.run(pathlib.Path('/fake/trace-helper.py'),root)
   self.assertEqual(saved,{name:(root/name).read_bytes() for name in saved})
   if kind in ('badcleanup','budget'):
    self.assertFalse(called);self.assertTrue((root/'post-replay-skipped.json').exists());return
   rec=json.loads((root/'post-replay-trace/post-replay-result.json').read_text())
   self.assertEqual(rec['originalExit'],status)
   self.assertEqual(rec['qualified'],kind=='valid')
   if kind=='valid':self.assertEqual(rec['replayNonce'],'b'*32)
   else:self.assertFalse((root/'post-replay-trace/report.json').exists())
 def test_valid_original_failure(self):self.scenario('valid',1)
 def test_valid_original_success(self):self.scenario('valid',0)
 def test_timeout(self):self.scenario('timeout')
 def test_stale_report(self):self.scenario('stale')
 def test_digest_mismatch(self):self.scenario('badtrace')
 def test_no_qualified_cleanup(self):self.scenario('badcleanup')
 def test_insufficient_budget(self):self.scenario('budget')
 def test_outside_scope(self):
  with patch.dict(os.environ,{},clear=True),patch.object(m.subprocess,'run',side_effect=AssertionError('no external action')):self.assertRaises(ValueError,m.run,pathlib.Path('/fake'))
if __name__=='__main__':unittest.main()
