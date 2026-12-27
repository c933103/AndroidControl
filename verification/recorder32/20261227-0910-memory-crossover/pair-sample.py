import json,re,subprocess,time
from pathlib import Path

# One non-root, read-only ADB call every 10 seconds, no extra command traffic.
# Explicit result per source prevents mixing /proc/stat and /proc/schedstat.
FILES={'stat':'/proc/stat','schedstat':'/proc/schedstat','uptime':'/proc/uptime',
       'softirqs':'/proc/softirqs','interrupts':'/proc/interrupts',
       'meminfo':'/proc/meminfo','vmstat':'/proc/vmstat','mempressure':'/proc/pressure/memory'}
FIELDS={'stat':re.compile(r'cpu(?:[0-9]+)?\s+[0-9 \t]+'),
        'schedstat':re.compile(r'(?:cpu[0-9]+|version|timestamp)\s+[0-9 \t]+'),
        'uptime':re.compile(r'[0-9]+(?:\.[0-9]+)? +[0-9]+(?:\.[0-9]+)?'),
        'softirqs':re.compile(r'(?:CPU[0-9]+(?:\s+CPU[0-9]+)*|[A-Z_]+:\s+[0-9 \t]+)'),
        # Retain the per-CPU IRQ counters and numeric or short kernel IRQ
        # identifier only. Do not retain free-form device descriptions.
        'interrupts':re.compile(r'(?:CPU[0-9]+(?:\s+CPU[0-9]+)*|(?:[0-9]+|[A-Z]{1,8}):\s+[0-9 \t]+)'),
        # Numeric-only memory counters; no process paths or app content.
        'meminfo':re.compile(r'[A-Za-z_()]+:\s+[0-9]+(?: kB)?'),
        'vmstat':re.compile(r'[a-z0-9_]+\s+[0-9]+'),
        'mempressure':re.compile(r'(?:some|full) avg10=[0-9]+(?:\.[0-9]+)? avg60=[0-9]+(?:\.[0-9]+)? avg300=[0-9]+(?:\.[0-9]+)? total=[0-9]+')}
COMMAND='; '.join(f"echo @@BEGIN:{k}; cat {v} 2>/dev/null; echo @@END:{k}:$?" for k,v in FILES.items())
MAX_OUTPUT=128*1024

def parse(data):
    result={}
    key=None; lines=[]
    if len(data.encode('utf-8'))>MAX_OUTPUT: return {'sampleError':'oversize'}
    for raw in data.splitlines():
        line=raw.strip()
        m=re.fullmatch(r'@@BEGIN:([a-z]+)',line)
        if m:
            if key is not None or m[1] not in FILES or m[1] in result:
                return {'sampleError':'invalid-markers'}
            key=m[1];lines=[];continue
        m=re.fullmatch(r'@@END:([a-z]+):([0-9]+)',line)
        if m:
            if m[1]!=key:return {'sampleError':'invalid-markers'}
            status=int(m[2])
            if key=='interrupts':
                filtered=[]
                for row in lines:
                    header=re.fullmatch(r'CPU[0-9]+(?:\s+CPU[0-9]+)*',row)
                    if header:
                        filtered.append(row);continue
                    count=len(filtered[0].split()) if filtered and filtered[0].startswith('CPU') else 0
                    irq=re.match(r'^((?:[0-9]+|[A-Z]{1,8}):)\s+(.+)$',row)
                    if irq and count:
                        cells=irq[2].split()
                        # ERR/MIS are global counts, not per-CPU columns.
                        n=1 if irq[1] in ('ERR:','MIS:') else count
                        if len(cells)>=n and all(x.isdecimal() and x.isascii() for x in cells[:n]):
                            filtered.append(irq[1]+' '+' '.join(cells[:n]))
            else:filtered=[row for row in lines if FIELDS[key].fullmatch(row)]
            result[key]={'exit':status,'rows':filtered[:512] if status==0 else [],
                         'state':'unavailable' if status else ('observed' if filtered else 'empty'),
                         'truncated':len(filtered)>512}
            key=None;lines=[];continue
        if key is not None: lines.append(line)
    if key is not None or set(result)!=set(FILES):return {'sampleError':'missing-markers'}
    return result

def collect():
    p=Path('recorder-media-results/scheduler-numeric.jsonl')
    started=time.monotonic()
    while time.monotonic()-started<900:
        t=time.monotonic()
        row={'hostWallNs':time.time_ns(),'hostElapsed':t-started}
        try:
            proc=subprocess.run(['adb','shell',COMMAND],timeout=8,text=True,
                                capture_output=True,check=True)
            row['sources']=parse(proc.stdout)
            sources=row['sources']
            if 'sampleError' not in sources:
                # Preserve original fields for old analysis consumers. The separate sources are authoritative.
                row['cpu']=sources['stat']['rows'][:8]
                row['schedstatVersionTimestamp']=[x for x in sources['schedstat']['rows'] if x.startswith(('version','timestamp'))][:2]
                if len(sources['uptime']['rows'])==1:row['uptime']=sources['uptime']['rows'][0]
        except subprocess.SubprocessError:
            row['sampleError']=True
        row['hostEndWallNs']=time.time_ns()
        with p.open('a') as f:f.write(json.dumps(row)+'\n')
        time.sleep(max(0,10-(time.monotonic()-t)))

if __name__=='__main__':collect()
