"""Recorder lab only: bracket a guest CLOCK_BOOTTIME reading with host monotonic time."""
import re
import secrets
import subprocess
import time

_REPLY = re.compile(rb"boottime-v1 ([a-f0-9]{32}) ([0-9]{10,20})\r?\n")

def collect(command_prefix, *, timeout=2, attempts=5, max_rtt_ns=100_000_000):
    """Pass the exact guest binary command as the prefix, pinned to the tested emulator."""
    if not command_prefix or not 1 <= attempts <= 12 or timeout <= 0 or max_rtt_ns <= 0:
        raise ValueError("invalid command, attempt, timeout or RTT budget")
    samples = []
    for _ in range(attempts):
        nonce = secrets.token_hex(16)
        command = [*command_prefix, nonce]
        before = time.monotonic_ns()
        try:
            p = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            continue
        after = time.monotonic_ns()
        if p.returncode or not 0 < after - before <= max_rtt_ns:
            continue
        match = _REPLY.fullmatch(p.stdout)
        if match is None or match[1].decode("ascii") != nonce:
            continue
        guest = int(match[2])
        if not 0 <= guest <= 2**63 - 1:
            continue
        samples.append({"hostSendNs": before, "guestBoottimeNs": guest,
                        "hostReplyNs": after, "requestNonce": nonce})
    return samples  # Empty is unavailable; never substitute wall time or RTT midpoint.
