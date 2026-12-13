import tempfile, unittest
from pathlib import Path
from unittest.mock import Mock
from receiver import analyse

class ReceiverTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name)
        (self.path / "guest-sched.perfetto-trace").write_bytes(b"synthetic")
        self.rd = Mock()
        self.rd.verify_receipts.return_value = {"captureStatus":"parsed"}
        self.e = {"switch":[(0,0,7,0), (30,0,9,0)], "wake":[],
                  "recv":[(25,7,14)], "binder":[(10,2,14,5,7,0)]}
        self.owners = {7:{5}}
        self.rd.read_trace.return_value = (self.e,self.owners)
        self.rd.classify.return_value = {"runnable":14,"running":1}

    def run_read(self):
        return analyse(self.rd,self.path,5,26,2)

    def test_reconciles(self):
        r=self.run_read()["targets"][5]
        self.assertEqual(r["medianNs"],15)
        self.assertEqual(r["maxIntervalNs"],{"duration":15,"runnable":14,"running":1})
        self.rd.classify.assert_called_once_with((10,25), self.e["switch"], [], 7)

    def test_reject_reused_id(self):
        self.e["binder"].append((27,8,14,9,0,0))
        self.assertEqual(self.run_read()["excluded"],{"nonunique-or-no-delivery":1})

    def test_reject_unverified_target(self):
        self.owners[7].add(8)
        self.assertEqual(self.run_read()["excluded"],{"receiver-process-unverified":1})

    def test_reject_wrong_receiving_thread(self):
        self.e["binder"][0]=(10,2,14,5,6,0)
        self.assertEqual(self.run_read()["excluded"],{"out-of-window-or-thread-mismatch":1})

    def test_reject_loss(self):
        self.rd.verify_receipts.return_value={"captureStatus":"partial-or-unverified"}
        with self.assertRaisesRegex(ValueError,"unverified capture"):
            self.run_read()

if __name__=="__main__":unittest.main()
