#!/usr/bin/env python3
"""Pre/post workload, local-only vCPU stack attribution; no profiler during media."""
import importlib.util, json, os, platform, re, subprocess, tempfile
from pathlib import Path

HEADER = re.compile(r'^Analysis of sampling (qemu-system-x86_64(?:-headless)?) \(pid ([1-9]\d*)\) every ',re.M)
THREAD = re.compile(r'^\s*([1-9]\d*)\s+Thread_([1-9]\d*)(?:\s|:|$)')
# Require an actual symbol in the sampled thread's call graph, not a name, hotness,
# an arbitrary substring, a collapsed summary, or an address.
SYMBOL = re.compile(r'(?<![\w])(?:qemu_hvf_cpu_thread_fn|hvf_vcpu_exec|hv_vcpu_run(?:_until)?)(?=\s|\(|\+|$)')
def stack_ids(report,pid):
    if len(report)>2_000_000: return set()
    header=HEADER.findall(report)
    if len(header)!=1 or int(header[0][1])!=pid:return set()
    graph=report.split('Call graph:\n',1)
    if len(graph)!=2:return set()
    seen=set(); hit=set(); active=None
    for line in graph[1].splitlines():
        if line.startswith(('Total number in stack','Sort by top of stack','Binary Images:')):break
        match=THREAD.match(line)
        if match:
            active=int(match[2])
            if active in seen:return set()
            seen.add(active)
        elif active is not None and re.match(r'^\s*[+!|:]+\s*\d+\s+',line) and SYMBOL.search(line):
            hit.add(active)
    return hit

def attest(report, before, after, pid):
    keys=('pid','engine','startSeconds','startMicros')
    if any(before.get(k)!=after.get(k) for k in keys) or before.get('pid')!=pid:
        return None
    if any(d.get('status') not in ('observed','named-hvf-thread-unavailable') for d in (before,after)):
        return None
    hits=stack_ids(report,pid)
    if len(hits)!=1:return None
    tid=next(iter(hits))
    def ids(d):return {x['threadId'] for x in d.get('anonymousThreads',[])+d.get('threads',[])}
    if tid not in ids(before)&ids(after):return None
    return {**{k:before[k] for k in keys},'tid':tid}

def capture(runner=subprocess.run):
    if platform.system()!='Darwin':return None
    probe=os.environ.get('RECORDER_HVF_PROBE','')
    if not probe or not Path(probe).is_file():return None
    spec=importlib.util.spec_from_file_location('pressure',Path(__file__).with_name('recorder-hvf-pressure.py'))
    h=importlib.util.module_from_spec(spec);spec.loader.exec_module(h)
    try:
        d=runner(['adb','devices'],capture_output=True,text=True,timeout=2)
        port=h.parse_serial(d.stdout,os.environ.get('ANDROID_SERIAL')) if d.returncode==0 else None
        if port is None:return None
        p=runner(['lsof','-nP','-iTCP:'+str(port),'-sTCP:LISTEN','-t'],capture_output=True,text=True,timeout=2)
        pid=h.parse_pid(p.stdout) if p.returncode==0 else None
        if pid is None:return None
        def native():
            p=runner([probe,str(pid)],capture_output=True,text=True,timeout=.2)
            return h.sanitize(json.loads(p.stdout),pid) if p.returncode==0 and len(p.stdout)<=48000 else {}
        before=native()
        # The native probe already verifies owner, exact QEMU executable and PID.
        if before.get('status') not in ('observed','named-hvf-thread-unavailable'):return None
        with tempfile.TemporaryDirectory(prefix='recorder-hvf-stack-') as t:
            output=Path(t)/'sample.txt'
            result=runner(['/usr/bin/sample',str(pid),'1','10','-file',str(output)],
                          stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=12)
            if result.returncode or not output.is_file() or output.stat().st_size>2_000_000:return None
            return attest(output.read_text(errors='strict'),before,native(),pid)
    except (OSError,ValueError,UnicodeError,subprocess.SubprocessError,KeyError):return None

if __name__=='__main__':
    a=capture()
    # Intended for a private pipe only; wrapper strips the raw thread ID from artifacts.
    print(json.dumps(a))
