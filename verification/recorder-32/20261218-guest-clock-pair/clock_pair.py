"""Causal bounds, not clock synchronization; no conversion across an unverified epoch."""
import re

_REPLY = re.compile(rb"clock-pair-v1 ([a-f0-9]{32}) ([0-9]{1,19}) ([0-9]{1,19}) ([0-9]{1,19})\r?\n")

def decode(line, nonce, max_bracket_ns=1_000_000):
    match = _REPLY.fullmatch(line)
    if not match or match[1].decode("ascii") != nonce:
        return None
    lo, boot, hi = map(int, match.groups()[1:])
    if not (0 <= lo <= hi < 2**63 and 0 <= boot < 2**63 and
            hi - lo <= max_bracket_ns and boot >= lo):
        return None
    return max(0, boot - hi), boot - lo

def bound_interval(before, after, *, continuous_epoch=False):
    # The caller must independently confirm same boot and no clock discontinuity.
    if not continuous_epoch or before is None or after is None:
        return None
    lo, hi = max(before[0], after[0]), min(before[1], after[1])
    return (lo, hi) if lo <= hi else None

def monotonic_window(event_boottime_ns, offsets):
    if offsets is None or event_boottime_ns < offsets[1]:
        return None
    return event_boottime_ns - offsets[1], event_boottime_ns - offsets[0]
