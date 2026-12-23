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
from unittest.mock import patch

def load(name):
    spec=importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module
hvf=load('recorder-hvf-pressure')
pressure=load('recorder-host-pressure')
def done(stdout, code=0):
    return subprocess.CompletedProcess([],code,stdout,'unrelated raw data not retained')
def item(pid=345,start=123,engine='headless'):
    return {'status':'observed','pid':pid,'engine':engine,'startSeconds':start,'startMicros':456,'unreadableThreads':0,'listedThreads':1,'unnamedThreads':0,'otherNamedThreads':0,
            'threads':[{'cpu':0,'threadId':20,'userTimeNs':30,'systemTimeNs':40,'runState':1,'raw':'DO NOT RETAIN'}]}

class Witness(unittest.TestCase):
    def test_serial_requires_one_selected_online_emulator(self):
        one='List of devices attached\nemulator-5554\tdevice\n'
        self.assertEqual(hvf.parse_serial(one,None),5554)
        self.assertEqual(hvf.parse_serial(one+'phone\tdevice\n','emulator-5554'),5554)
        for text,requested in [(one+'phone\tdevice\n',None),(one,'emulator-5556'),
               ('List of devices attached\nemulator-5554\toffline\n',None),
               ('List of devices attached\nphone\tdevice\n',None),
               ('List of devices attached\nemulator-5555\tdevice\n',None),
               ('List of devices attached\nemulator-99999\tdevice\n',None)]:
            self.assertIsNone(hvf.parse_serial(text,requested))
    def test_pid_bounds_and_unique(self):
        self.assertEqual(hvf.parse_pid('345\n'),345)
        for text in ['345\n346\n','1\n','0\n','-345\n','345 evil\n','2147483648\n','']:
            self.assertIsNone(hvf.parse_pid(text))
    def test_sanitized_fields_and_explicit_conditions(self):
        data=item(); out=hvf.sanitize(data,345)
        self.assertEqual(out['status'],'observed')
        self.assertNotIn('DO NOT RETAIN',json.dumps(out))
        self.assertEqual(hvf.sanitize(data,346)['status'],'invalid-probe-output')
        for k,v in [('startMicros',1000000),('threads',[]),('threads',[data['threads'][0]]*2),
                    ('status',[]),('engine','qemu-other'),('engine',None),('unreadableThreads',257),('pid',True)]:
            bad=dict(data);bad[k]=v
            self.assertEqual(hvf.sanitize(bad,345)['status'],'invalid-probe-output')
        for status in hvf.STATUSES - {'named-hvf-thread-unavailable'}:
            self.assertEqual(hvf.sanitize({'status':status,'data':'unrelated'},345),{'status':status})
        t=dict(data['threads'][0]);t['userTimeNs']=True
        self.assertEqual(hvf.sanitize({**data,'threads':[t]},345)['status'],'invalid-probe-output')
    def test_unnamed_threads_and_process_totals_not_erased(self):
        data = item()
        data.update(status='named-hvf-thread-unavailable',threads=[],listedThreads=12,
                    unnamedThreads=10,otherNamedThreads=1,unreadableThreads=1,
                    processStats={'userMachTicks':30,'systemMachTicks':45,'threadCount':12,
                                  'runningCount':1,'raw':'DO NOT RETAIN'})
        out=hvf.sanitize(data,345)
        self.assertEqual(out['status'],'named-hvf-thread-unavailable')
        self.assertEqual(out['unnamedThreads'],10)
        self.assertEqual(out['processStats']['userMachTicks'],30)
        self.assertNotIn('DO NOT RETAIN',json.dumps(out))
        for changed in ({'listedThreads':11},{'unnamedThreads':-1},
                        {'processStats':{**data['processStats'],'runningCount':13}},
                        {'engine':'unrelated'},{'pid':346}):
            self.assertEqual(hvf.sanitize({**data,**changed},345)['status'],'invalid-probe-output')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'probe';p.touch()
            responses=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n'),
                            done(json.dumps(data)),done(json.dumps(item(start=124)))])
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                r=hvf.make_reader(p,runner=lambda *_a,**_k: next(responses))
            self.assertEqual(r()['status'],'named-hvf-thread-unavailable')
            self.assertEqual(r()['status'],'identity-changed')
    def test_reader_bounded_identity_and_pid_reuse(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'probe';p.touch()
            responses=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n'),
                            done(json.dumps(item())),done(json.dumps(item(start=124)))])
            calls=[]
            def run(args, **kw):
                calls.append((args,kw));return next(responses)
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                r=hvf.make_reader(p,runner=run)
            self.assertEqual(r()['status'],'observed')
            self.assertEqual(r()['status'],'identity-changed')
            self.assertEqual(calls[1][0],['lsof','-nP','-iTCP:5554','-sTCP:LISTEN','-t'])
            self.assertEqual(calls[2][0],[str(p),'345'])
            self.assertEqual(calls[2][1]['timeout'],.20)
    def test_engine_variant_change_with_same_start_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'probe';p.touch()
            responses=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n'),
                            done(json.dumps(item(engine='headless'))),
                            done(json.dumps(item(engine='windowed')))])
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                r=hvf.make_reader(p,runner=lambda *_a,**_k: next(responses))
            self.assertEqual(r()['engine'],'headless')
            self.assertEqual(r()['status'],'identity-changed')
    def test_timeout_and_ambiguous_listener_are_not_host_failure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'probe';p.touch()
            calls=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n346\n')])
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                r=hvf.make_reader(p,runner=lambda *_a,**_k: next(calls))
            self.assertEqual(r(),{'status':'emulator-listener-unavailable'})
            calls=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n')])
            def run(*_a,**_k):
                try:return next(calls)
                except StopIteration:raise subprocess.TimeoutExpired('probe',.20)
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                r=hvf.make_reader(p,runner=run)
            self.assertEqual(r(),{'status':'probe-unavailable'})
    def test_host_sampler_retains_sanitized_unnamed_identity(self):
        data = item()
        data.update(status='named-hvf-thread-unavailable',threads=[],listedThreads=1,
                    unnamedThreads=1,otherNamedThreads=0,unreadableThreads=0)
        clean=hvf.sanitize(data,345)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'report.json'
            rc=pressure.run([sys.executable,'-c','import time;time.sleep(.05)'],p,
               reader_factory=lambda:(lambda:{'idle':1},'fake'),interval=.01,max_samples=4,
               hvf_reader=lambda:hvf.sample(lambda:clean))
            self.assertEqual(rc,0)
            out=json.loads(p.read_text())
            self.assertTrue(all(s['hvfThread']['listedThreads']==1 and
                                s['hvfThread']['engine']=='headless' for s in out['samples']))
    def test_child_code_bounds_and_missing_probe(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'report.json'
            def fail():raise OSError('DO NOT RETAIN')
            rc=pressure.run([sys.executable,'-c','import time;time.sleep(.12);raise SystemExit(9)'],p,
               reader_factory=lambda:(lambda:{'idle':1},'fake'),interval=.01,max_samples=4,hvf_reader=fail)
            out=json.loads(p.read_text())
            self.assertEqual(rc,9);self.assertEqual(out['commandExitCode'],9)
            self.assertEqual(len(out['samples']),4)
            self.assertTrue(all(s['hvfThread']=={'status':'probe-unavailable'} for s in out['samples']))
            self.assertNotIn('DO NOT RETAIN',json.dumps(out))

class AnonymousWitness(unittest.TestCase):
    def sample(self,rows):
        d=item()
        d.update(status='named-hvf-thread-unavailable',threads=[],unnamedThreads=len(rows),listedThreads=len(rows),
                 anonymousThreads=[{'threadId':tid,'userTimeNs':u,'systemTimeNs':v,'runState':1,'secret':'not retained'} for tid,u,v in rows])
        return hvf.sanitize(d,345)
    def test_deltas_overlap_resets_new_departed_privacy(self):
        q=hvf.AnonymousDeltas()
        a=self.sample([(100,10,20),(101,50,50),(102,70,80)])
        self.assertEqual(q.update(a),{'status':'baseline','observed':3})
        b=self.sample([(100,20,30),(101,40,60),(103,200,30)])
        out=q.update(b)
        self.assertEqual((out['matched'],out['new'],out['departed'],out['counterResets']),(1,1,1,1))
        self.assertEqual((out['totalUserDeltaNs'],out['totalSystemDeltaNs']),(10,10))
        self.assertNotIn('threadId',json.dumps(out));self.assertNotIn('anonymousThreads',b)
        self.assertEqual(out['top'],[{'slot':1,'userDeltaNs':10,'systemDeltaNs':10}])
        c=self.sample([(100,30,40),(102,90,90),(103,210,40)])
        x=q.update(c);self.assertEqual(x['new'],1);self.assertEqual(x['matched'],2)
        q.update({});self.assertEqual(q.update(self.sample([(100,50,60)]))['status'],'baseline')
    def test_sanitizer_rejects_missing_duplicate_or_bad_anonymous_counters(self):
        a=self.sample([(100,10,20),(101,50,50)])
        self.assertEqual(a['status'],'named-hvf-thread-unavailable')
        for bad in [[],[a['anonymousThreads'][0]]*2,[{**a['anonymousThreads'][0],'systemTimeNs':-1},a['anonymousThreads'][1]]]:
            self.assertEqual(hvf.sanitize({**a,'anonymousThreads':bad},345)['status'],'invalid-probe-output')
    def test_named_overlap_rejected(self):
        a=item();a.update(unnamedThreads=1,listedThreads=2,anonymousThreads=[{'threadId':20,'userTimeNs':0,'systemTimeNs':0,'runState':0}])
        self.assertEqual(hvf.sanitize(a,345)['status'],'invalid-probe-output')

    def test_reader_exports_summary_not_raw_thread_ids_and_resets_after_gap(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'probe';p.touch()
            one=self.sample([(100,10,20),(101,5,6)])
            two=self.sample([(100,30,40),(101,7,9)])
            three=self.sample([(100,40,50)])
            responses=iter([done('List of devices attached\nemulator-5554\tdevice\n'),done('345\n'),
                            done(json.dumps(one)),done(json.dumps(two)),done('',9),done(json.dumps(three))])
            with patch.object(hvf.platform,'system',return_value='Darwin'):
                reader=hvf.make_reader(p,runner=lambda *_a,**_k:next(responses))
            self.assertEqual(reader()['anonymousCpuDelta']['status'],'baseline')
            q=reader()
            self.assertEqual(q['anonymousCpuDelta']['totalUserDeltaNs'],22)
            self.assertEqual(q['anonymousCpuDelta']['totalSystemDeltaNs'],23)
            self.assertNotIn('anonymousThreads',q);self.assertNotIn('threadId',json.dumps(q))
            self.assertEqual(reader()['status'],'probe-failed')
            self.assertEqual(reader()['anonymousCpuDelta']['status'],'baseline')

if __name__=='__main__':unittest.main()
