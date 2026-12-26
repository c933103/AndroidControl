#!/usr/bin/env python3
# Secondary synthetic trace: original checkout, APK, acceptance and artifacts
# are preserved. A replay is diagnostic only, never an acceptance substitute.
import hashlib,json,os,re,shutil,subprocess,sys,tempfile,time
from pathlib import Path

SCOPE={'GITHUB_REPOSITORY':'c933103/AndroidControl',
 'GITHUB_REF':'refs/heads/diagnostic/recorder32-hvf-guest-trace-20261223',
 'RUNNER_ENVIRONMENT':'github-hosted','GITHUB_EVENT_NAME':'push','RUNNER_OS':'macOS'}
COMMAND=['python3','tests/recorder-command.py','org.androidcontrol.app','integration',
 'org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation']
def bound_receipt(root):
    command=json.loads((root/'media-command.json').read_text())
    report=json.loads((root/'report.json').read_text())
    assert command['cleanup']=='stopped-and-absent' and command['totalCeilingAdhered'] is True
    assert isinstance(command['nonce'],str) and re.fullmatch('[a-f0-9]{32}',command['nonce'])
    assert type(command['pid']) is int and command['pid']>0
    assert report['runNonce']==command['nonce'] and report['pid']==command['pid']
    return command,report
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def run(helper,root=Path('recorder-media-results')):
    if any(os.environ.get(k)!=v for k,v in SCOPE.items()):raise ValueError('hosted diagnostic scope required')
    if root.joinpath('post-replay-trace').exists():raise ValueError('replay already exists')
    try: elapsed=time.time()-int((root/'emulator-launch-start.txt').read_text())
    except (OSError,ValueError): elapsed=1e9
    if not 0<=elapsed<=1500:
        (root/'post-replay-skipped.json').write_text(json.dumps({'reason':'insufficient remaining hosted arm budget'}))
        return
    try:
        original,report=bound_receipt(root)
        original_exit=int((root/'original-exit.txt').read_text())
    except (OSError,ValueError,KeyError,TypeError,AssertionError):
        (root/'post-replay-skipped.json').write_text(json.dumps({'reason':'original cleanup/identity not qualified'}))
        return
    # Do not displace original receipts, even if the hosted action is killed.
    # Re-run uses an isolated cwd with the original verified test scripts.
    before={str(p.relative_to(root)):sha(p) for p in root.rglob('*') if p.is_file()}
    work=Path(tempfile.mkdtemp(prefix='.recorder-replay-',dir=root.parent)).resolve()
    (work/'tests').symlink_to(Path('tests').resolve(),target_is_directory=True)
    replay_root=work/'recorder-media-results'
    summary={'schema':1,'scope':'second run only; original result is authoritative',
             'originalNonce':original['nonce'],'originalExit':original_exit,'qualified':False}
    try:
        replay_root.mkdir()
        try:
            replay=subprocess.run(['python3',str(helper.resolve()),'--',*COMMAND],timeout=450,cwd=work)
            summary['replayWrapperExit']=replay.returncode
            result=replay_root/'report.json'
            with result.open('wb') as out:
                read=subprocess.run(['adb','exec-out','run-as','org.androidcontrol.app','cat','cache/recorder-media/report.json'],stdout=out,stderr=subprocess.DEVNULL,timeout=15)
            if read.returncode!=0:raise ValueError('replay report unavailable')
            receipt,new=bound_receipt(replay_root)
            assert receipt['nonce']!=original['nonce']
            trace=json.loads((replay_root/'guest-scheduler-binder.json').read_text())
            raw=replay_root/'guest-scheduler-binder.pftrace'
            assert trace['trace_started'] and trace['trace_stop_verified'] and trace['pull_verified']
            assert trace['original_exit']==receipt['exitCode'] and trace['trace_sha256']==sha(raw)
            assert trace['trace_bytes']==raw.stat().st_size and 0<raw.stat().st_size<=67108864
            summary.update(qualified=True,replayNonce=receipt['nonce'],replayPid=receipt['pid'],replayExit=receipt['exitCode'],replayPassed=new.get('passed') is True,traceScope='capture present and nonce-bound; intervals/trace data loss still need offline qualification')
        except (OSError,ValueError,KeyError,TypeError,AssertionError,subprocess.SubprocessError) as exc:
            # Never treat a previous run's cached report as the replay.
            (replay_root/'report.json').unlink(missing_ok=True)
            summary['error']=type(exc).__name__
        (replay_root/'post-replay-result.json').write_text(json.dumps(summary,indent=2)+'\n')
    finally:
        if replay_root.exists():replay_root.rename(root/'post-replay-trace')
        shutil.rmtree(work)
        assert all(sha(root/p)==digest for p,digest in before.items()),'original evidence modified by replay'
if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit(2)
    run(Path(sys.argv[1]))
