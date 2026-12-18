"""Capture bounded clocks as diagnostics, never as recorder acceptance evidence."""
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path


def adb(*args):
    return subprocess.run(
        ("adb", *args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=8, check=True,
    ).stdout


def sample(remote, adb_call=adb, clock=time.monotonic_ns, nonce_factory=secrets.token_hex):
    identity = adb_call("exec-out", "cat", "/proc/sys/kernel/random/boot_id").strip()
    if not re.fullmatch(rb"[0-9a-f-]{36}", identity):
        raise ValueError("boot identity unavailable")
    nonce = nonce_factory(16)
    left = clock()
    value = adb_call("exec-out", remote, nonce).decode("ascii", "strict")
    right = clock()
    m = re.fullmatch(r"clock-pair-v1 " + nonce + r" (\d{1,19}) (\d{1,19}) (\d{1,19})\n", value)
    if not m:
        raise ValueError("invalid guest sample")
    lo, boot, hi = (int(i) for i in m.groups())
    if not (0 <= lo <= hi <= 2**63-1 and 0 <= boot <= 2**63-1
            and 0 < right-left <= 50_000_000 and hi-lo <= 1_000_000):
        raise ValueError("clock sample exceeds capture bounds")
    if adb_call("exec-out", "cat", "/proc/sys/kernel/random/boot_id").strip() != identity:
        raise ValueError("guest reboot during one sample")
    return identity, {"host_monotonic_ns": [left, right],
                      "guest_monotonic_ns": [lo, hi],
                      "guest_boottime_ns": boot,
                      "boottime_minus_monotonic_ns": [boot-hi, boot-lo]}


def main(binary, command, adb_call=adb, run=subprocess.run):
    remote = "/data/local/tmp/recorder-clock-" + secrets.token_hex(16)
    result = {"source_clock_verified": False, "causal_attribution_allowed": False}
    pre = None
    try:
        adb_call("push", binary, remote)
        adb_call("shell", "chmod", "700", remote)
        pre = sample(remote, adb_call)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        result["before_error"] = type(e).__name__
    try:
        exit_code = run(command, check=False).returncode
    finally:
        try:
            post = sample(remote, adb_call)
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            result["after_error"] = type(e).__name__
            post = None
        try:
            adb_call("shell", "rm", "-f", remote)
        except (OSError, subprocess.SubprocessError, ValueError):
            result["cleanup_error"] = True
        result["before"] = pre[1] if pre else None
        result["after"] = post[1] if post else None
        result["same_guest_boot"] = pre[0] == post[0] if pre and post else None
        try:
            Path("recorder-media-results/paired-guest-clocks.json").write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8")
        except OSError:
            print("Unable to save optional paired clock diagnostic", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1], sys.argv[2:]))
