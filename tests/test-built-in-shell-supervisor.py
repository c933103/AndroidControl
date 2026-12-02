#!/usr/bin/env python3
"""Exercise the same POSIX supervisor shipped in the APK, using a host shell."""
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import time
import unittest


class SupervisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.helper = self.directory / "terminal-supervisor"
        source = Path(__file__).resolve().parent.parent / "manager/src/main/jni/built_in_shell.cpp"
        subprocess.run(
            ["c++", "-std=c++17", "-nostdinc++", "-Wall", "-Wextra", "-Werror",
             '-DBUILT_IN_SHELL_PROGRAM="/bin/sh"', str(source), "-o", str(self.helper)],
            check=True,
        )

    def start(self):
        process = subprocess.Popen(
            [self.helper, str(os.getpid())],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        self.addCleanup(self.close, process)
        return process

    @staticmethod
    def close(process):
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)
        if process.stdin:
            process.stdin.close()
        if process.stdout:
            process.stdout.close()

    @staticmethod
    def send(process, script):
        process.stdin.write(script.encode())
        process.stdin.flush()

    @staticmethod
    def read_ready(process):
        with selectors.DefaultSelector() as sel:
            sel.register(process.stdout, selectors.EVENT_READ)
            if not sel.select(4):
                raise AssertionError("Timed out waiting for shell output")
            if process.stdout.readline().strip() != b"ready":
                raise AssertionError("Missing ready marker")

    def test_stop_kills_a_quiet_forked_command(self):
        marker = self.directory / "leaked"
        process = self.start()
        self.send(process, f"sh -c 'echo ready; sleep 1; echo leak > {marker}; sleep 10'\n")
        self.read_ready(process)
        process.terminate()  # The Android service uses Process.destroy(), which sends SIGTERM.
        process.wait(timeout=4)
        self.assertEqual(process.stdout.read(), b"")
        time.sleep(1.15)
        self.assertFalse(marker.exists())

    def test_exit_cleans_up_background_children(self):
        marker = self.directory / "leaked"
        process = self.start()
        self.send(process, f"(sleep 1; echo leak > {marker}) &\necho ready\nexit\n")
        self.read_ready(process)
        process.wait(timeout=4)
        self.assertEqual(process.stdout.read(), b"")
        time.sleep(1.15)
        self.assertFalse(marker.exists())

    def test_service_death_cleans_up_ordinary_children(self):
        marker = self.directory / "leaked"
        parent_script = (
            "import os, subprocess, sys; "
            "p = subprocess.Popen([sys.argv[1], str(os.getpid())], stdin=subprocess.PIPE); "
            "p.stdin.write(sys.argv[2].encode()); p.stdin.flush(); p.wait()"
        )
        parent = subprocess.Popen(
            [sys.executable, "-c", parent_script, str(self.helper),
             f"sh -c 'echo ready; sleep 1; echo leak > {marker}; sleep 10'\n"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )
        self.addCleanup(self.close, parent)
        self.read_ready(parent)
        os.kill(parent.pid, signal.SIGKILL)
        parent.wait(timeout=4)
        self.assertEqual(parent.stdout.read(), b"")
        time.sleep(1.15)
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
