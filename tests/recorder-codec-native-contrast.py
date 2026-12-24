#!/usr/bin/env python3
"""Bounded diagnostic only: same installed-media command plus sampled arithmetic.
Native CPU work is intrusive; this does not supersede unmodified acceptance.
"""
import hashlib, importlib.util, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
from decimal import Decimal
RUNNER_BLOB='d258aa4fb65ce6b0144517829fd5b517f01acb97'
GUEST_SHA='b4aec36a3993a53791316dfd5477fe9dbcad7b0665ae0f2e926607d20dea0947'
ORIGINAL=b'python3 tests/recorder-command.py "$package" "$media_mode" "$runner"'
WRAPPED=b'python3 tests/recorder-codec-native-contrast.py during '+ORIGINAL
OUT=Path('recorder-media-results')
N=150000000
def module(name):
    p=Path(__file__).with_name(name+'.py')
    spec=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,indent=2)+'\n')
def splice(raw):
    assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()==RUNNER_BLOB
    assert raw.count(ORIGINAL)==2
    r=raw.replace(ORIGINAL,WRAPPED)
    assert r.replace(WRAPPED,ORIGINAL)==raw
    return r
def qualify(row,lifecycle):
    # Guest /proc/uptime and Android elapsedRealtime both count boot time.
    # Uptime has 10ms granularity: trim each edge, then compute overlap.
    a=Decimal(str(row['guest']['begin']['uptimeSec']))*1000+10
    b=Decimal(str(row['guest']['end']['uptimeSec']))*1000-10
    if b<=a:return {'qualified':False,'overlapMs':0}
    intervals=[];active=None;which=None
    for e in lifecycle:
        ev=e.get('event','');t=Decimal(e['elapsedMs'])
        if ev in ('encoder-create-request','decoder-create-request'):
            active=t;which=ev.split('-')[0]
        elif ev in ('encoder-released','decoder-released') and active is not None and ev.startswith(which+'-'):
            if t>=active:intervals.append((active,t,which))
            active=which=None
    # An open interval cannot establish completed observed active codec work.
    matches=[(max(Decimal(0),min(b,y)-max(a,x)),x,y,k) for x,y,k in intervals]
    total=sum((x[0] for x in matches),Decimal(0))
    return {'qualified':total/(b-a)>=Decimal('0.5'),'overlapMs':float(total),'sampleMs':float(b-a),
            'overlapFraction':float(total/(b-a)),'fullyInsideOneCodecInterval':any(x[0]==b-a for x in matches),
            'intervals':[{'startMs':float(x),'endMs':float(y),'codec':k,'overlapMs':float(o)} for o,x,y,k in matches if o>0]}
def sample(path,label):
    t=time.monotonic();p=subprocess.run(['adb','shell','timeout','30',path,'guest',str(N)],capture_output=True,text=True,timeout=40)
    row={'label':label,'exit':p.returncode,'hostElapsedSec':time.monotonic()-t,'stdout':p.stdout,'stderr':p.stderr}
    if p.returncode==0:
        try:row['guest']=module('recorder-native-progress').parse(p.stdout,N,row['hostElapsedSec'])
        except ValueError as e:row['error']=str(e)
    return row
def scope():
    assert os.environ.get('GITHUB_REPOSITORY')=='c933103/AndroidControl'
    assert os.environ.get('GITHUB_EVENT_NAME')=='push' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    assert os.environ.get('GITHUB_REF')=='refs/heads/diagnostic/recorder32-kvm-scoped-acl' and os.environ.get('RUNNER_OS')=='Linux'
    acl=module('recorder-kvm-scoped-acl')
    assert acl.scoped(os.environ) and os.environ.get('RECORDER_KVM_ACL_CPU')=='1' and os.environ.get('RECORDER_KVM_ACL_APPLICATION')=='manager'
def during(cmd):
    scope()
    expected=['python3','tests/recorder-command.py','org.androidcontrol.app','integration','org.androidcontrol.app.test/org.androidcontrol.app.regression.RecorderMediaInstrumentation']
    assert cmd==expected, 'original command or application changed'
    path=os.environ['RECORDER_NATIVE_DEVICE'];assert re.fullmatch(r'/data/local/tmp/recorder-native-codec-\d+',path)
    out=OUT/'codec-native-contrast.json'
    result={'scope':'intrusive native CPU samples alongside unchanged installed-media command','guestSha256':GUEST_SHA,'originalExit':None,'samples':[]}
    def checkpoint():write(out,result)
    def add(label):
        try:result['samples'].append(sample(path,label))
        except (OSError,subprocess.TimeoutExpired) as e:result['samples'].append({'label':label,'error':type(e).__name__})
        checkpoint()
    add('pre-media-after-install')
    child=subprocess.Popen(cmd)
    try:
        # Wait for actual current instrumentation marker, not a fixed sleep.
        start=time.monotonic(); observed=False
        while child.poll() is None and time.monotonic()-start<180:
            try:t=(OUT/'instrumentation.txt').read_text(errors='replace')
            except FileNotFoundError:t=''
            if 'INSTRUMENTATION_STATUS: recorder_media_stage=media-returned' in t:break
            if 'INSTRUMENTATION_STATUS: recorder_media_stage=application-idle' in t:
                observed=True
                break
            time.sleep(.05)
        result['applicationIdleObserved']=observed
        if observed:
            for i in range(2):
                if child.poll() is not None:break
                try:t=(OUT/'instrumentation.txt').read_text(errors='replace')
                except FileNotFoundError:t=''
                if 'INSTRUMENTATION_STATUS: recorder_media_stage=media-returned' in t:break
                add('during-candidate-'+str(i+1))
        # Existing supervisor owns original command timeout and cleanup.
        rc=child.wait()
        result['originalExit']=rc;checkpoint()
    finally:
        if child.poll() is None:
            # Never leave an uncontrolled original command behind;
            # its existing cleanup normally completes before this branch.
            child.wait(timeout=380)
    add('post-media-after-cleanup')
    return rc
def run():
    scope()
    root=Path(os.environ['ANDROID_HOME']); ident=module('recorder-runtime-identity')
    obs=ident.verify_comparison(ident.collect(root,'35',min_cpus=1),root,'35',profile='37.3.10-kvm1')
    if not obs['complete'] or obs.get('guestOnlineCpus')!=1:raise ValueError('exact KVM guest mismatch')
    OUT.mkdir(exist_ok=True);write(OUT/'codec-native-identity.json',obs)
    guest=Path(os.environ['RECORDER_NATIVE_GUEST']);assert sha(guest)==GUEST_SHA
    path='/data/local/tmp/recorder-native-codec-'+os.environ['GITHUB_RUN_ID'];assert re.fullmatch(r'/data/local/tmp/recorder-native-codec-\d+',path)
    subprocess.run(['adb','push',str(guest),path],check=True,timeout=30)
    try:
        device_sha=subprocess.run(['adb','shell','sha256sum',path],check=True,capture_output=True,text=True,timeout=10).stdout.split()[0]
        assert device_sha==GUEST_SHA
        subprocess.run(['adb','shell','chmod','700',path],check=True,timeout=10)
        os.environ['RECORDER_NATIVE_DEVICE']=path
        raw=Path('tests/run-recorder-media-checks.sh').read_bytes();g=splice(raw)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'runner.sh';f.write_bytes(g)
            rc=subprocess.run(['bash',str(f),'manager','integration','1','kvm-control']).returncode
        receipt=OUT/'codec-native-contrast.json'
        if not receipt.exists():
            write(receipt,{'runnerExit':rc,'deviceBinarySha256':device_sha,'status':'native-wrapper-not-entered','qualifiedActiveSamples':0})
            return rc if rc else 2
        data=json.loads(receipt.read_text());data['deviceBinarySha256']=device_sha
        report=OUT/'report.json'
        if report.exists():
            media=json.loads(report.read_text()); original=json.loads((OUT/'media-command.json').read_text())
            assert media.get('runNonce')==original.get('nonce') and media.get('pid')==original.get('pid')
            for row in data['samples']:
                if row['label'].startswith('during') and 'guest' in row:row['activeCodecOverlap']=qualify(row,media.get('lifecycle',[]))
        data['runnerExit']=rc
        data['qualifiedActiveSamples']=sum(bool(r.get('activeCodecOverlap',{}).get('qualified')) for r in data['samples'])
        write(receipt,data)
        return rc if rc else (0 if data['qualifiedActiveSamples'] else 2)
    finally:subprocess.run(['adb','shell','rm','-f',path],check=True,timeout=10)
def selftest():
    r={'guest':{'begin':{'uptimeSec':10.0},'end':{'uptimeSec':12.0}}}
    l=[{'event':'encoder-create-request','elapsedMs':10020},{'event':'encoder-released','elapsedMs':11020}]
    assert qualify(r,l)['overlapMs']==1000 and not qualify(r,l)['fullyInsideOneCodecInterval']
    assert not qualify(r,l[:1])['qualified']
    assert not qualify(r,[{'event':'encoder-create-request','elapsedMs':12001},{'event':'encoder-released','elapsedMs':13000}])['qualified']
    assert qualify(r,[{'event':'decoder-create-request','elapsedMs':9999},{'event':'decoder-released','elapsedMs':12001}])['fullyInsideOneCodecInterval']
    raw=Path('tests/run-recorder-media-checks.sh').read_bytes()
    assert splice(raw).replace(WRAPPED,ORIGINAL)==raw
    for bad in (raw+b'\n',raw.replace(ORIGINAL,b'echo fake')):
        try:splice(bad)
        except AssertionError:pass
        else:raise AssertionError('changed runner accepted')
    print('codec overlap and exact runner splice controls passed')
if __name__=='__main__':
    if sys.argv[1:]==['--self-test']:selftest()
    elif sys.argv[1:]==['run']:sys.exit(run())
    elif sys.argv[1]=='during':sys.exit(during(sys.argv[2:]))
    else:sys.exit(2)
