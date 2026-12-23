import importlib.util, pathlib, os
p=pathlib.Path(__file__).with_name("recorder-kvm-vm-lifecycle.py")
spec=importlib.util.spec_from_file_location("life",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
g=m.guard
class MockBackend:
    dev=[1,2,os.makedev(10,232),0,123,0o660]
    current=g.expected_acl(1001)
    def probe(self):return {"effectiveUid":1001,"usable":self.current==g.expected_acl(1001)}
    def device(self):return self.dev
    def acl(self):return self.current
b=MockBackend()
journal={"disposition":"single-user-acl","uid":1001,"original_acl":list(g.BASE),"device":b.dev[:]}
def run(journal=journal,backend=b,fail=False,change_before=False):
    records=[]; calls=[]
    def op(path,flags):
        assert path=="/dev/kvm" and flags&os.O_NOFOLLOW
        calls.append(("open",));return 10
    def close(fd):calls.append(("close",fd))
    def ioctl(fd,cmd,arg=0):
        calls.append(("ioctl",fd,cmd,arg))
        if cmd==m.GET_API:return 12
        assert cmd==m.CREATE_VM and arg==0
        if fail:raise OSError(22,"fixture")
        backend.current=("user::rw-","group::rw-","mask::rw-","other::---")
        return 11
    def sleep(seconds):
        calls.append(("wait",seconds))
        if change_before:backend.current=g.BASE
    err=None
    try:m.measure(backend,journal,records.append,op,close,ioctl,sleep)
    except (RuntimeError,OSError) as e:err=e
    return records,calls,err
r,c,e=run();assert e is None
assert [x["phase"] for x in r]==["before","opened-no-vm","no-vm-control","created","created-settled","destroyed","destroyed-settled"]
assert r[2]["access"] is True and r[3]["access"] is False and r[-1]["access"] is False
assert c[-1]==("close",10) and c.count(("close",11))==1
b.current=g.expected_acl(1001);r,c,e=run(fail=True);assert isinstance(e,OSError) and c[-1]==("close",10) and ("close",11) not in c
for bad in ({**journal,"uid":999},{**journal,"disposition":"already-usable"},{**journal,"original_acl":[]},{**journal,"device":[0]}):
    b.current=g.expected_acl(1001);r,c,e=run(bad);assert isinstance(e,RuntimeError) and not c
b.current=g.expected_acl(1001);r,c,e=run(change_before=True);assert str(e)=="grant-changed-before-create" and all(x[:3]!=("ioctl",10,m.CREATE_VM) for x in c)
assert c[-1]==("close",10)
print("PASS lifecycle phases, access removal reproduction, fd cleanup, four invalid journals, pre-create change")
workflow=pathlib.Path(__file__).parents[1]/".github/workflows/recorder-kvm-vm-lifecycle.yml"
s=workflow.read_text()
def validate(x):
    for literal in ("branches: ['diagnostic/recorder32-kvm-scoped-acl']","github.repository == 'c933103/AndroidControl'",
                    "github.event_name == 'push'","github.ref == 'refs/heads/diagnostic/recorder32-kvm-scoped-acl'",
                    "runs-on: ubuntu-24.04","contents: read","timeout-minutes: 5",
                    "RECORDER_KVM_ACL_SCOPE: recorder32-standard-ubuntu24","RECORDER_KVM_ACL_CPU: '1'",
                    "if: runner.environment != 'github-hosted'\n        run: exit 1",
                    "python3 tests/recorder-kvm-scoped-acl.py setup",
                    "timeout 30 python3 tests/recorder-kvm-vm-lifecycle.py",
                    "path: recorder-media-results"):
        assert literal in x,literal
    for name,condition,command in [
        ("Prepare same scoped grant after observer startup","runner.environment == 'github-hosted'","recorder-kvm-scoped-acl.py setup"),
        ("Create and destroy empty VM without emulator","runner.environment == 'github-hosted'","timeout 30 python3 tests/recorder-kvm-vm-lifecycle.py"),
        ("Restore and verify original scoped state","always() && runner.environment == 'github-hosted'","recorder-kvm-scoped-acl.py restore"),
        ("Stop observer and verify termination receipt","always() && runner.environment == 'github-hosted'","recorder32-acl-observer.stop")]:
        prefix="      - name: "+name+"\n"
        assert x.count(prefix)==1
        block=x.split(prefix)[1].split("\n      - ")[0]
        assert [v for v in block.splitlines() if v.startswith("        if:")]==["        if: "+condition]
        assert command in block
    assert all(v not in x for v in ("pull_request:", "workflow_dispatch:", "sudo ", "chmod ", "setfacl ", "udevadm trigger", "emulator-runner"))
    positions=[x.index(k) for k in ("recorder-kvm-scoped-acl.py setup","timeout 30 python3 tests/recorder-kvm-vm-lifecycle.py","recorder-kvm-scoped-acl.py restore","uses: actions/upload-artifact")]
    assert positions==sorted(positions)
validate(s)
for before,after in (("contents: read","contents: write"),("runs-on: ubuntu-24.04","runs-on: self-hosted"),
        ("timeout 30 python3","python3"),("github.event_name == 'push'","github.event_name == 'pull_request'"),
        ("recorder-kvm-scoped-acl.py restore","echo skip"),("path: recorder-media-results","path: ."),
        ("if: always() && runner.environment == 'github-hosted'","if: success()"),
        ("if: runner.environment != 'github-hosted'","if: runner.environment == 'github-hosted'")):
    altered=s.replace(before,after,1);assert altered!=s
    try:validate(altered)
    except AssertionError:pass
    else:raise AssertionError(before)
print("PASS eight workflow safety mutations")
