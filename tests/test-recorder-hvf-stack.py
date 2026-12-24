import importlib.util,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import subprocess
def load(name):
    s=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
h=load('recorder-hvf-stack');p=load('recorder-hvf-pressure')
REPORT='Analysis of sampling qemu-system-x86_64-headless (pid 345) every 10 milliseconds\nCall graph:\n  95 Thread_77\n    + 90 hv_vcpu_run (in Hypervisor) + 1\n  95 Thread_78\n    + 95 main (in qemu) + 1\nTotal number in stack\n  hv_vcpu_run\n'
def snapshot(u=10,tid=77,start=123):
    return {'status':'named-hvf-thread-unavailable','pid':345,'engine':'headless','startSeconds':start,'startMicros':456,'unreadableThreads':0,'listedThreads':2,'unnamedThreads':2,'otherNamedThreads':0,'threads':[],'anonymousThreads':[{'threadId':tid,'userTimeNs':u,'systemTimeNs':40,'runState':1},{'threadId':78,'userTimeNs':1000,'systemTimeNs':1000,'runState':1}]}
class Test(unittest.TestCase):
    def test_match(self):
        self.assertEqual(h.stack_ids(REPORT,345),{77});self.assertEqual(h.attest(REPORT,snapshot(),snapshot(),345)['tid'],77)
    def test_no_name_or_hotness(self):
        for bad in (REPORT.replace('hv_vcpu_run (','other_hv_vcpu_run ('),REPORT.replace('hv_vcpu_run (','not_hvf ('),REPORT.replace('pid 345','pid 346'),REPORT.replace('main (','qemu_hvf_cpu_thread_fn ('),REPORT.replace('Thread_78','Thread_77')):
            self.assertFalse(h.attest(bad,snapshot(),snapshot(),345))
    def test_identity_change(self):
        self.assertIsNone(h.attest(REPORT,snapshot(),snapshot(start=999),345))
        self.assertIsNone(h.attest(REPORT,snapshot(),snapshot(tid=99),345))
    def test_delta_and_missing(self):
        def result(x): return subprocess.CompletedProcess([],0,x,'')
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'probe';f.touch()
            responses=iter([result('List of devices attached\nemulator-5554\tdevice\n'),result('345\n'),result(json.dumps(snapshot(10))),result(json.dumps(snapshot(20))),result(json.dumps(snapshot(30,99))),result(json.dumps(snapshot(40)))])
            att=h.attest(REPORT,snapshot(),snapshot(),345)
            with patch.dict(os.environ,{'RECORDER_HVF_STACK_ATTESTATION':json.dumps(att)}),patch.object(p.platform,'system',return_value='Darwin'):
                reader=p.make_reader(f,runner=lambda *a,**k:next(responses))
            out=[reader() for _ in range(4)]
            self.assertEqual([x['stackAttestedCpuDelta']['status'] for x in out],['baseline','observed','unavailable','baseline'])
            self.assertEqual(out[1]['stackAttestedCpuDelta']['userDeltaNs'],10)
            self.assertNotIn('threadId',json.dumps(out))
if __name__=='__main__':unittest.main()
