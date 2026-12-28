#!/usr/bin/env python3
"""Bounded pre-command idle and original media trace on qualified disposable guest only.

The exact existing instrumentation command is called once. The trace cannot
convert its failure to a pass. No adb root, property change, or user device.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
import hashlib

BRANCH='refs/heads/diagnostic/recorder32-precommand-scheduler-20261228'
CONFIG = b'''
buffers { size_kb: 32768 fill_policy: RING_BUFFER }
buffers { size_kb: 4096 fill_policy: RING_BUFFER }
data_sources { config {
  name: "linux.ftrace"
  target_buffer: 0
  ftrace_config {
    compact_sched { enabled: true }
    ftrace_events: "sched/sched_switch"
    ftrace_events: "sched/sched_waking"
    ftrace_events: "sched/sched_process_exit"
    ftrace_events: "sched/sched_process_free"
    ftrace_events: "task/task_newtask"
    ftrace_events: "task/task_rename"
    ftrace_events: "binder/binder_transaction"
    ftrace_events: "binder/binder_transaction_received"
  }
} }
data_sources { config {
  name: "linux.process_stats"
  target_buffer: 1
  process_stats_config { scan_all_processes_on_start: true }
} }
duration_ms: 450000
write_into_file: true
file_write_period_ms: 5000
flush_period_ms: 10000
max_file_size_bytes: 67108864
'''
def adb(*args, timeout=10, stdin=None, check=True):
    return subprocess.run(['adb',*args],input=stdin,capture_output=True,timeout=timeout,check=check)

def get_pid(output):
    if not re.fullmatch(rb'\s*[1-9][0-9]{0,8}\s*',output):
        raise ValueError('unexpected Perfetto daemon PID response')
    return int(output.strip())

def process_state(pid, remote):
    q=f'/proc/{pid}'
    p=adb('shell',f"if [ ! -d {q} ]; then printf RECORDER_TRACE_ABSENT; "
          f"elif [ -r {q}/cmdline ]; then cat {q}/cmdline; "
          "else printf RECORDER_TRACE_UNREADABLE; fi",check=False)
    if p.returncode!=0:return 'unknown'
    if p.stdout.strip()==b'RECORDER_TRACE_ABSENT':return 'absent'
    args=p.stdout.strip(b'\r\n').split(b'\0')
    return 'owned' if args and args[0].endswith(b'perfetto') and remote.encode() in args else 'unknown' 

def safe_start(command):
    if not (os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl' and
            os.environ.get('GITHUB_EVENT_NAME')=='push' and
            os.environ.get('GITHUB_REF')==BRANCH and
            os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and
            os.environ.get('RUNNER_OS') in ('Linux','macOS')):
        raise ValueError('diagnostic requires the qualified disposable hosted branch')
    if len(command)!=5 or command[:2]!=['python3','tests/recorder-command.py'] or command[2]!='org.androidcontrol.app' or command[3]!='integration' or not re.fullmatch(r'org\.androidcontrol\.app\.test/org\.androidcontrol\.app\.regression\.Recorder(?:Media|Control)Instrumentation',command[4]):
        raise ValueError('not original installed media command')
    if adb('shell','getprop','ro.kernel.qemu').stdout.strip()!=b'1':
        raise ValueError('not emulator')


def idle_gate(raw):
    """Host read-only gate. Completed status blocks only; preserve created identity."""
    if len(raw)>4*1024*1024:return None
    block={};created=None;idle=None;bound=False
    for line in raw.splitlines(keepends=True):
        if not line.endswith(b'\n'):break
        line=line.rstrip(b'\r\n')
        if line.startswith(b'INSTRUMENTATION_STATUS: '):
            k,sep,v=line[len(b'INSTRUMENTATION_STATUS: '):].partition(b'=')
            if not sep or k in block or len(block)>=64:return None
            block[k]=v
        elif line.startswith(b'INSTRUMENTATION_STATUS_CODE: '):
            if line!=b'INSTRUMENTATION_STATUS_CODE: 0':return None
            stage=block.get(b'recorder_media_stage')
            if stage==b'created':
                pid=block.get(b'recorder_media_pid',b'')
                nonce=block.get(b'recorder_run_nonce',b'')
                if created or not re.fullmatch(rb'[1-9][0-9]{0,9}',pid) or not re.fullmatch(rb'[0-9a-f]{32}',nonce):return None
                created=(pid.decode(),nonce.decode())
            elif stage==b'application-idle':
                elapsed=block.get(b'recorder_stage_elapsed_ms',b'')
                if not created or idle or not re.fullmatch(rb'[0-9]{1,15}',elapsed):return None
                idle=int(elapsed)
            elif stage in (b'finish-requested',b'media-failed'):
                return None
            if block.get(b'recorder_application_class')==b'org.androidcontrol.app.ShizukuApplication' and block.get(b'recorder_instrumentation_class')==b'org.androidcontrol.app.regression.RecorderMediaInstrumentation':
                if not created or idle is None or bound:return None
                bound=True
            block={}
        elif line.startswith(b'INSTRUMENTATION_RESULT: ') or line.startswith(b'INSTRUMENTATION_CODE: '):
            return None
    if created and idle is not None and bound:
        return {'pid':int(created[0]),'nonce':created[1],'idleElapsedMs':idle}
    return None

def parse_boot_ns(raw):
    parts=raw.strip().split()
    if len(parts)!=2 or not re.fullmatch(rb'[0-9]+[.][0-9]{2}', parts[0]):
        raise ValueError('unexpected /proc/uptime output')
    centiseconds=int(parts[0].replace(b'.',b''))
    return centiseconds * 10_000_000

def boot_ns():
    return parse_boot_ns(adb('shell','cat','/proc/uptime').stdout)

def observed_idle(rec,minimum_ns=10_000_000_000,host_budget_s=65):
    # Sleep between bounded status *reads*: no repeated high-rate sampler.
    start_host=time.monotonic_ns()
    start=boot_ns()
    rec['precommand_guest_start_ns']=start
    last=start
    while last-start<minimum_ns:
        if (time.monotonic_ns()-start_host)/1e9>host_budget_s:
            raise ValueError('insufficient actual guest idle duration')
        time.sleep(10)
        last=boot_ns()
        if last<start:raise ValueError('guest boot clock regressed')
    rec['precommand_guest_end_ns']=last
    rec['precommand_guest_duration_ns']=last-start
    rec['precommand_idle_qualified']=True

def created_identity(raw):
    if len(raw)>4*1024*1024:raise ValueError('instrumentation status receipt too large')
    hits=[];block={}
    for line in raw.splitlines():
        if line.startswith(b'INSTRUMENTATION_STATUS: '):
            k,sep,v=line[len(b'INSTRUMENTATION_STATUS: '):].partition(b'=')
            if not sep or k in block or len(block)>=64:raise ValueError('malformed status block')
            block[k]=v
        elif line.startswith(b'INSTRUMENTATION_STATUS_CODE: '):
            if line==b'INSTRUMENTATION_STATUS_CODE: 0' and block.get(b'recorder_media_stage')==b'created':
                pid=block.get(b'recorder_media_pid',b'');nonce=block.get(b'recorder_run_nonce',b'')
                if not re.fullmatch(rb'[1-9][0-9]{0,9}',pid) or not re.fullmatch(rb'[0-9a-f]{32}',nonce):raise ValueError('invalid created identity')
                hits.append({'pid':int(pid),'nonce':nonce.decode()})
            block={}
    if len(hits)!=1:raise ValueError('created identity missing or duplicated')
    return hits[0]

def run(command):
    safe_start(command)
    out=Path('recorder-media-results');out.mkdir(exist_ok=True)
    remote='/data/misc/perfetto-traces/recorder32-'+uuid.uuid4().hex+'.pftrace'
    local=out/'guest-scheduler-binder.pftrace'
    if local.exists() or (out/'instrumentation.txt').exists():raise ValueError('stale trace or run receipt')
    rec={'scope':'synthetic hosted guest; scheduler and Binder metadata only',
         'config_sha256':hashlib.sha256(CONFIG).hexdigest(),'host_start_monotonic_ns':None,
         'trace_started':False,'trace_stop_verified':False,'pull_verified':False,
         'original_command':command,'original_exit':None,'errors':[],
         'trigger':'trace ready and ≥10s observed guest boot clock before original command',
         'precommand_idle_qualified':False,'idle_gate_matches_terminal_identity':False,'trace_ready_monotonic_ns':None}
    (out/'guest-scheduler-binder.pbtxt').write_bytes(CONFIG)
    pid=None;rc=2
    try:
        rec['host_start_monotonic_ns']=time.monotonic_ns()
        try:
            p=adb('shell','perfetto','--background-wait','--txt','-c','-','-o',remote,timeout=40,stdin=CONFIG)
            pid=get_pid(p.stdout)
            rec['trace_started']=process_state(pid,remote)=='owned'
            if not rec['trace_started']:raise ValueError('trace daemon identity not verified')
            rec['daemon_pid']=pid
            rec['trace_ready_monotonic_ns']=time.monotonic_ns()
            observed_idle(rec)
        except (ValueError,OSError,subprocess.SubprocessError) as e:
            rec['errors'].append('precommand:'+type(e).__name__)
        # Run the unchanged authoritative command even if diagnostic failed.
        # Never turn an original failure into a diagnostic pass.
        rec['original_start_mono_ns']=time.monotonic_ns()
        child=subprocess.Popen(command)
        rc=child.wait()
        rec['original_exit']=rc
        rec['original_end_mono_ns']=time.monotonic_ns()
        try:
            identity=created_identity((out/'instrumentation.txt').read_bytes())
            receipt=json.loads((out/'media-command.json').read_text())
            rec['idle_gate_matches_terminal_identity']=receipt.get('pid')==identity['pid'] and receipt.get('nonce')==identity['nonce'] and receipt.get('exitCode')==rc
            rec['created_identity']=identity
        except (ValueError,OSError,KeyError) as e:
            rec['errors'].append('identity:'+type(e).__name__)
    finally:
        if pid is not None and rec['trace_started']:
            try:
                if process_state(pid,remote)=='owned':
                    adb('shell','kill','-INT',str(pid))
                    end=time.monotonic()+12
                    while time.monotonic()<end:
                        if process_state(pid,remote)=='absent':
                            rec['trace_stop_verified']=True
                            break
                        time.sleep(.25)
                else:
                    # Finished early (duration/size cap); do not qualify coverage.
                    rec['errors'].append('daemon-ended-before-original-return')
                if rec['trace_stop_verified']:
                    adb('pull',remote,str(local),timeout=35)
                    size=local.stat().st_size
                    if not 0<size<=67108864:raise ValueError('invalid trace byte length')
                    rec['trace_bytes']=size
                    rec['trace_sha256']=hashlib.sha256(local.read_bytes()).hexdigest()
                    rec['pull_verified']=True
                    adb('shell','rm',remote)
                else:rec['errors'].append('stop-not-verified')
            except (ValueError,OSError,subprocess.SubprocessError) as e:
                rec['errors'].append('stop/pull:'+type(e).__name__)
        rec['outcome']='capture-collected-not-yet-qualified' if rec['pull_verified'] and rec['precommand_idle_qualified'] and rec['idle_gate_matches_terminal_identity'] else 'capture-incomplete'
        (out/'guest-scheduler-binder.json').write_text(json.dumps(rec,indent=2)+'\n')
    return rc if os.environ.get("RECORDER_TRACE_ORIGINAL")=="1" else (rc if rc else (0 if rec['pull_verified'] else 2))

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:
        assert get_pid(b'123\n')==123
        assert parse_boot_ns(b'100.25 2.20\n')==100_250_000_000
        for bad in (b'abc 2.2',b'1.0 2.20',b'100.25',b'-1.20 2.3'):
            try:parse_boot_ns(bad)
            except ValueError:pass
            else:raise AssertionError('bad boot clock accepted')

        for s in (b'',b'0',b'-1',b'1;2',b'1\n2',b'42 PID',b'1234567890'):
            try:get_pid(s)
            except ValueError:pass
            else:raise AssertionError('invalid PID accepted')
        print('Perfetto PID parser controls passed')

        fixture=(b'INSTRUMENTATION_STATUS: recorder_media_pid=42\n'
                 b'INSTRUMENTATION_STATUS: recorder_run_nonce=0123456789abcdef0123456789abcdef\n'
                 b'INSTRUMENTATION_STATUS: recorder_media_stage=created\nINSTRUMENTATION_STATUS_CODE: 0\n'
                 b'INSTRUMENTATION_STATUS: recorder_media_stage=application-idle\n'
                 b'INSTRUMENTATION_STATUS: recorder_stage_elapsed_ms=123\nINSTRUMENTATION_STATUS_CODE: 0\n'
                 b'INSTRUMENTATION_STATUS: recorder_application_class=org.androidcontrol.app.ShizukuApplication\n'
                 b'INSTRUMENTATION_STATUS: recorder_instrumentation_class=org.androidcontrol.app.regression.RecorderMediaInstrumentation\n'
                 b'INSTRUMENTATION_STATUS_CODE: 0\n')
        assert idle_gate(fixture)=={'pid':42,'nonce':'0123456789abcdef0123456789abcdef','idleElapsedMs':123}
        assert created_identity(fixture)=={'pid':42,'nonce':'0123456789abcdef0123456789abcdef'}
        for bad in (b'',fixture+fixture,fixture.replace(b'recorder_media_pid=42',b'recorder_media_pid=-42')):
            try:created_identity(bad)
            except ValueError:pass
            else:raise AssertionError('bad identity accepted')

        for bad in (fixture[:-1],fixture.replace(b'application-idle',b'waiting-for-application-idle'),
                    fixture.replace(b'recorder_media_pid=42',b'recorder_media_pid=-42'),
                    fixture.replace(b'ShizukuApplication',b'OtherApplication'),
                    fixture.replace(b'recorder_stage_elapsed_ms=123',b'recorder_stage_elapsed_ms=-1'),
                    fixture+b'INSTRUMENTATION_RESULT: shortMsg=Process crashed.\n',
                    fixture.replace(b'recorder_media_stage=created\n',b'recorder_media_stage=created\nINSTRUMENTATION_STATUS: recorder_media_pid=1\n')):
            assert idle_gate(bad) is None
        print('Post-idle gate controls passed')

    elif sys.argv[1:2]==['--']:sys.exit(run(sys.argv[2:]))
    else:sys.exit(2)
