import importlib.util, pathlib, struct, tempfile
from unittest.mock import patch
p=pathlib.Path(__file__).with_name("recorder-kvm-acl-observer.py")
s=importlib.util.spec_from_file_location("obs",p);o=importlib.util.module_from_spec(s);s.loader.exec_module(o)
event=["UDEV  [123.1] change /devices/virtual/misc/kvm (misc)","ACTION=change","DEVNAME=/dev/kvm","DEVPATH=/devices/virtual/misc/kvm","SUBSYSTEM=misc","SEQNUM=42","SECRET=should-not-be-retained"]
assert o.filter_event(event)=={"origin":"UDEV","ACTION":"change","DEVNAME":"/dev/kvm","DEVPATH":"/devices/virtual/misc/kvm","SUBSYSTEM":"misc","SEQNUM":"42"}
assert o.filter_event([x.replace("kvm","other") for x in event]) is None
assert o.filter_event(event[1:]) is None
assert o.filter_event([x.replace("SUBSYSTEM=misc","SUBSYSTEM=net") for x in event]) is None
assert o.filter_event([x.replace("UDEV  [","KERNEL[") for x in event])["origin"]=="KERNEL"
acl=struct.pack("<IHHIHHI",2,1,6,0xffffffff,2,6,1001)
assert o.numeric_acl(acl)==[[1,6,0xffffffff],[2,6,1001]]
for bad in [b"",acl[:-1],struct.pack("<I",3)]:
    try:o.numeric_acl(bad)
    except ValueError:pass
    else:raise AssertionError("bad ACL accepted")
with tempfile.TemporaryDirectory() as d:
    path=pathlib.Path(d)/"fixture";path.touch()
    snap=o.snapshot(path);assert snap["character"] is False and snap["symlink"] is False
    link=path.with_name("link");link.symlink_to(path)
    assert o.snapshot(link)["symlink"] is True and "acl" not in o.snapshot(link)
    assert "stat_errno" in o.snapshot(path.with_name("missing"))
with patch.object(o,"fixed_output",side_effect=["DEVNAME=/dev/kvm\nTAGS=:uaccess:\nSECRET=skip\n","c2\n","1001\n"]):
    assert o.seat_context()=={"device_props":{"DEVNAME":"/dev/kvm","TAGS":":uaccess:"},"active_session_present":True,"active_user":1001}
with patch.object(o,"fixed_output",side_effect=["","invalid session name\n"]):
    assert o.seat_context()["active_user"] is None
print("PASS 14 observer filtering, ACL decoding, symlink and seat controls")
# Exercise the bounded streaming lifecycle with a harmless local fake monitor.
# No /dev/kvm, udev or logind is accessed.
import sys, subprocess, threading, time, json
with tempfile.TemporaryDirectory() as d:
    root=pathlib.Path(d); node=root/"fixture";node.touch();node.chmod(0o600)
    orig=subprocess.Popen
    def spawn(argv,**kw):
        assert argv[:4]==["/usr/bin/stdbuf","-oL","/usr/bin/udevadm","monitor"]
        return orig([sys.executable,"-u","-c","import time;print('KERNEL[0.1] change /devices/virtual/misc/kvm (misc)\\nSUBSYSTEM=misc\\nDEVPATH=/devices/virtual/misc/kvm\\nDEVNAME=/dev/kvm\\nACTION=change\\nSEQNUM=42\\n\\n',flush=True);time.sleep(5)"],**kw)
    stop=root/"stop";ready=root/"ready";out=root/"result.jsonl"
    errors=[]
    def runner():
        try:o.observe(stop,ready,out,4)
        except Exception as e:errors.append(e)
    with patch.object(o,"DEV",str(node)),patch.object(o,"seat_context",return_value={"active_user":None}),patch.object(o.subprocess,"Popen",side_effect=spawn):
        thread=threading.Thread(target=runner);thread.start()
        deadline=time.monotonic()+2
        while not ready.exists() and time.monotonic()<deadline:time.sleep(.02)
        assert ready.exists();node.chmod(0o640)
        deadline=time.monotonic()+2
        while time.monotonic()<deadline:
            if sum(json.loads(line)["kind"]=="acl" for line in out.read_text().splitlines())>=2:break
            time.sleep(.05)
        stop.touch();thread.join(6);assert not thread.is_alive() and not errors,errors
    rows=[json.loads(line) for line in out.read_text().splitlines()]
    assert [x["value"]["identity"][-1] for x in rows if x["kind"]=="acl"]==[0o600,0o640]
    assert len([x for x in rows if x["kind"]=="kvm-udev" and x["event"]["SEQNUM"]=="42"])==1
    assert rows[-1]["kind"]=="end" and rows[-1]["stopped"] is True
    assert all(rows[i]["monotonic_ns"]<=rows[i+1]["monotonic_ns"] for i in range(len(rows)-1))
print("PASS bounded streaming observer lifecycle, ACL transition and exact event receipt")

# Kernel-origin lifecycle fields only; never retain STATS_PATH or arbitrary strings.
lifecycle=event+["EVENT=create","PID=321","CREATED=10","COUNT=1","STATS_PATH=/private/example"]
assert o.filter_event(lifecycle)=={**o.filter_event(event),"EVENT":"create","PID":"321","CREATED":"10","COUNT":"1"}
assert o.filter_event(event+["EVENT=destroy","PID=321","CREATED=10","COUNT=0"])["EVENT"]=="destroy"
for field in ("PID", "CREATED", "COUNT"):
    for invalid in ("-1", "x", "1"*21, "1 2"):
        assert field not in o.filter_event(event+[field+"="+invalid])
assert "EVENT" not in o.filter_event(event+["EVENT=other"])
assert o.filter_event([x.replace("kvm","other") for x in lifecycle]) is None
assert "STATS_PATH" not in o.filter_event(lifecycle)
print("PASS 17 lifecycle field filtering controls")
