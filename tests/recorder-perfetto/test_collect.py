# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import collect

class Collect(unittest.TestCase):
    def test_optional_setup_failure_still_checks_instrumentation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(collect, 'shell', side_effect=OSError), patch.object(collect, 'run_instrumentation', return_value=7) as test:
                self.assertEqual(collect.collect(root,['adb','test']),7)
                test.assert_called_once_with(['adb','test'],root/'media-command.json')
            summary = json.loads((root/'recorder-queue-scheduling.json').read_text())
            self.assertEqual(summary['status'],'unavailable')
            self.assertEqual(set(summary),{'stage','status','serializer'})
    def test_exit_status_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'media-command.json'
            with patch.object(collect.subprocess,'run',return_value=subprocess.CompletedProcess([],4)) as cmd:
                self.assertEqual(collect.run_instrumentation(['adb','fixture'],p),4)
                cmd.assert_called_once_with(['adb','fixture'],timeout=180)
            self.assertEqual(json.loads(p.read_text()),{'exitCode':4,'timedOut':False})
    def test_schema_cannot_export_arbitrary_strings(self):
        self.assertRaises(ValueError,collect.parse_summary,"unexpected\nrow\n")
        header = ",".join(sorted(collect.COLUMNS))
        self.assertRaises(ValueError,collect.parse_summary,header+"\n"+",".join(["host-private"]*len(collect.COLUMNS)))
        self.assertEqual(len(collect.parse_summary(header+"\n"+",".join(["0"]*len(collect.COLUMNS)))),1)

if __name__ == "__main__":
    unittest.main()
