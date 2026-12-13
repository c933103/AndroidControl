"""Optional, bounded guest trace around the exact synthetic recorder command."""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

RESULTS = Path("recorder-media-results")
FINGERPRINT = "google/sdk_gphone64_x86_64/emu64xa:15/AE3A.240806.043/12960925:userdebug/dev-keys"
MAX_TRACE_BYTES = 12 * 1024 * 1024
CONFIG = b"""
duration_ms: 180000
buffers { size_kb: 8192 fill_policy: RING_BUFFER }
buffers { size_kb: 512 fill_policy: DISCARD }
data_sources {
  config {
    name: "linux.ftrace"
    target_buffer: 0
    ftrace_config {
      ftrace_events: "sched/sched_switch"
      ftrace_events: "sched/sched_waking"
      ftrace_events: "sched/sched_wakeup_new"
      ftrace_events: "sched/sched_process_exit"
      ftrace_events: "binder/binder_transaction"
      ftrace_events: "binder/binder_transaction_received"
      compact_sched { enabled: true }
    }
  }
}
data_sources {
  config {
    name: "linux.process_stats"
    target_buffer: 1
    process_stats_config { scan_all_processes_on_start: true }
  }
}
"""


def adb(*args, timeout=8, payload=None):
    return subprocess.run(
        ["adb", *args],
        check=False,
        input=payload,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
    )


def shell(cmd, timeout=8, payload=None):
    return adb("shell", cmd, timeout=timeout, payload=payload)


def current_identity():
    c = shell(
        "getprop ro.kernel.qemu; getprop ro.build.fingerprint; "
        "cat /sys/devices/system/cpu/online"
    )
    return c.returncode == 0 and c.stdout.decode("ascii", errors="replace").splitlines() == [
        "1", FINGERPRINT, "0",
    ]


def start(guest_path, receipt):
    res = shell(
        f"perfetto --background-wait --txt -c - -o {guest_path}",
        timeout=24,
        payload=CONFIG,
    )
    pids = re.findall(rb"(?m)^([1-9][0-9]*)\s*$", res.stdout)
    receipt["startReturncode"] = res.returncode
    if res.returncode != 0 or len(pids) != 1:
        return None
    return int(pids[0])


def stop_and_save(pid, guest_path, receipt):
    # Match the unique output path in the process arguments before sending a
    # signal. If it already reached duration or exited, do not signal another PID.
    owned = f"tr '\\000' '\\n' </proc/{pid}/cmdline 2>/dev/null | grep -Fxq {guest_path}"
    stopped = shell(f"if {owned}; then kill -INT {pid} && echo signalled; else echo ended; fi")
    if stopped.returncode != 0:
        return "stop-unverified"
    mode = stopped.stdout.strip().decode("ascii", errors="replace")
    if mode not in {"signalled", "ended"}:
        return "stop-unverified"
    receipt["stop"] = mode
    # A process that has exited or become a zombie has closed its file
    # descriptors. Check again before trusting the remote exact byte count.
    end = time.monotonic() + 12
    done = False
    while time.monotonic() < end:
        check = shell(
            f"if {owned}; then echo running; else echo ended; fi",
            timeout=3,
        )
        if check.returncode == 0 and check.stdout.strip() == b"ended":
            done = True
            break
        time.sleep(0.3)
    if not done:
        return "trace-close-unverified"
    stat = shell(f"stat -c %s {guest_path}")
    size = stat.stdout.strip()
    if stat.returncode != 0 or not size.isdigit() or not 64 <= int(size) <= MAX_TRACE_BYTES:
        return "trace-size-unverified"
    data = adb("exec-out", "cat", guest_path, timeout=22)
    if data.returncode != 0 or len(data.stdout) != int(size):
        return "trace-copy-incomplete"
    temp = RESULTS / ".guest-sched.partial"
    temp.write_bytes(data.stdout)
    temp.replace(RESULTS / "guest-sched.perfetto-trace")
    receipt["bytes"] = len(data.stdout)
    receipt["sha256"] = hashlib.sha256(data.stdout).hexdigest()
    return "captured-unparsed"


def run(command):
    RESULTS.mkdir(parents=True, exist_ok=True)
    status_path = RESULTS / "guest-trace-status.json"
    (RESULTS / "guest-sched.perfetto-trace").unlink(missing_ok=True)
    receipt = {
        "scope": "Disposable Android 15 x86_64 r9 emulator and synthetic audio only",
        "status": "guest-not-verified",
        "configSha256": hashlib.sha256(CONFIG).hexdigest(),
        "requestedEvents": ["sched_switch", "sched_waking", "sched_wakeup_new",
                            "sched_process_exit", "binder_transaction", "binder_transaction_received"],
    }
    path = f"/data/misc/perfetto-traces/recorder-{uuid.uuid4().hex}.pftrace"
    pid = None
    eligible = False
    try:
        eligible = current_identity()
        if eligible:
            pid = start(path, receipt)
            receipt["status"] = "running" if pid else "trace-not-started"
    except (OSError, subprocess.TimeoutExpired) as e:
        receipt["traceError"] = type(e).__name__
        receipt["status"] = "trace-unavailable"
    try:
        # Do not alter original command arguments, environment, or its status.
        result = subprocess.run(command, check=False)
        rc = result.returncode
        receipt["originalExitCode"] = rc
    finally:
        if pid:
            try:
                receipt["status"] = stop_and_save(pid, path, receipt)
            except (OSError, subprocess.TimeoutExpired) as e:
                receipt["status"] = "trace-collection-error"
                receipt["traceError"] = type(e).__name__
        if eligible:
            try:
                receipt["guestOutputRemoved"] = shell(f"rm -f {path}").returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                receipt["guestOutputRemoved"] = False
        status_path.write_text(json.dumps(receipt, sort_keys=True) + "\n", encoding="utf-8")
    return rc if rc >= 0 else 128 - rc


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "--":
        sys.exit("supply the original recorder command after --")
    sys.exit(run(sys.argv[2:]))
