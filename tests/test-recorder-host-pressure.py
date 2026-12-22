#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('recorder-host-pressure.py')
spec = importlib.util.spec_from_file_location('hostpressure', SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class Pressure(unittest.TestCase):
    def test_child_failure_retained_and_bounds(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'out.json'
            calls = iter(range(100))
            def factory():
                return lambda: {'idle': next(calls)}, 'mock'
            rc = mod.run([sys.executable, '-c', 'import time; time.sleep(.15); raise SystemExit(7)'],
                         p, reader_factory=factory, interval=.01, max_samples=4)
            data = json.loads(p.read_text())
            self.assertEqual(rc, 7)
            self.assertEqual(data['commandExitCode'], 7)
            self.assertEqual([x['phase'] for x in data['samples']], ['before','running','running','after'])
            ns = [x['hostMonotonicNs'] for x in data['samples']]
            self.assertEqual(ns, sorted(ns))
            self.assertTrue(all(x['cpuStatus'] == 'observed' for x in data['samples']))

    def test_missing_counter_is_not_child_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'out.json'
            def factory():
                raise OSError('unavailable')
            rc = mod.run([sys.executable, '-c', 'pass'], p, reader_factory=factory, interval=.01)
            data = json.loads(p.read_text())
            self.assertEqual(rc, 0)
            self.assertEqual(data['counterSource'], 'unavailable')
            self.assertTrue(all(x['cpuStatus']=='unavailable' and x['cpuTicks'] is None for x in data['samples']))

    def test_real_aggregate_counter_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'out.json'
            r = subprocess.run([sys.executable, str(SCRIPT), '--out', str(p), '--',
                                sys.executable, '-c', 'raise SystemExit(3)'])
            self.assertEqual(r.returncode, 3)
            data = json.loads(p.read_text())
            self.assertEqual(data['commandExitCode'], 3)
            self.assertEqual(data['samples'][0]['phase'], 'before')
            self.assertEqual(data['samples'][-1]['phase'], 'after')
            if sys.platform.startswith('linux') or sys.platform == 'darwin':
                self.assertTrue(all(s['cpuStatus']=='observed' for s in data['samples']))

    def test_output_failure_preserves_child_status(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'parent'
            p.write_text('not a directory')
            self.assertEqual(mod.run([sys.executable, '-c', 'raise SystemExit(4)'], p/'out.json'), 4)

    def test_per_sample_failure_retains_no_raw_error(self):
        def bad():
            raise OSError('sensitive arbitrary message')
        s = mod.sample(bad,'running')
        self.assertEqual(s['cpuStatus'], 'unavailable')
        self.assertNotIn('sensitive',json.dumps(s))

if __name__ == '__main__':
    unittest.main()
