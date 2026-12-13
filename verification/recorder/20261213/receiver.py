"""Read a one-core Perfetto send-to-delivery window; no reply inference."""
from collections import Counter, defaultdict
import importlib.util, json, re, statistics, sys
from pathlib import Path

def readback(path):
    spec = importlib.util.spec_from_file_location('scoped_readback', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def analyse(rd, directory, begin, end, pid):
    receipt = rd.verify_receipts(directory)
    if receipt['captureStatus'] != 'parsed':
        raise ValueError('unverified capture')
    events, owners = rd.read_trace((directory / 'guest-sched.perfetto-trace').read_bytes())
    switches = sorted(events['switch'])
    if not switches[0][0] <= begin < end <= switches[-1][0]:
        raise ValueError('window outside capture')
    recv = defaultdict(list)
    for ns, tid, key in events['recv']:
        recv[key].append((ns, tid))
    keycounts = Counter(x[2] for x in events['binder'])
    by_target = defaultdict(list)
    excluded = Counter()
    for ts, tid, key, process, dest_thread, reply in events['binder']:
        if not begin <= ts < end or reply or (tid != pid and owners.get(tid) != {pid}) or not process or process == pid:
            continue
        if keycounts[key] != 1 or len(recv[key]) != 1:
            excluded['nonunique-or-no-delivery'] += 1
            continue
        delivery, thread = recv[key][0]
        if not ts < delivery <= end or (dest_thread and dest_thread != thread):
            excluded['out-of-window-or-thread-mismatch'] += 1
            continue
        if thread != process and owners.get(thread) != {process}:
            excluded['receiver-process-unverified'] += 1
            continue
        sched = rd.classify((ts, delivery), switches, events['wake'], thread)
        if sum(sched.values()) != delivery - ts:
            raise ValueError('interval accounting inconsistent')
        by_target[process].append({'duration':delivery-ts, **sched})
    rows = {}
    for process, values in by_target.items():
        by_duration = sorted(values, key=lambda v:v['duration'])
        rows[process] = {'count':len(values),'medianNs':statistics.median(x['duration'] for x in values),
                         'maxIntervalNs':by_duration[-1], 'slowestFiveIntervalsNs':by_duration[-5:],
                         'summedNs':dict(Counter({k:sum(v.get(k,0) for v in values) for k in ('duration','running','runnable','switched-out-nonzero','unknown')}))}
    return {'windowNs':[begin,end], 'targets':rows, 'excluded':dict(excluded)}

def main():
    rd=readback(sys.argv[1])
    p=Path(sys.argv[2])
    r=json.loads((p / 'report.json').read_text())
    if len(sys.argv)==3:
        logs=(p/'app-codec.txt').read_text()
        a,b=[round(float(re.search(x,logs,re.M)[1])*1e9) for x in (
             r'^\s*(\d+\.\d+)\s+\d+\s+\d+\s+D CCodec\s+: allocate\(c2.android.aac.encoder\)',
             r'^\s*(\d+\.\d+)\s+\d+\s+\d+\s+E MediaCodec: Codec reported err')]
    else:
        a,b=map(int,sys.argv[3:])
    print(json.dumps(analyse(rd,p,a,b,r['pid']),sort_keys=True,indent=2))

if __name__=='__main__': main()
