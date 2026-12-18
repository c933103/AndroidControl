import importlib.util
from pathlib import Path
import subprocess
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("clock_anchor", HERE / "clock-anchor.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
exe = str(HERE / "guest-clock")
py = [sys.executable, "-c"]

class Test(unittest.TestCase):
    def test_causal_local_anchors(self):
        start = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        got = m.collect([exe], max_rtt_ns=500_000_000)
        end = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        self.assertEqual(len(got), 5)
        self.assertEqual(len({s["requestNonce"] for s in got}), 5)
        self.assertTrue(all(start <= s["guestBoottimeNs"] <= end for s in got))
        self.assertTrue(all(s["hostSendNs"] < s["hostReplyNs"] for s in got))
    def test_guest_rejects_non_nonce(self):
        for bad in ("", "G" * 32, "a" * 31, "a" * 33):
            self.assertNotEqual(subprocess.run([exe, bad], capture_output=True).returncode, 0)
    def test_stale_reply(self):
        self.assertEqual(m.collect(py + ["print('boottime-v1 ' + '0'*32 + ' 1000000000')"], attempts=1), [])
    def test_malformed_reply(self):
        self.assertEqual(m.collect(py + ["import sys; print('banner\\nboottime-v1',sys.argv[-1],1000000000)"], attempts=1), [])
    def test_failed_call(self):
        self.assertEqual(m.collect(py + ["raise SystemExit(2)"], attempts=1), [])
    def test_timeout(self):
        self.assertEqual(m.collect(py + ["import time; time.sleep(0.1)"], attempts=1, timeout=0.04), [])
    def test_over_budget(self):
        self.assertEqual(m.collect([exe], attempts=1, max_rtt_ns=1), [])
    def test_reject_zero_attempts(self):
        with self.assertRaises(ValueError):
            m.collect([exe], attempts=0)

if __name__ == "__main__":
    unittest.main()
