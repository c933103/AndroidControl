"""Host checks for evidence collection; never invoke ADB from this fixture."""
import contextlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("guest_trace", ROOT / "recorder-guest-trace.py")
guest_trace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guest_trace)
TRACE = bytes(range(128))


def response(out=b"", rc=0):
    return subprocess.CompletedProcess([], rc, out, b"")


@contextlib.contextmanager
def cwd(path):
    old = Path.cwd()
    try:
        os.chdir(path)
        yield
    finally:
        os.chdir(old)


class TraceTests(unittest.TestCase):
    def test_exact_guest(self):
        for raw, expected in [
            (f"1\n{guest_trace.FINGERPRINT}\n0\n", True),
            (f"1\n{guest_trace.FINGERPRINT}\n0-1\n", False),
            (f"0\n{guest_trace.FINGERPRINT}\n0\n", False),
            ("1\nother\n0\n", False),
        ]:
            with patch.object(guest_trace, "shell", return_value=response(raw.encode())):
                self.assertEqual(guest_trace.current_identity(), expected)

    def test_start_requires_one_successful_pid(self):
        path = "/data/misc/perfetto-traces/recorder-test.pftrace"
        for out, rc, pid in [(b"901\n", 0, 901), (b"901\n902\n", 0, None), (b"0\n", 0, None), (b"901\n", 1, None)]:
            receipt = {}
            with patch.object(guest_trace, "shell", return_value=response(out, rc)) as mocked:
                self.assertEqual(guest_trace.start(path, receipt), pid)
                self.assertEqual(receipt["startReturncode"], rc)
                self.assertIn("--background-wait", mocked.call_args.args[0])
                self.assertEqual(mocked.call_args.kwargs["payload"], guest_trace.CONFIG)

    def test_stop_attests_identity_and_checks_close_before_transfer(self):
        path = "/data/misc/perfetto-traces/recorder-test.pftrace"
        for kind, n, payload, wanted in (
            ("signalled", b"128\n", TRACE, "captured-unparsed"),
            ("ended", b"1\n", TRACE, "trace-size-unverified"),
            ("ended", b"128\n", b"partial", "trace-copy-incomplete"),
        ):
            with tempfile.TemporaryDirectory() as t, cwd(t):
                guest_trace.RESULTS.mkdir()
                receipt = {}
                with patch.object(guest_trace, "shell", side_effect=[
                    response(kind.encode()), response(b"ended\n"), response(n),
                ]) as sh, patch.object(guest_trace, "adb", return_value=response(payload)) as read:
                    self.assertEqual(guest_trace.stop_and_save(901, path, receipt), wanted)
                    self.assertIn("/proc/901/cmdline", sh.call_args_list[0].args[0])
                    self.assertIn(path, sh.call_args_list[0].args[0])
                    self.assertIn("stat", sh.call_args_list[2].args[0])
                    self.assertEqual(read.called, wanted != "trace-size-unverified")
                trace = guest_trace.RESULTS / "guest-sched.perfetto-trace"
                self.assertEqual(trace.exists(), wanted == "captured-unparsed")
                if trace.exists():
                    self.assertEqual(trace.read_bytes(), TRACE)

    def test_original_result_is_independent(self):
        status = guest_trace.RESULTS / "guest-trace-status.json"
        command = [sys.executable, "-c", "raise SystemExit(7)"]
        with tempfile.TemporaryDirectory() as t, cwd(t):
            with patch.object(guest_trace, "current_identity", return_value=False), patch.object(guest_trace, "shell") as sh:
                self.assertEqual(guest_trace.run(command), 7)
                sh.assert_not_called()
                self.assertEqual(json.loads(status.read_text())["status"], "guest-not-verified")
            with patch.object(guest_trace, "current_identity", return_value=True), patch.object(
                guest_trace, "start", side_effect=subprocess.TimeoutExpired("perfetto", 24)
            ), patch.object(guest_trace, "shell", return_value=response()) as sh:
                self.assertEqual(guest_trace.run(command), 7)
                self.assertTrue(sh.call_args.args[0].startswith("rm -f /data/misc/perfetto-traces/recorder-"))
                report = json.loads(status.read_text())
                self.assertEqual(report["status"], "trace-unavailable")
                self.assertEqual(report["originalExitCode"], 7)


if __name__ == "__main__":
    unittest.main()
