"""Use the already authorized scoped ACL diagnostic guard, without changing it."""
import hashlib
import importlib.util
import os
from pathlib import Path

ACL_BLOB='97ace2ec496ec93dcad7115caee7a81497fa33bc'

def git_blob(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()

def scoped(app,cpu,trace):
    path=Path(__file__).with_name('recorder-kvm-scoped-acl.py')
    if git_blob(path.read_bytes())!=ACL_BLOB:
        return False
    spec=importlib.util.spec_from_file_location('original_acl',path)
    acl=importlib.util.module_from_spec(spec);spec.loader.exec_module(acl)
    e=os.environ
    return (acl.scoped(e) and app in ('manager','control') and cpu in ('1','2')
            and trace in ('off','on')
            and e.get('RECORDER_KVM_ACL_APPLICATION')==app
            and e.get('RECORDER_KVM_ACL_CPU')==cpu
            and e.get('RECORDER_KVM_TRACE_MODE')==trace
            and e.get('RECORDER_EMULATOR_COMPARISON')=='37.3.10-kvm'+cpu
            and e.get('RECORDER_DIAGNOSTIC_HOST_PRESSURE')=='1')
