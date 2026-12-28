from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
from unittest import TestCase,main,mock

spec=spec_from_file_location("precommand",Path(__file__).with_name("recorder-precommand-trace.py"))
m=module_from_spec(spec);spec.loader.exec_module(m)

class PrecommandTests(TestCase):
    def test_guest_clock_not_host_sleep(self):
        rec={}
        with mock.patch.object(m,"boot_ns",side_effect=[0,3_000_000_000,12_000_000_000]),mock.patch.object(m.time,"sleep") as sleep,mock.patch.object(m.time,"monotonic_ns",side_effect=[0,0,1]):
            m.observed_idle(rec)
        self.assertEqual(sleep.call_count,2)
        self.assertEqual(rec["precommand_guest_duration_ns"],12_000_000_000)
        self.assertTrue(rec["precommand_idle_qualified"])
    def test_guest_clock_stalls_bounded(self):
        rec={}
        with mock.patch.object(m,"boot_ns",return_value=100_000_000),mock.patch.object(m.time,"sleep"),mock.patch.object(m.time,"monotonic_ns",side_effect=[0,0,66_000_000_000]):
            with self.assertRaisesRegex(ValueError,"insufficient"):
                m.observed_idle(rec)
        self.assertNotIn("precommand_idle_qualified",rec)
    def test_regression_not_qualified(self):
        rec={}
        with mock.patch.object(m,"boot_ns",side_effect=[20_000_000,10_000_000]),mock.patch.object(m.time,"sleep"),mock.patch.object(m.time,"monotonic_ns",return_value=0):
            with self.assertRaisesRegex(ValueError,"regressed"):
                m.observed_idle(rec)
        self.assertNotIn("precommand_idle_qualified",rec)
    def test_guard_rejects_nonhosted(self):
        with mock.patch.dict(m.os.environ,{},clear=True),mock.patch.object(m,"adb") as adb:
            with self.assertRaisesRegex(ValueError,"qualified disposable"):
                m.safe_start([])
            adb.assert_not_called()
if __name__=='__main__':main()
