#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
import copy, errno, importlib.util, json, os
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location("acl",Path(__file__).with_name("recorder-kvm-scoped-acl.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
BASE=m.BASE
env=dict(GITHUB_ACTIONS="true",GITHUB_REPOSITORY="c933103/AndroidControl",GITHUB_EVENT_NAME="push",
         GITHUB_REF=m.BRANCH,RUNNER_ENVIRONMENT="github-hosted",RUNNER_OS="Linux",ImageOS="ubuntu24",
         RECORDER_KVM_ACL_CPU="1",RECORDER_KVM_ACL_SCOPE="recorder32-standard-ubuntu24",RUNNER_TEMP="/fixture")
assert m.scoped(env) and m.scoped({**env,"RECORDER_KVM_ACL_CPU":"2"})
scope_count=0
for k in env:
  for wrong in ("", "wrong"):
    assert not m.scoped({**env,k:wrong});scope_count+=1
assert not m.scoped({**env,"RUNNER_ENVIRONMENT":"self-hosted"})
assert not m.scoped({**env,"GITHUB_EVENT_NAME":"pull_request"})
host=dict(usable=False,hostSystem="Linux",hostArch="x86_64",logicalCpus=4,errno=13,
          effectiveUid=1001,supplementaryGroups=[4,100,117,999,1001],
          toolsPresent={"getfacl":True,"setfacl":True},
          device=dict(character=True,symlink=False,mode=0o660,uid=0,gid=993,major=10,minor=232))
assert m.plan(host,BASE) and not m.plan({**host,"usable":True},())
def refuses(fn,expected=None):
  try:fn()
  except RuntimeError as e:
    if expected: assert str(e)==expected,(str(e),expected)
  else:raise AssertionError("unexpected success")
count=0
for k,v in [("hostSystem","Darwin"),("hostArch","aarch64"),("logicalCpus",1),("errno",errno.ENOENT),
            ("effectiveUid",0),("effectiveUid","1001"),("toolsPresent",{}),("supplementaryGroups",[993])]:
  refuses(lambda:m.plan({**host,k:v},BASE));count+=1
for k,v in [("character",False),("symlink",True),("mode",0o666),("mode",0o640),("uid",1001),("gid",1001),("major",1),("minor",3)]:
  h=copy.deepcopy(host);h["device"][k]=v;refuses(lambda:m.plan(h,BASE));count+=1
for a in [(),("user::rw-","group::rw-","other::rw-"),m.expected_acl(1002),m.expected_acl(1001)]:
  refuses(lambda:m.plan(host,a));count+=1
print(f"PASS {scope_count+2} scope and {count} preflight rejection controls")
class Fake:
  def __init__(self,mode="ok",acl=BASE,already=False):
    self.a=acl;self.d=[1,2,os.makedev(10,232),0,993,0o660];self.mode=mode;self.calls=[];self.already=already
  def probe(self):
    self.calls.append("probe")
    if self.already or (self.a==m.expected_acl(1001) and self.mode!="ioctl-fails"):
      h=copy.deepcopy(host);h.pop("errno");h.update(usable=True,kvmApiVersion=12);return h
    return copy.deepcopy(host)
  def device(self):return self.d.copy()
  def acl(self):return self.a
  def grant(self,uid):
    assert uid==1001
    self.calls.append("grant")
    if self.mode=="grant-error": raise RuntimeError("command denied")
    self.a=m.expected_acl(uid)
    if self.mode=="partial-error": raise RuntimeError("command reported failure after mutation")
    if self.mode=="wrong-acl":self.a=m.expected_acl(999)
    if self.mode=="replace-device":self.d[1]=3
  def remove(self):
    self.calls.append("remove");self.a=BASE
    if self.mode=="restore-error": self.a=m.expected_acl(999)
def execute(f):
  states=[]
  def persist(s):assert not states;states.append(copy.deepcopy(s))
  def update(s):states.append(copy.deepcopy(s))
  try:return m.setup(f,persist,update),states,None
  except RuntimeError as e:return None,states,str(e)
f=Fake();st,j,e=execute(f);assert e is None and len(j)==2 and j[0]["after"] is None
assert j[1]["after"]["usable"] and st["original_acl"]==list(BASE)
assert f.a==m.expected_acl(1001)
assert m.restore(f,st)["restoration"]=="verified" and f.a==BASE
assert m.restore(f,st)["restoration"]=="already-original"
f=Fake(already=True);st,j,e=execute(f);assert e is None and f.calls==["probe"]
assert m.restore(f,st)["restoration"]=="no-change" and "grant" not in f.calls
for mode in ("grant-error","partial-error","ioctl-fails"):
  f=Fake(mode);st,j,e=execute(f)
  assert e and len(j)==2 and f.a==BASE and j[-1]["immediate_rollback"]["restoration"] in ("already-original","verified")
for mode in ("wrong-acl","replace-device"):
  f=Fake(mode);st,j,e=execute(f)
  assert e and "immediate_rollback_error" in j[-1] and "remove" not in f.calls
f=Fake("restore-error");st,j,e=execute(f);assert not e
refuses(lambda:m.restore(f,st),"original-ACL-not-restored")
f=Fake();st,j,e=execute(f);assert not e
for patch_state in ({"uid":1002},{"original_acl":[]},{"disposition":"unknown"}):
  refuses(lambda:m.restore(f,{**st,**patch_state}),"invalid-recovery-journal")
assert "remove" not in f.calls
f=Fake();st,j,e=execute(f);assert not e
f.already=True
refuses(lambda:m.restore(f,st),"original-access-denial-not-restored")
assert f.a==BASE
# Observe the exact unknown post-run ACL without modifying it; preserve the refusal gate.
f=Fake();st,j,e=execute(f);assert not e and st["granted_acl"]==list(m.expected_acl(1001))
assert m.observe(f,st,"pre-launch")["matches_expected_acl"]
assert m.observe(f,st,"media-entry")["matches_expected_acl"]
f.a=("user::rw-","user:1001:rw-","user:1002:r--","group::rw-","mask::rw-","other::---")
bad=f.a
assert not m.observe(f,st,"media-exit")["matches_expected_acl"]
assert m.observe(f,st,"restore-entry")["matches_original_device"]
refuses(lambda:m.restore(f,st),"unexpected-ACL-do-not-overwrite")
assert st["restore_gate_acl"]==list(bad) and f.a==bad and "remove" not in f.calls
assert [x["phase"] for x in st["observations"]]==list(m.PHASES)
assert not m.observation_mismatch(st,st["observations"][0])
assert m.observation_mismatch(st,st["observations"][2])
assert m.observation_mismatch(st,{"observation_error":"PermissionError"})
assert any(m.observation_mismatch(st,x) for x in st["observations"])
refuses(lambda:m.observe(f,st,"arbitrary"),"unknown-observation-phase")
f=Fake();st,j,e=execute(f);f.d[1]+=1
assert not m.observe(f,st,"restore-entry")["matches_original_device"]
refuses(lambda:m.restore(f,st),"device-replaced-do-not-modify")
assert "remove" not in f.calls
print("PASS phase observation, exact changed ACL retention, replacement/unknown refusal; no widening or overwrite")
# Simulate real journal writes to an ordinary temporary file; no device or sudo.
import tempfile
with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"journal.json"
  m.write_json(p,{"stage":"before"},exclusive=True)
  try:m.write_json(p,{"stage":"wrong"},exclusive=True)
  except FileExistsError:pass
  else:raise AssertionError("existing journal overwritten")
  assert json.loads(p.read_text())=={"stage":"before"}
  m.write_json(p,{"stage":"after"})
  assert json.loads(p.read_text())=={"stage":"after"}
  (Path(d)/"symlink").symlink_to(p)
  try:m.write_json(Path(d)/"symlink",{"stage":"wrong"},exclusive=True)
  except FileExistsError:pass
  else:raise AssertionError("symlink followed")
  assert json.loads(p.read_text())=={"stage":"after"}
print("PASS success/idempotence, no-op, immediate failure rollback, device/ACL identity, journal and restored EACCES checks")
# Verify exact command arguments using mocked subprocess; never execute a real command.
b=m.Backend()
with patch.object(m.os,"geteuid",return_value=1001), patch.object(b,"_call",return_value="\n".join(BASE)) as call:
  assert b.acl()==BASE
  call.assert_called_once_with(["/usr/bin/getfacl","-c","-n","-p","/dev/kvm"])
  call.reset_mock();b.grant(1001);call.assert_called_once_with(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","--no-mask","-m","u:1001:rw,m::rw","/dev/kvm"])
  call.reset_mock();refuses(lambda:b.grant(1002),"invalid-specific-uid");call.assert_not_called()
  b.remove();call.assert_called_once_with(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","-b","/dev/kvm"])
print("PASS fixed device and single-user command shape; no real privileged call")
w=Path(__file__).parents[1]/".github/workflows/recorder-kvm-scoped-diagnostic.yml"
text=w.read_text()
def step_guard(s, name):
  lines=s.splitlines()
  header="      - name: "+name
  starts=[i for i,line in enumerate(lines) if line==header]
  assert len(starts)==1, (name,"missing or duplicate named step")
  start=starts[0]+1
  end=next((i for i in range(start,len(lines)) if lines[i].startswith("      - ")),len(lines))
  conditions=[line for line in lines[start:end] if line.startswith("        if:")]
  assert conditions==["        if: always() && runner.environment == 'github-hosted'"], (name,conditions)
def validate(s):
  for name in ("Restore and verify original ACL even after media failure","Stop bounded read-only observer"):
    step_guard(s,name)
  for literal in ("branches: ['diagnostic/recorder32-kvm-scoped-acl']","github.repository == 'c933103/AndroidControl'",
    "github.event_name == 'push'","github.ref == '"+m.BRANCH+"'","guest-cpus: [1, 2]","application: [manager, control]","runs-on: ubuntu-24.04",
    "contents: read","if: runner.environment != 'github-hosted'","run: exit 1","if: always() && runner.environment == 'github-hosted'",
    "emulator-build: '16970787'","api-level: 35","cores: ${{ matrix.guest-cpus }}","disable-linux-hw-accel: false",
    "python3 tests/recorder-kvm-scoped-acl.py pre-launch && python3 tests/check-recorder-kvm-access.py && python3 tests/check-recorder-acceleration.py 35 kvm",
    "python3 tests/recorder-kvm-scoped-acl.py media-entry", "python3 tests/recorder-kvm-scoped-acl.py media-exit",
    "bash tests/run-recorder-media-checks.sh ${{ matrix.application }} integration ${{ matrix.guest-cpus }} kvm-control",
    "RECORDER_KVM_ACL_APPLICATION: ${{ matrix.application }}",
    "-PrecorderMediaControl=${{ matrix.application == 'control' }}",
    "name: recorder-media-api-35-kvm-scoped-ubuntu24-${{ matrix.guest-cpus }}cpu-${{ matrix.application }}",
    "RECORDER_EMULATOR_COMPARISON: ${{ format('37.3.10-kvm{0}', matrix.guest-cpus) }}",
    "path: recorder-media-results"):
    assert literal in s,literal
  lines={line.strip() for line in s.splitlines()}
  assert "runs-on: ubuntu-24.04" in lines and "guest-cpus: [1, 2]" in lines and "application: [manager, control]" in lines
  assert "contents: read" in lines and "disable-linux-hw-accel: false" in lines
  assert "emulator-build: '16970787'" in lines and "api-level: 35" in lines
  pos=[s.index(x) for x in ("Build unchanged debug signing configuration","recorder-kvm-scoped-acl.py setup","uses: reactivecircus/android-emulator-runner@a421e43855164a8197daf9d8d40fe71c6996bb0d","recorder-kvm-scoped-acl.py restore","uses: actions/upload-artifact@v4")]
  assert pos==sorted(pos)
  assert "pull_request:" not in s and "workflow_dispatch:" not in s and "chmod" not in s and "udev" not in s
  assert "tests/test-recorder-kvm-access.py" in s
validate(text)
mutations=[("guest-cpus: [1, 2]","guest-cpus: [2, 2]"),
           ("application: [manager, control]","application: [manager, manager]"),
           ("RECORDER_KVM_ACL_APPLICATION: ${{ matrix.application }}","RECORDER_KVM_ACL_APPLICATION: manager"),
           ("-PrecorderMediaControl=${{ matrix.application == 'control' }}","-PrecorderMediaControl=false"),
           ("run-recorder-media-checks.sh ${{ matrix.application }} integration","run-recorder-media-checks.sh manager integration"),
           ("cpu-${{ matrix.application }}","cpu"),("ubuntu-24.04","ubuntu-24.04-large"),
           ("contents: read","contents: write"),("emulator-build: '16970787'","emulator-build: '16970788'"),
           ("api-level: 35","api-level: 34"),("disable-linux-hw-accel: false","disable-linux-hw-accel: true"),
           ("if: always() && runner.environment == 'github-hosted'","if: success()"),
           ("github.event_name == 'push'","github.event_name == 'pull_request'"),
           ("kvm-control","decoder-only"),("recorder-kvm-scoped-acl.py restore","echo skip"),
           ("path: recorder-media-results","path: ."),("runner.environment != 'github-hosted'","runner.environment == 'github-hosted'")]
for name in ("Restore and verify original ACL even after media failure","Stop bounded read-only observer"):
  original="      - name: "+name+"\n        if: always() && runner.environment == 'github-hosted'"
  for altered in ("      - name: "+name,
                  "      - name: "+name+"\n        if: success()",
                  "      - name: "+name+"\n        if: always()",
                  original+"\n        if: success()"):
    changed=text.replace(original,altered,1)
    assert changed!=text
    try:validate(changed)
    except (AssertionError,ValueError):pass
    else:raise AssertionError("unsafe named step mutation accepted: "+name)
print("PASS 8 independent restore/observer-stop guard negative controls")
for before,after in mutations:
  changed=text.replace(before,after,1);assert changed!=text
  try:validate(changed)
  except (AssertionError,ValueError):pass
  else:raise AssertionError("unsafe workflow mutation accepted: "+before)
print(f"PASS {len(mutations)} workflow negative controls; original ordinary workflow untouched")

# A verified early loss of the named entry can leave only our redundant mask.
# Exercise the guard using ordinary fixtures and mocked VM handles.
f=Fake();st,_,_=execute(f)
pre=m.observe(f,st,"pre-launch")
t=pre["monotonic_ns"]
tag=0xffffffff
base=[[1,6,tag],[4,6,tag],[16,6,tag],[32,0,tag]]
dev=dict(identity=f.device(),character=True,symlink=False)
ctx=dict(active_user=None, active_session_present=False)
event=dict(ACTION="change",SEQNUM="10",DEVNAME=m.DEV,DEVPATH="/devices/virtual/misc/kvm",SUBSYSTEM="misc")
rows=[dict(kind="start",monitor_started=True,context=ctx),
      dict(kind="acl",value=dict(dev,acl_errno=errno.ENODATA)),
      dict(kind="acl",value=dict(dev,acl=[base[0],[2,6,1001],*base[1:]])),
      dict(kind="kvm-udev",event=dict(event,origin="KERNEL")),
      dict(kind="kvm-udev",event=dict(event,origin="UDEV",CURRENT_TAGS=":seat:uaccess:")),
      dict(kind="acl",value=dict(dev,acl=base)),dict(kind="seat",context=ctx)]
for i,row in enumerate(rows):row["monotonic_ns"]=t-25+i*10
assert m.revocation_trace(st,rows)
for n,edits in [(0,dict(monitor_started=False)),(1,dict(value=dict(dev,acl_errno=13))),
                (2,dict(value=dict(dev,acl=base))),(3,dict(event=dict(event,origin="KERNEL",SEQNUM="12"))),
                (4,dict(event=dict(event,origin="UDEV",CURRENT_TAGS=":seat:"))),
                (4,dict(event=dict(event,origin="UDEV",CURRENT_TAGS=":uaccess:",ACTION="remove"))),
                (5,dict(value=dict(dev,identity=[0]*6,acl=base))),
                (5,dict(value=dict(dev,acl=base+[[2,6,1002]]))),
                (6,dict(context=dict(active_user=1001,active_session_present=True)))]:
    bad=copy.deepcopy(rows);bad[n].update(edits)
    assert not m.revocation_trace(st,bad)
assert not m.revocation_trace(st,rows[:3]+rows[5:])
assert not m.revocation_trace(st,rows+[rows[-2]])
with patch.object(b,"_call") as command:
    b.remove_mask()
    command.assert_called_once_with(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","--no-mask","-x","m",m.DEV])
f.a=m.RESIDUAL
with tempfile.TemporaryDirectory() as folder:
    prev=os.getcwd()
    try:
        os.chdir(folder)
        path=Path("recorder-media-results/kvm-acl-observer.jsonl")
        path.parent.mkdir()
        refuses(lambda:m.restore(f,st),"unexpected-ACL-do-not-overwrite")
        path.write_text("".join(json.dumps(r)+"\n" for r in rows))
        assert m.confirmed_revocation(f,st)
        f.already=True
        refuses(lambda:m.restore(f,st),"unexpected-ACL-do-not-overwrite")
        f.already=False
        vm=dict(pid=400,vm_fds=1,vcpu_fds=2)
        for phase in ("media-entry","media-exit"):
            entry=m.observe(f,st,phase)
            with patch.object(m,"running_vm",side_effect=RuntimeError("no-live-VM")):
                refuses(lambda:m.verify_media(f,st,entry),"no-live-VM")
            if phase=="media-exit":
                with patch.object(m,"running_vm",return_value=dict(vm,pid=401)):
                    refuses(lambda:m.verify_media(f,st,entry),"emulator-changed")
            with patch.object(m,"running_vm",return_value=vm):
                m.verify_media(f,st,entry)
            assert not m.observation_mismatch(st,entry)
        f.remove_mask=lambda:setattr(f,"a",BASE)
        assert m.restore(f,st)["restoration"]=="verified-after-observed-revocation"
        assert f.calls.count("grant")==1 and "remove" not in f.calls
    finally:
        os.chdir(prev)
print("PASS paired event, exact mask, denial, live VM, identity and narrow cleanup controls")
