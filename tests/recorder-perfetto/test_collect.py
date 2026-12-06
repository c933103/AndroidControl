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
    def test_analyze_failure_classifies_processor_without_raw_trace_or_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            values = {
                ('adb', 'shell', 'getprop', 'ro.kernel.qemu'): b'1',
                ('adb', 'shell', 'getprop', 'ro.build.version.sdk'): b'35',
            }
            def respond(*args, **kw):
                if args in values:
                    return values[args]
                if args[0] == 'curl':
                    Path(args[-1]).write_bytes(b'fake binary')
                    return b''
                if args[:3] == ('adb','shell','stat'):
                    return b'8'
                if args[:2] == ('adb','pull'):
                    Path(args[-1]).write_bytes(b'raw-test')
                    return b''
                if Path(args[0]).name == 'trace_processor_shell':
                    raise subprocess.CalledProcessError(2,args,stderr=b'host-private')
                return b''
            with patch.object(collect, 'shell', side_effect=respond), \
                 patch.object(collect.sys,'platform','darwin'), \
                 patch.object(collect.os,'uname',return_value=type('Host', (), {'machine':'x86_64'})()), \
                 patch.object(collect,'PROCESSOR_SHA256',collect.hashlib.sha256(b'fake binary').hexdigest()), \
                 patch.object(collect.time,'sleep'), \
                 patch.object(collect,'run_instrumentation',return_value=7) as test:
                self.assertEqual(collect.collect(root,['adb','test']),7)
                test.assert_called_once()
            diag = json.loads((root/'recorder-queue-scheduling.json').read_text())
            self.assertEqual(diag, {'stage':'processor_query','status':'unavailable',
                                    'serializer':1,'failure_kind':'command_failed','exit_code':2})
            self.assertEqual([x.name for x in root.iterdir()], ['recorder-queue-scheduling.json'])

    def test_perfetto_include_prefix_preserves_data_and_empty_result(self):
        columns = ('wall_ns', 'running_ns', 'runnable_ns', 'sleeping_ns', 'other_ns',
                   'uncovered_ns', 'invalid_coverage', 'caller_binder_count',
                   'process_peer_binder_count')
        header = ",".join(f'"{c}"' for c in columns) + "\n"
        row = "2000000,0,0,0,0,2000000,0,0,0\n"
        self.assertEqual(collect.parse_summary("\n" + header), [])
        self.assertEqual(collect.parse_summary("\n" + header + row)[0]["wall_ns"], 2000000)
        self.assertEqual(collect.parse_summary("\r\n" + header + row)[0]["uncovered_ns"], 2000000)
        self.assertRaises(ValueError, collect.parse_summary, "\n\n" + header)
        self.assertRaises(ValueError, collect.parse_summary, header.rstrip() + ',"wall_ns"\n')

    def test_schema_cannot_export_arbitrary_strings(self):
        self.assertRaises(ValueError,collect.parse_summary,"unexpected\nrow\n")
        header = ",".join(sorted(collect.COLUMNS))
        self.assertRaises(ValueError,collect.parse_summary,header+"\n"+",".join(["host-private"]*len(collect.COLUMNS)))
        self.assertEqual(len(collect.parse_summary(header+"\n"+",".join(["0"]*len(collect.COLUMNS)))),1)

if __name__ == "__main__":
    unittest.main()
