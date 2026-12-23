#!/usr/bin/env python3
"""Bounded nonprivileged observations of the scoped KVM diagnostic only."""
import importlib.util, json, os, pathlib, re, selectors, stat, struct, subprocess, time
P = pathlib.Path
spec=importlib.util.spec_from_file_location("guard",P(__file__).with_name("recorder-kvm-scoped-acl.py"))
guard=importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
MAX_SECONDS=1500
DEV="/dev/kvm"
FIELDS={"ACTION","DEVPATH","DEVNAME","SUBSYSTEM","SEQNUM","TAGS","CURRENT_TAGS","ID_SEAT"}
def timestamp():return {"utc_ns":time.time_ns(),"monotonic_ns":time.monotonic_ns()}
def filter_event(lines):
    props={}
    origin=None
    for line in lines:
        if line.startswith(("KERNEL[","UDEV  [","UDEV [")):
            origin=line.split("[",1)[0].strip()
        if "=" in line:
            k,v=line.split("=",1)
            if k in FIELDS:props[k]=v[:512]
            elif k=="EVENT" and v in ("create","destroy"):props[k]=v
            elif k in ("CREATED","COUNT","PID") and re.fullmatch(r"[0-9]{1,20}", v):props[k]=v
    if props.get("SUBSYSTEM")!="misc" or not (props.get("DEVNAME")==DEV or props.get("DEVPATH","").endswith("/misc/kvm")):return None
    if not origin:return None
    return {"origin":origin,**props}
def numeric_acl(data):
    if len(data)<4 or (len(data)-4)%8 or struct.unpack_from("<I",data)[0]!=2:raise ValueError("unexpected ACL format")
    return [list(struct.unpack_from("<HHI",data,i)) for i in range(4,len(data),8)]
def snapshot(path):
    try:
        s=os.lstat(path)
        value={"identity":[s.st_dev,s.st_ino,s.st_rdev,s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode)],"character":stat.S_ISCHR(s.st_mode),"symlink":stat.S_ISLNK(s.st_mode)}
        if value["symlink"]:return value
        try:value["acl"]=numeric_acl(os.getxattr(path,"system.posix_acl_access",follow_symlinks=False))
        except OSError as e:value["acl_errno"]=e.errno
        return value
    except OSError as e:return {"stat_errno":e.errno}
def fixed_output(argv):
    try:
        r=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,timeout=2)
        return r.stdout[:8192] if r.returncode==0 else ""
    except (OSError,subprocess.TimeoutExpired):return ""
def seat_context():
    # Only named KVM properties, numeric active user, and presence of a seat.
    # Never collect arbitrary device output, usernames, session IDs or environment.
    b=fixed_output(["/usr/bin/udevadm","info","--query=property","--name=/dev/kvm"])
    props={}
    for line in b.splitlines():
        if "=" in line:
            k,v=line.split("=",1)
            if k in FIELDS:props[k]=v[:512]
    s=fixed_output(["/usr/bin/loginctl","show-seat","seat0","-p","ActiveSession","--value"]).strip()
    user=None
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}",s):
        x=fixed_output(["/usr/bin/loginctl","show-session",s,"-p","User","--value"]).strip()
        if x.isdecimal():user=int(x)
    return {"device_props":props,"active_session_present":bool(s),"active_user":user}
def observe(stop,ready,out,seconds=MAX_SECONDS):
    p=None; sel=selectors.DefaultSelector(); buf=b""; lines=[]; prior=None
    with open(out,"x",encoding="utf8") as f:
        def record(kind,**kw):
            f.write(json.dumps({"kind":kind,**timestamp(),**kw},sort_keys=True)+"\n");f.flush()
        try:
            try:
                p=subprocess.Popen(["/usr/bin/stdbuf","-oL","/usr/bin/udevadm","monitor","--kernel","--udev","--subsystem-match=misc","--property"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                os.set_blocking(p.stdout.fileno(),False);sel.register(p.stdout,selectors.EVENT_READ)
            except OSError as e:record("monitor-unavailable",errno=e.errno)
            record("start",monitor_started=p is not None,context=seat_context())
            prior=snapshot(DEV);record("acl",value=prior)
            ready.touch(exist_ok=False)
            deadline=time.monotonic()+seconds
            while not stop.exists() and time.monotonic()<deadline:
                for k,_ in sel.select(.1):
                    try:chunk=os.read(k.fd,4096)
                    except BlockingIOError:continue
                    if not chunk:sel.unregister(k.fileobj);record("monitor-ended");continue
                    buf+=chunk
                    while b"\n" in buf:
                        line,buf=buf.split(b"\n",1);line=line.decode("utf8","replace").strip()
                        if not line:
                            event=filter_event(lines)
                            if event:record("kvm-udev",event=event)
                            lines=[]
                        elif len(lines)<64:lines.append(line[:1024])
                    if len(buf)>8192:buf=b"";lines=[]
                current=snapshot(DEV)
                if current!=prior:
                    record("acl",value=current)
                    record("seat",context=seat_context())
                    prior=current
            record("end",stopped=stop.exists(),last=snapshot(DEV))
        finally:
            if p is not None:
                p.terminate()
                try:p.wait(timeout=2)
                except subprocess.TimeoutExpired:p.kill();p.wait(timeout=2)
            sel.close()
if __name__=="__main__":
    if not guard.scoped(os.environ):raise SystemExit("Refusing outside the scoped hosted diagnostic")
    tmp=P(os.environ["RUNNER_TEMP"])
    results=P("recorder-media-results");results.mkdir(exist_ok=True)
    observe(tmp/"recorder32-acl-observer.stop",tmp/"recorder32-acl-observer.ready",results/"kvm-acl-observer.jsonl")
