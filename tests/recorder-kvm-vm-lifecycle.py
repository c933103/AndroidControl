#!/usr/bin/env python3
"""One empty KVM VM on the existing scoped disposable diagnostics; no guest,
vCPU, permissions mutation, or emulator. Record create/destroy timestamps and ACL.
The unchanged scoped helper owns setup and restoration."""
import fcntl, importlib.util, json, os, pathlib, platform, stat, time
P=pathlib.Path
spec=importlib.util.spec_from_file_location("guard",P(__file__).with_name("recorder-kvm-scoped-acl.py"))
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
GET_API=0xae00
CREATE_VM=0xae01   # _IO(KVMIO, 0x01), machine type 0 on x86
def measure(backend, journal, emit, open_device=os.open, close=os.close, ioctl=fcntl.ioctl, sleep=time.sleep):
    if journal.get("disposition")!="single-user-acl":
        raise RuntimeError("not-an-originally-denied-scoped-grant")
    uid=journal.get("uid")
    if (uid!=backend.probe().get("effectiveUid") or journal.get("original_acl")!=list(guard.BASE)
            or backend.device()!=journal.get("device") or backend.acl()!=guard.expected_acl(uid)):
        raise RuntimeError("baseline-not-verified")
    def record(phase):
        emit(dict(phase=phase,pid=os.getpid(),utc_ns=time.time_ns(),monotonic_ns=time.monotonic_ns(),
                  device=backend.device(),acl=list(backend.acl()),access=backend.probe().get("usable")))
    record("before")
    fd=open_device(guard.DEV,os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
    vm=None
    try:
        if ioctl(fd,GET_API)!=12:raise RuntimeError("wrong-kvm-api")
        record("opened-no-vm")
        sleep(2);record("no-vm-control")
        if backend.device()!=journal["device"] or backend.acl()!=guard.expected_acl(uid):
            raise RuntimeError("grant-changed-before-create")
        vm=ioctl(fd,CREATE_VM,0)
        record("created");sleep(2);record("created-settled")
        close(vm);vm=None
        record("destroyed");sleep(2);record("destroyed-settled")
    finally:
        if vm is not None:close(vm)
        close(fd)
def main():
    if not guard.scoped(os.environ) or platform.machine()!="x86_64":
        raise SystemExit("Refusing outside scoped hosted x86_64 job")
    journal_path=P(os.environ["RUNNER_TEMP"])/"recorder32-kvm-scoped.json"
    if journal_path.is_symlink():raise RuntimeError("unexpected-journal-symlink")
    journal=json.loads(journal_path.read_text())
    path=P("recorder-media-results")/"kvm-vm-lifecycle.jsonl"
    with path.open("x") as f:
        def emit(row):
            f.write(json.dumps(row,sort_keys=True)+"\n");f.flush()
        measure(guard.Backend(),journal,emit)
if __name__=="__main__":main()
