#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 AndroidControl contributors
# SPDX-License-Identifier: Apache-2.0
"""Diagnostic-only access setup on a disposable standard GitHub-hosted Linux VM.

No production/PR lane uses this module. Never run it on a self-hosted runner.
The earlier read-only probe stays unchanged. All privileged operations have a
fixed device and exact, single-user ACL; no global mode, group or udev change.
"""
import errno
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

BRANCH = "refs/heads/diagnostic/recorder32-kvm-scoped-acl"
DEV = "/dev/kvm"
BASE = ("user::rw-", "group::rw-", "other::---")
SPEC = importlib.util.spec_from_file_location("probe", Path(__file__).with_name("check-recorder-kvm-access.py"))
probe_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe_module)

def expected_acl(uid):
    return ("user::rw-", f"user:{uid}:rw-", "group::rw-", "mask::rw-", "other::---")

def scoped(env):
    return (env.get("GITHUB_ACTIONS") == "true"
            and env.get("GITHUB_REPOSITORY", "").lower() == "c933103/androidcontrol"
            and env.get("GITHUB_EVENT_NAME") == "push"
            and env.get("GITHUB_REF") == BRANCH
            and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("RUNNER_OS") == "Linux"
            and env.get("ImageOS") == "ubuntu24"
            and env.get("RECORDER_KVM_ACL_CPU") in ("1", "2")
            and env.get("RECORDER_KVM_ACL_SCOPE") == "recorder32-standard-ubuntu24"
            and bool(env.get("RUNNER_TEMP")) and Path(env["RUNNER_TEMP"]).is_absolute())

def plan(host, acl):
    uid = host.get("effectiveUid")
    d = host.get("device", {})
    if (host.get("hostSystem") != "Linux" or host.get("hostArch") != "x86_64"
        or (host.get("logicalCpus") or 0) < 2 or not isinstance(uid, int) or uid <= 0):
        raise RuntimeError("unexpected-host")
    if host.get("usable"):
        return False
    if host.get("errno") != errno.EACCES:
        raise RuntimeError("not-a-DAC-denial")
    if (d.get("character") is not True or d.get("symlink") is not False
        or (d.get("major"), d.get("minor"), d.get("uid"), d.get("mode")) != (10, 232, 0, 0o660)
        or not isinstance(d.get("gid"), int) or d["gid"] in host.get("supplementaryGroups", [])):
        raise RuntimeError("unexpected-device-or-group")
    if host.get("toolsPresent") != {"getfacl": True, "setfacl": True} or tuple(acl) != BASE:
        raise RuntimeError("nontrivial-ACL-or-tools-unavailable")
    return True

def actual_device():
    s = os.lstat(DEV)
    if not stat.S_ISCHR(s.st_mode) or stat.S_ISLNK(s.st_mode):
        raise RuntimeError("not-original-character-device")
    return [s.st_dev, s.st_ino, s.st_rdev, s.st_uid, s.st_gid, stat.S_IMODE(s.st_mode)]

class Backend:
    def probe(self): return probe_module.probe()
    def device(self): return actual_device()
    def _call(self, argv):
        return subprocess.run(argv, check=True, text=True, capture_output=True, timeout=20).stdout
    def acl(self):
        return tuple(line.strip() for line in self._call(["/usr/bin/getfacl","-c","-n","-p",DEV]).splitlines()
                     if line.strip())
    def grant(self, uid):
        if uid != os.geteuid() or uid <= 0:
            raise RuntimeError("invalid-specific-uid")
        self._call(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","--no-mask","-m",
                    f"u:{uid}:rw,m::rw",DEV])
    def remove(self):
        self._call(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","-b",DEV])

def baseline_device(device, host):
    d = host.get("device", {})
    return (len(device) == 6 and
        (os.major(device[2]), os.minor(device[2]), device[3], device[4], device[5])
        == (10,232,d.get("uid"),d.get("gid"),d.get("mode")))

PHASES = ("pre-launch", "media-entry", "media-exit", "restore-entry")


def observe(backend, state, phase):
    """Read numeric ACL and identity, never modify permissions or expose environment."""
    if phase not in PHASES:
        raise RuntimeError("unknown-observation-phase")
    entry = {"phase": phase, "utc_ns": time.time_ns(), "monotonic_ns": time.monotonic_ns()}
    try:
        entry.update(device=backend.device(), acl=list(backend.acl()))
    except Exception as exc:
        entry["observation_error"] = type(exc).__name__
    if state.get("disposition") == "single-user-acl":
        entry["matches_original_device"] = entry.get("device") == state.get("device")
        entry["matches_expected_acl"] = entry.get("acl") == list(expected_acl(state["uid"]))
        entry["matches_original_acl"] = entry.get("acl") == list(BASE)
    state.setdefault("observations", []).append(entry)
    return entry


def observation_mismatch(state, entry):
    return bool(entry.get("observation_error") or (state.get("disposition") == "single-user-acl"
        and not (entry.get("matches_original_device") and entry.get("matches_expected_acl"))))


def restore(backend, state):
    if state["disposition"] == "already-usable":
        return {"restoration":"no-change"}
    if (state.get("disposition") != "single-user-acl"
        or state.get("original_acl") != list(BASE)
        or not isinstance(state.get("uid"),int)
        or state["uid"] != backend.probe().get("effectiveUid")
        or not baseline_device(state["device"],state["before"])):
        raise RuntimeError("invalid-recovery-journal")
    if backend.device() != state["device"]:
        raise RuntimeError("device-replaced-do-not-modify")
    current = backend.acl()
    # Keep the exact ACL observed by the refusal gate, not a prior snapshot.
    state["restore_gate_acl"] = list(current)
    def verified_result(label):
        after = backend.probe()
        if after.get("usable") or after.get("errno") != errno.EACCES:
            raise RuntimeError("original-access-denial-not-restored")
        return {"restoration":label,"acl":list(BASE),"mode":state["device"][-1],
                "post_restore_probe":after}
    if current == BASE:
        return verified_result("already-original")
    if current != expected_acl(state["uid"]):
        raise RuntimeError("unexpected-ACL-do-not-overwrite")
    backend.remove()
    if backend.device() != state["device"] or backend.acl() != BASE:
        raise RuntimeError("original-ACL-not-restored")
    return verified_result("verified")

def setup(backend, persist, update):
    host = backend.probe()
    if host.get("usable"):
        plan(host, ())
        state = {"disposition":"already-usable","before":host}
        persist(state)
        return state
    acl, device = backend.acl(), backend.device()
    plan(host, acl)
    if not baseline_device(device, host):
        raise RuntimeError("device-identity-changed")
    state = {"disposition":"single-user-acl","uid":host["effectiveUid"],"before":host,
             "device":device,"original_acl":list(acl),"after":None}
    persist(state)   # recovery journal before any mutation
    try:
        # Confirm both preconditions again immediately before the fixed command.
        if backend.device() != device or backend.acl() != BASE:
            raise RuntimeError("precondition-changed")
        backend.grant(state["uid"])
        if backend.device() != device or backend.acl() != expected_acl(state["uid"]):
            raise RuntimeError("ACL-or-mode-unexpected-after-grant")
        state["granted_acl"] = list(backend.acl())
        state["after"] = backend.probe()
        if not state["after"].get("usable") or state["after"].get("kvmApiVersion") != 12:
            raise RuntimeError("KVM-not-usable-after-ACL")
        update(state)
        return state
    except Exception:
        try:
            state["immediate_rollback"] = restore(backend, state)
        except Exception as e:
            state["immediate_rollback_error"] = str(e)
        update(state)
        raise

def write_json(path, value, exclusive=False):
    if exclusive:
        fd = os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as f: json.dump(value,f,sort_keys=True); f.write("\n")
    else:
        p = path.with_suffix(".tmp")
        fd = os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"w") as f: json.dump(value,f,sort_keys=True);f.write("\n")
        os.replace(p,path)

def main(argv):
    if len(argv) != 2 or argv[1] not in ("setup","restore",*PHASES[:-1]) or not scoped(os.environ):
        raise SystemExit("Refusing outside the named disposable diagnostic job")
    d = Path(os.environ["RUNNER_TEMP"])
    journal = d/"recorder32-kvm-scoped.json"
    results = Path("recorder-media-results"); results.mkdir(exist_ok=True)
    receipt = results/"scoped-kvm-acl.json"
    backend = Backend()
    if argv[1] == "setup":
        def persist(s): write_json(journal,s,exclusive=True); write_json(receipt,s)
        def update(s): write_json(journal,s); write_json(receipt,s)
        try:
            setup(backend,persist,update)
        except Exception as e:
            if not journal.exists(): write_json(receipt,{"error":str(e),"host":backend.probe()})
            raise
    else:
        if not journal.exists():
            if argv[1] == "restore": return 0  # setup never began a permission change
            raise RuntimeError("missing-diagnostic-journal")
        if journal.is_symlink(): raise RuntimeError("unexpected-journal-symlink")
        state = json.loads(journal.read_text())
        if argv[1] in PHASES[:-1]:
            entry = observe(backend,state,argv[1])
            write_json(journal,state); write_json(receipt,state)
            # The upstream pre-launch hook may mark its action failed and still boot.
            # Therefore the media-entry hook also refuses any earlier failed observation.
            if observation_mismatch(state,entry) or (argv[1] == "media-entry" and
                    any(observation_mismatch(state,x) for x in state["observations"])):
                raise RuntimeError("unexpected-state-at-" + argv[1])
            return 0
        observe(backend,state,"restore-entry")
        try: state["final_restore"] = restore(backend,state)
        except Exception as e:
            state["final_restore_error"] = str(e)
            write_json(receipt,state); raise
        write_json(receipt,state)
    return 0

if __name__ == "__main__": raise SystemExit(main(sys.argv))
