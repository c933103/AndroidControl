#!/usr/bin/env python3
"""Purely local ordinary-file control. Never reads or modifies /dev/kvm."""
import ctypes as c, ctypes.util, json, pathlib, tempfile, os
lib=c.CDLL(ctypes.util.find_library("acl"),use_errno=True)
P=c.c_void_p
def bind(name,restype,args):
 f=getattr(lib,name); f.restype=restype; f.argtypes=args; return f
from_text=bind('acl_from_text',P,[c.c_char_p])
get_file=bind('acl_get_file',P,[c.c_char_p,c.c_int])
set_file=bind('acl_set_file',c.c_int,[c.c_char_p,c.c_int,P])
get_entry=bind('acl_get_entry',c.c_int,[P,c.c_int,c.POINTER(P)])
get_tag=bind('acl_get_tag_type',c.c_int,[P,c.POINTER(c.c_int)])
delete=bind('acl_delete_entry',c.c_int,[P,P])
calc=bind('acl_calc_mask',c.c_int,[c.POINTER(P)])
to_text=bind('acl_to_text',P,[P,c.POINTER(c.c_ssize_t)])
free=bind('acl_free',c.c_int,[P])
ACCESS=0x8000; USER=0x02; FIRST=0; NEXT=1
def check(v): 
 if v<0:raise OSError(c.get_errno(),os.strerror(c.get_errno()))
 return v
def text(path):
 a=get_file(os.fsencode(path),ACCESS); assert a, (c.get_errno(),os.strerror(c.get_errno()))
 n=c.c_ssize_t(); t=to_text(a,c.byref(n)); assert t
 s=c.string_at(t,n.value).decode(); free(t); free(a)
 return s.splitlines()
def apply(path,acl):
 a=from_text(acl.encode());assert a; check(set_file(os.fsencode(path),ACCESS,a));free(a)
def systemd_flush(path):
 # v255.4 devnode_acl.c flush_acl/delete+acl_calc_mask+set_file path,
 # recreated for a regular owned temp file. No daemon or permission changes.
 a=P(get_file(os.fsencode(path),ACCESS)); assert a
 entry=P(); r=get_entry(a,FIRST,c.byref(entry)); changed=False
 while check(r)>0:
  tag=c.c_int(); check(get_tag(entry,c.byref(tag)))
  if tag.value==USER:check(delete(a,entry));changed=True
  r=get_entry(a,NEXT,c.byref(entry))
 if changed:check(calc(c.byref(a)));check(set_file(os.fsencode(path),ACCESS,a))
 free(a)
with tempfile.TemporaryDirectory(prefix="acl-control-",dir=os.environ.get("ACL_TEST_TMPDIR",".")) as d:
 p=pathlib.Path(d)/"owned-regular-file"; p.touch(); p.chmod(0o660)
 baseline=text(p)
 uid=os.getuid()
 apply(p,f"user::rw-\nuser:{uid}:rw-\ngroup::rw-\nmask::rw-\nother::---\n")
 before=text(p); s=p.stat(); systemd_flush(p); after=text(p); t=p.stat()
 assert baseline==["user::rw-","group::rw-","other::---"],baseline
 assert after==["user::rw-","group::rw-","mask::rw-","other::---"],after
 assert s.st_ino==t.st_ino and s.st_mode==t.st_mode and s.st_uid==t.st_uid and s.st_gid==t.st_gid
 print(json.dumps({"baseline":baseline,"before":before,"after":after,"identity_and_mode_unchanged":True,"scope":"owned regular file, no daemon or device access"},indent=2))
