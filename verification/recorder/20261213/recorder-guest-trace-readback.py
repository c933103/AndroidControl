"""Scoped recorder evidence reader, not a generic Perfetto Trace Processor.

Fields from perfetto trace_packet.proto, trace_stats.proto,
ftrace_event{,_bundle}.proto, binder.proto, sched.proto and process_tree.proto.
Do not quote process command lines, transaction codes or raw packet contents.
"""
import collections
import hashlib
import json
import sys
import statistics
from pathlib import Path


def varint(b, i):
    v = 0
    for shift in range(0, 70, 7):
        if i >= len(b):
            raise ValueError("truncated varint")
        x = b[i]
        i += 1
        v |= (x & 127) << shift
        if x < 128:
            return v, i
    raise ValueError("overlong varint")


def wire(b):
    i = 0
    while i < len(b):
        tag, i = varint(b, i)
        field, kind = tag >> 3, tag & 7
        if not field:
            raise ValueError("bad field number")
        if kind == 0:
            val, i = varint(b, i)
        elif kind in (1, 2, 5):
            if kind == 2:
                count, i = varint(b, i)
            else:
                count = 8 if kind == 1 else 4
            if count > len(b) - i:
                raise ValueError("truncated field")
            val = b[i:i + count]
            i += count
        else:
            raise ValueError("unsupported field encoding")
        yield field, val


def grouped(b):
    d = collections.defaultdict(list)
    for k, v in wire(b):
        d[k].append(v)
    return d


def at(obj, field, fallback=0):
    return (obj.get(field) or [fallback])[-1]


def packed(field_list):
    for b in field_list:
        i = 0
        if isinstance(b, int):
            yield b
        else:
            while i < len(b):
                v, i = varint(b, i)
                yield v


def unpack_sched(c, when_id, task_id, state_id=None):
    t = list(packed(c[when_id]))
    tid = list(packed(c[task_id]))
    s = list(packed(c[state_id])) if state_id else [None] * len(t)
    if not len(t) == len(tid) == len(s):
        raise ValueError("compact schedule columns disagree")
    v = 0
    for d, p, q in zip(t, tid, s):
        v += d
        yield v, p, q


def read_trace(data):
    output = {k: [] for k in ("switch", "wake", "binder", "recv", "loss", "clock", "stats", "compressed")}
    tids = {}
    for k, p in wire(data):
        if k != 1 or isinstance(p, int):
            raise ValueError("unexpected top-level trace encoding")
        d = grouped(p)
        if d[50] or d[133]:
            output["compressed"].append(1)
        for tree in d[2]:
            for t in grouped(tree)[2]:
                td = grouped(t)
                if at(td, 1) and at(td, 3):
                    tids.setdefault(at(td, 1), set()).add(at(td, 3))
        for stats in d[35]:
            for buf in grouped(stats)[1]:
                bd = grouped(buf)
                output["stats"].append({f: at(bd, f) for f in (3, 13, 18, 19)})
        for b in d[1]:
            g = grouped(b)
            cpu = at(g, 1)
            if at(g, 3) or g[8]:
                output["loss"].append(cpu)
            if at(g, 5):
                output["clock"].append(at(g, 5))
            for comp in g[4]:
                c = grouped(comp)
                output["switch"].extend((t, cpu, pid, state) for t, pid, state in unpack_sched(c, 1, 3, 2))
                output["wake"].extend((t, pid) for t, pid, _ in unpack_sched(c, 7, 8))
            for ev in g[2]:
                e = grouped(ev)
                t, pid = at(e, 1), at(e, 2)
                if not t:
                    continue
                if e[4]:
                    sw = grouped(e[4][0])
                    output["switch"].append((t, cpu, at(sw, 6), at(sw, 4)))
                for field in (17, 20, 114):
                    if e[field]:
                        output["wake"].append((t, at(grouped(e[field][0]), 2)))
                if e[50]:
                    br = grouped(e[50][0])
                    output["binder"].append((t, pid, at(br, 1), at(br, 3), at(br, 4), at(br, 5)))
                if e[51]:
                    output["recv"].append((t, pid, at(grouped(e[51][0]), 1)))
    return output, tids


def classify(window, switches, wakes, tid):
    a, b = window
    state, last, cpupid = "unknown", a, None
    total = collections.Counter()
    entries = [(t, 1, p, state) for t, _, p, state in switches]
    entries += [(t, 0, pid, 0) for t, pid in wakes if tid == pid]
    for t, kind, p, raw_state in sorted(entries):
        if t >= b:
            break
        if t > last:
            total[state] += t - last
            last = t
        if kind:
            if p == tid:
                state = "running"
            elif cpupid == tid:
                # Only provably zero prev_state is claimed runnable here.
                # Nonzero may include a preemption/report bit.
                state = "runnable" if raw_state == 0 else "switched-out-nonzero"
            cpupid = p
        elif state != "running":
            state = "runnable"
    if b > last:
        total[state] += b - last
    return dict(total)


def verify_receipts(dirname):
    d = Path(dirname)
    r = json.loads((d / "report.json").read_text())
    cmd = json.loads((d / "media-command.json").read_text())
    tr = json.loads((d / "guest-trace-status.json").read_text())
    if r["pid"] != cmd["pid"] or r["runNonce"] != cmd["nonce"]:
        raise ValueError("report PID and nonce do not bind to supervisor")
    if tr["status"] != "captured-unparsed":
        return {"captureStatus": tr["status"], "mediaPassed": r.get("passed", False)}
    data = (d / "guest-sched.perfetto-trace").read_bytes()
    if (not 64 <= len(data) <= 12 * 1024 * 1024 or len(data) != tr["bytes"]
            or hashlib.sha256(data).hexdigest() != tr["sha256"]):
        raise ValueError("trace does not match capture receipt")
    events, tids = read_trace(data)
    switches = sorted(events["switch"])
    if not switches:
        return {"captureStatus": "no-scheduling-packets", "compressionObserved": bool(events["compressed"])}
    if set(x[1] for x in switches) != {0}:
        raise ValueError("trace is not the pinned single CPU")
    from_stats = sum(sum(r.values()) for r in events["stats"])
    quality = dict(kernelLossBundles=len(events["loss"]), bufferLossCountersNonzero=bool(from_stats),
                   bufferStatsPacketsReported=len(events["stats"]), nonBootClockBundles=len(events["clock"]),
                   compressedPackets=len(events["compressed"]), switchEvents=len(switches),
                   binderSendEvents=len(events["binder"]), binderReceiveEvents=len(events["recv"]))
    if from_stats or events["loss"] or events["clock"] or events["compressed"] or not events["stats"]:
        return {"captureStatus": "partial-or-unverified", **quality}
    encoders = [r["encoderFailure"]] if "encoderFailure" in r else r.get("encoderSuccess", [])
    windows = []
    for e in encoders:
        s, t = e["callerScheduler"], e["timelineElapsedNs"]
        a, b = t["loopStart"], t["loopEnd"]
        if a == b == -1 and s.get("status") == "not-started":
            windows.append({"coverage": "encoder-loop-not-started"})
            continue
        if a < switches[0][0] or b > switches[-1][0] or b <= a:
            windows.append({"coverage": "outside-trace"}); continue
        tid = s.get("callerTid")
        if not isinstance(tid, int) or isinstance(tid, bool) or tid <= 0:
            windows.append({"coverage": "caller-thread-unavailable"})
            continue
        if len(tids.get(tid, ())) > 1 or (tids.get(tid) and r["pid"] not in tids[tid]):
            windows.append({"coverage": "thread-identity-conflict"}); continue
        tids_for_pid = {key for key, vals in tids.items() if vals == {r["pid"]}} | {tid, r["pid"]}
        recvs = collections.defaultdict(list)
        for ts, receiver, key in events["recv"]:
            if a <= ts <= b:
                recvs[key].append((ts, receiver))
        direct, app = [], []
        for ts, sender, key, to_proc, to_thread, reply in events["binder"]:
            if not a <= ts <= b or reply or sender not in tids_for_pid or not to_proc or to_proc == r["pid"]:
                continue
            dest = [(when, thread) for when, thread in recvs[key] if when >= ts]
            if len(dest) == 1:
                app.append(dest[0][0] - ts)
                if sender == tid:
                    direct.append(dest[0][0] - ts)
        times = classify((a, b), switches, events["wake"], tid)
        if sum(times.values()) != b - a:
            raise ValueError("invalid schedule interval accounting")
        stat = lambda v: {"matchedSends": len(v), "maximumNs": max(v, default=None), "medianNs": statistics.median(v) if v else None}
        windows.append({"coverage": "observed-boottime-window", "callerTid": tid,
                        "threadIdentityFromProcessTree": tids.get(tid) == {r["pid"]},
                        "elapsedNs": b - a, "callerStateNs": times,
                        "schedstatRunnableNs": s["runqueueWaitNs"], "schedstatCpuNs": s["cpuNs"],
                        "callerBinderDelivery": stat(direct), "processBinderDelivery": stat(app)})
    return {"captureStatus": "parsed", **quality, "encoderWindows": windows}



# Dependency-free synthetic readback self-tests.
import tempfile
import unittest
reader = sys.modules[__name__]

def v(n):
    b = bytearray()
    while n > 127:
        b.append((n & 127) | 128)
        n >>= 7
    b.append(n)
    return bytes(b)


def scalar(n, i):
    return v(n * 8) + v(i)


def dat(n, b):
    return v(n * 8 + 2) + v(len(b)) + b


def trace(lost=False, clock=False):
    compact = dat(1, b"".join(map(v, [8, 7, 5, 10, 5]))) + dat(2, b"".join(map(v, [1, 1, 0, 0, 1]))) + dat(3, b"".join(map(v, [20, 7, 20, 7, 20])))
    waking = dat(7, v(12)) + dat(8, v(7))
    binder = dat(2, scalar(1, 16) + scalar(2, 7) + dat(50, scalar(1, 2) + scalar(3, 18)))
    recv = dat(2, scalar(1, 19) + scalar(2, 20) + dat(51, scalar(1, 2)))
    fields = scalar(1, 0) + binder + recv + dat(4, compact + waking)
    if lost:
        fields += scalar(3, 1)
    if clock:
        fields += scalar(5, 1)
    return (dat(1, dat(1, fields)) + dat(1, dat(35, dat(1, scalar(2, 15))))
            + dat(1, dat(2, dat(2, scalar(1, 7) + scalar(3, 2)))))


class ReaderTests(unittest.TestCase):
    def put(self, d, buf):
        d = Path(d)
        report = {"pid": 2, "runNonce": "test", "encoderSuccess": [{
            "callerScheduler": {"callerTid": 7, "runqueueWaitNs": 13, "cpuNs": 5},
            "timelineElapsedNs": {"loopStart": 10, "loopEnd": 33}
        }]}
        (d / "report.json").write_text(json.dumps(report))
        (d / "media-command.json").write_text('{"pid":2,"nonce":"test"}')
        (d / "guest-trace-status.json").write_text(json.dumps({
            "status": "captured-unparsed", "bytes": len(buf), "sha256": hashlib.sha256(buf).hexdigest()
        }))
        (d / "guest-sched.perfetto-trace").write_bytes(buf)
        return d

    def test_bound_intervals_and_direct_binder_delivery(self):
        with tempfile.TemporaryDirectory() as d:
            buf = trace() + dat(1, dat(36, bytes(20)))
            r = reader.verify_receipts(self.put(d, buf))
            self.assertEqual(r["captureStatus"], "parsed")
            w = r["encoderWindows"][0]
            self.assertEqual(w["callerStateNs"], {"unknown": 2, "runnable": 13, "running": 8})
            self.assertEqual(w["callerBinderDelivery"]["medianNs"], 3)
            self.assertTrue(w["threadIdentityFromProcessTree"])

    def test_fail_closed_loss_clock_and_wrong_sha(self):
        with tempfile.TemporaryDirectory() as d:
            for buf in (trace(lost=True), trace(clock=True)):
                d = self.put(d, buf + dat(1, dat(36, bytes(20))))
                self.assertEqual(reader.verify_receipts(d)["captureStatus"], "partial-or-unverified")
            (d / "guest-sched.perfetto-trace").write_bytes(bytes(130))
            with self.assertRaisesRegex(ValueError, "does not match"):
                reader.verify_receipts(d)

    def test_encoder_not_started_and_unidentified_running_caller(self):
        with tempfile.TemporaryDirectory() as d:
            d = self.put(d, trace() + dat(1, dat(36, bytes(20))))
            p = d / "report.json"
            j = json.loads(p.read_text())
            j.pop("encoderSuccess")
            j["encoderFailure"] = {
                "callerScheduler": {"status": "not-started"},
                "timelineElapsedNs": {"loopStart": -1, "loopEnd": -1}}
            p.write_text(json.dumps(j))
            self.assertEqual(verify_receipts(d)["encoderWindows"],
                             [{"coverage": "encoder-loop-not-started"}])
            j["encoderFailure"]["timelineElapsedNs"] = {"loopStart": 10, "loopEnd": 33}
            p.write_text(json.dumps(j))
            self.assertEqual(verify_receipts(d)["encoderWindows"],
                             [{"coverage": "caller-thread-unavailable"}])

    def test_reject_truncated_wire(self):
        with self.assertRaisesRegex(ValueError, "truncated"):
            reader.read_trace(b"\x0a\x0f\x00")



if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        unittest.main(argv=[sys.argv[0]])
    elif len(sys.argv) == 2:
        print(json.dumps(verify_receipts(sys.argv[1]), sort_keys=True))
    else:
        sys.exit("usage: recorder-guest-trace-readback.py RESULTS_DIRECTORY | --self-test")
