#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import runpy
import unittest

module = runpy.run_path(str(Path(__file__).with_name('recorder-launch-events.py')))
RUNNER = module['RUNNERS'][0]
START = f'1760000000.100000  700  701 I am_proc_start: [0,44,10213,org.androidcontrol.app,added application,org.androidcontrol.app]\n'
DEATH = '1760000000.200000  700  701 I am_proc_died: [0,44,org.androidcontrol.app,0,2]\n'
KILL = '1760000000.170000  700  701 I am_kill: [0,44,org.androidcontrol.app,0,stop org.androidcontrol.app due to force stop,1000]\n'


def correlate(lines, **kwargs):
    options = dict(begin_us=1760000000010000, before_cleanup_us=1760000000300000,
                   user=0, uid=10213, runner=RUNNER, capture_complete=True)
    return module['correlate'](lines, **(options | kwargs))


class RecorderEvents(unittest.TestCase):
    def test_crash_before_marker(self):
        self.assertEqual(correlate(START + DEATH), dict(schema=1, status='candidate-died-before-cleanup',
                         pid=44, elapsedMicros=100000, killEventObserved=False))

    def test_positive_control_alive_until_cleanup(self):
        for when in ('300000', '400000'):
            self.assertEqual(correlate(START + DEATH.replace('200000', when))['status'], 'candidate-start-only')

    def test_unrelated_process(self):
        other = START.replace(',44,', ',47,').replace('org.androidcontrol.app', 'not.androidcontrol.app')
        self.assertEqual(correlate(START + other + DEATH)['status'], 'candidate-died-before-cleanup')
        similarly_named = START.replace(',org.androidcontrol.app,', ',org.androidcontrol.app.extra,')
        self.assertEqual(correlate(similarly_named)['status'], 'no-start-evidence')

    def test_pid_reused(self):
        other = START.replace('100000', '210000').replace('org.androidcontrol.app', 'not.androidcontrol.app')
        self.assertEqual(correlate(START + DEATH + other)['status'], 'ambiguous')

    def test_duplicate_launch(self):
        self.assertEqual(correlate(START + START + DEATH)['status'], 'ambiguous')

    def test_other_user_or_uid(self):
        self.assertEqual(correlate(START.replace('[0,', '[10,') + DEATH)['status'], 'no-start-evidence')
        self.assertEqual(correlate(START, uid=10214)['status'], 'unattributed')

    def test_wrong_hosting_type_or_component(self):
        for data in (START.replace(',added application,', ',activity,'),
                     START.replace('application,org.androidcontrol.app', 'application,other.process')):
            self.assertEqual(correlate(data)['status'], 'unattributed')

    def test_force_stop_not_inferred_crash(self):
        self.assertEqual(correlate(START + KILL + DEATH)['status'], 'force-stop-observed')

    def test_untrusted_or_truncated_log(self):
        self.assertEqual(correlate(START + DEATH, capture_complete=False)['status'], 'incomplete')
        self.assertEqual(correlate((START + DEATH).rstrip())['status'], 'incomplete')
        self.assertEqual(correlate(START + 'am_kill: [broken]\n')['status'], 'unparsed')
        self.assertEqual(correlate(DEATH + START)['status'], 'clock-order')

    def test_no_raw_kill_reason(self):
        result = correlate(START + KILL.replace('force stop', 'none PRIVATE REASON') + DEATH)
        self.assertNotIn('PRIVATE REASON', repr(result))
        self.assertTrue(result['killEventObserved'])


if __name__ == '__main__':
    unittest.main()
