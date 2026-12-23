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
    def remove_mask(self):
        # Remove only the redundant mask; never replace an entire unexpected ACL.
        self._call(["/usr/bin/sudo","-n","--","/usr/bin/setfacl","--no-mask","-x","m",DEV])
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
    if (entry.get("phase") in ("media-entry","media-exit") and entry.get("revocation_verified")
            and entry.get("matches_original_device") and entry.get("acl") == list(RESIDUAL)
            and entry.get("live_vm") and not entry.get("observation_error")):
        return False
    return bool(entry.get("observation_error") or (state.get("disposition") == "single-user-acl"
        and not (entry.get("matches_original_device") and entry.get("matches_expected_acl"))))


# The grant added a mask matching the group bits. A seat refresh may remove
# only the named user while an already-created VM continues to run.
RESIDUAL = ("user::rw-", "group::rw-", "mask::rw-", "other::---")


def revocation_trace(state, rows):
    """Require an exact baseline -> grant -> revocation, on one device."""
    uid = state["uid"]
    after = state.get("after") or {}
    if (state.get("original_acl") != list(BASE)
            or state.get("granted_acl") != list(expected_acl(uid))
            or not after.get("usable") or after.get("kvmApiVersion") != 12
            or state["before"].get("errno") != errno.EACCES
            or state["before"].get("effectiveUid") != uid):
        return False
    phases = state.get("observations", [])
    if not phases or phases[0]["phase"] != "pre-launch" or observation_mismatch(state, phases[0]):
        return False
    if any(a["monotonic_ns"] > b["monotonic_ns"] for a,b in zip(rows,rows[1:])):
        return False
    if not rows or rows[0]["kind"] != "start" or not rows[0].get("monitor_started"):
        return False
    if any(r["kind"] not in ("start","acl","seat","kvm-udev") for r in rows):
        return False
    samples = [r for r in rows if r["kind"] == "acl"]
    if len(samples) != 3:
        return False
    undef = 0xffffffff
    base = [[1,6,undef],[4,6,undef],[16,6,undef],[32,0,undef]]
    grant = [base[0],[2,6,uid],*base[1:]]
    identity = dict(identity=state["device"],character=True,symlink=False)
    if [r["value"] for r in samples] != [
        dict(identity, acl_errno=errno.ENODATA), dict(identity, acl=grant), dict(identity, acl=base)
    ]:
        return False
    start, lost = phases[0]["monotonic_ns"], samples[2]["monotonic_ns"]
    if not samples[1]["monotonic_ns"] <= start < lost:
        return False
    for r in rows:
        if r["kind"] in ("start","seat"):
            ctx = r["context"]
            if ctx["active_session_present"] or ctx["active_user"] is not None:
                return False
    # Events and ACL samples are read separately, so tolerate either order.
    pairs = {}
    for r in rows:
        if r["kind"] != "kvm-udev":
            continue
        e = r["event"]
        if (e.get("ACTION") != "change" or e.get("DEVNAME") != DEV or
                e.get("DEVPATH") != "/devices/virtual/misc/kvm" or e.get("SUBSYSTEM") != "misc"):
            return False
        if (r["monotonic_ns"] > start and abs(r["monotonic_ns"]-lost) <= 500_000_000
                and e.get("SEQNUM","").isdecimal()):
            if e["origin"] == "KERNEL" or (e["origin"] == "UDEV" and
                    "uaccess" in e.get("CURRENT_TAGS","").split(":")):
                pairs.setdefault(e["SEQNUM"], set()).add(e["origin"])
    return any(pair == {"KERNEL","UDEV"} for pair in pairs.values())


def confirmed_revocation(backend, state):
    if state.get("disposition") != "single-user-acl":
        return False
    path = Path("recorder-media-results/kvm-acl-observer.jsonl")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 262144:
        return False
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if not revocation_trace(state, rows):
        return False
    probe = backend.probe()
    return (probe.get("effectiveUid") == state["uid"] and probe.get("usable") is False
            and probe.get("errno") == errno.EACCES and backend.device() == state["device"]
            and backend.acl() == RESIDUAL)


def running_vm():
    """Only inspect the runner's SDK emulator. Retain counts, never cmdlines."""
    root = (Path(os.environ["ANDROID_HOME"]) / "emulator").resolve(strict=True)
    matches = []
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.geteuid():
                continue
            exe = (proc / "exe").resolve(strict=True)
            if not exe.is_relative_to(root) or not exe.name.startswith("qemu-system-x86_64"):
                continue
            refs = []
            for fd in (proc / "fd").iterdir():
                try:
                    refs.append(os.readlink(fd))
                except FileNotFoundError:
                    continue
            vms = sum(x in ("anon_inode:kvm-vm","anon_inode:[kvm-vm]") for x in refs)
            cpus = sum(x.startswith(("anon_inode:kvm-vcpu:","anon_inode:[kvm-vcpu:")) for x in refs)
            if vms and cpus == int(os.environ["RECORDER_KVM_ACL_CPU"]):
                matches.append(dict(pid=int(proc.name), vm_fds=vms, vcpu_fds=cpus))
        except (OSError, ValueError):
            continue
    if len(matches) != 1:
        raise RuntimeError("live-emulator-KVM-not-confirmed")
    return matches[0]


def verify_media(backend, state, entry):
    if entry["phase"] not in ("media-entry", "media-exit"):
        raise RuntimeError("not-a-media-phase")
    earlier = state["observations"][:-1]
    expected = ["pre-launch"] + (["media-entry"] if entry["phase"] == "media-exit" else [])
    if [e["phase"] for e in earlier] != expected or any(observation_mismatch(state,e) for e in earlier):
        raise RuntimeError("invalid-earlier-phase")
    if not observation_mismatch(state, entry):
        if any(e.get("revocation_verified") for e in earlier):
            raise RuntimeError("unexpected-renewed-access")
        return
    if not (entry.get("matches_original_device") and entry.get("acl") == list(RESIDUAL)
            and confirmed_revocation(backend,state)):
        raise RuntimeError("unexpected-state-at-" + entry["phase"])
    vm = running_vm()
    if earlier[-1].get("live_vm",vm) != vm:
        raise RuntimeError("emulator-changed")
    entry.update(revocation_verified=True,live_vm=vm)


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
    if current == RESIDUAL and confirmed_revocation(backend, state):
        backend.remove_mask()
        if backend.device() != state["device"] or backend.acl() != BASE:
            raise RuntimeError("original-ACL-not-restored")
        return verified_result("verified-after-observed-revocation")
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
            try:
                if argv[1] == "pre-launch":
                    if observation_mismatch(state, entry):
                        raise RuntimeError("unexpected-state-at-pre-launch")
                else:
                    verify_media(backend, state, entry)
            except Exception:
                entry["observation_error"] = "verification-failed"
                raise
            finally:
                write_json(journal,state); write_json(receipt,state)
            return 0
        observe(backend,state,"restore-entry")
        try: state["final_restore"] = restore(backend,state)
        except Exception as e:
            state["final_restore_error"] = str(e)
            write_json(receipt,state); raise
        write_json(receipt,state)
    return 0

if __name__ == "__main__": raise SystemExit(main(sys.argv))
