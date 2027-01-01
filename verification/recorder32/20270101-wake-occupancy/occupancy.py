"""Offline single-receiver-wake comparison on the two captured synthetic Android guests.
No APK changes, emulator, traced payloads, or wall/host clock assumptions.
"""
from pathlib import Path
import sys, json, hashlib, zipfile, itertools, bisect
from collections import Counter, defaultdict
assert __debug__
parent=Path(__file__).resolve().parent.parent/'20270101-encoder'
assert hashlib.sha256((parent/'encoder.py').read_bytes()).hexdigest()=='62e0190a942cb0706cac73b42cd0d7d4e4846cf5cfd498f23ec2dfd6bd4655f1'
sys.path.insert(0,str(parent))
import encoder
NS=1000000

def measure(path,n,record,chosen):
    z=zipfile.ZipFile(path)
    s,w,tx,rx,names,procs,owners,_=encoder.compare.extract(z.read('arm/guest-scheduler-binder.pftrace'))
    app=json.loads(z.read('arm/report.json'))['pid']
    svc,=[p for p,v in procs.items() if v=={'media.swcodec'}]
    start=record['started_ms']*NS
    entries=defaultdict(list);legs=defaultdict(list)
    targets=defaultdict(list)
    for k,(t,*_) in tx.items():
        if k in rx:targets[(t,rx[k][0])].append(rx[k][1])
    for cpu,data in s.items():
        for (a,t,_),(b,_,_) in itertools.pairwise(data):
            entries[t].append((a,b,cpu))
    def classify(t):
        if not t:return 'idle'
        if len(owners[t])!=1:return 'unmapped_thread'
        pid=next(iter(owners[t]))
        if pid==app:return 'recorder_app'
        if pid==svc:return 'software_codec'
        if len(procs[pid])!=1:return 'unmapped_process'
        name=next(iter(procs[pid]))
        if name in ('/system/system_ext/bin/hwservicemanager','/vendor/bin/hw/android.hardware.media.c2@1.0-service-goldfish'):return 'codec_hardware_or_manager'
        if name in ('system_server','/system/bin/surfaceflinger','com.android.systemui','/system/bin/logd'):return name.split('/')[-1]
        if name.startswith(('com.google.android.gms:', 'com.google.android.gms.')) or name=='com.google.android.gms':return 'play_services'
        if name.startswith(('/apex/com.android.art/bin/','/system/bin/dex2oat')):return 'art_tools'
        if name.startswith('com.google.android.'):return 'other_google_packages'
        if name.startswith('com.android.'):return 'other_android_packages'
        if name.startswith(('/vendor/','/system/','/apex/')):return 'other_platform_services'
        return 'other_named'
    def account(cpu,a,b,receiver):
        data=s[cpu];assert data[0][0]<=a<=b<=data[-1][0]
        totals=Counter()
        i=max(0,bisect.bisect_left(data,(a,))-1)
        for j in range(i,len(data)-1):
            left,pid,_=data[j]
            if left>=b:break
            dt=min(b,data[j+1][0])-max(a,left)
            if dt>0:
                assert pid!=receiver
                totals[classify(pid)]+=dt
        assert sum(totals.values())==b-a
        return totals
    for stage,idx,leg in chosen:
        line=(record['early'] if stage=='early' else record)['ordered'][idx]
        assert line[0]==idx+1
        j=1+2*leg;h=5+3*leg
        a,b=start+line[j],start+line[j+1]
        assert line[h+2]=='one_wake'
        dst,=targets[(a,b)]
        before,after,cpu=next(row for row in entries[dst] if row[0]<=b<row[1])
        t=before-line[h]
        assert a<=t<=before<=b and t in w[dst]
        counts=account(cpu,t,before,dst)
        others=Counter()
        for other in s:
            if other!=cpu:others.update(account(other,t,before,dst))
        legs[stage].append({'ordinal':idx+1,'reply':bool(leg),'from_ns':t-start,'to_ns':before-start,'next_cpu':cpu,'receiver_cpu_ns':counts,'other_cpu_ns':others})
    for rows in legs.values():
        assert all(x['to_ns']<=y['from_ns'] for x,y in itertools.pairwise(rows))
    return dict(legs)

def run(paths):
    pair=[encoder.run(path,i) for i,path in enumerate(paths,1)]
    assert (json.dumps(pair,sort_keys=True,indent=2)+'\n').encode()==(parent/'observed.json').read_bytes()
    chosen=[]
    for stage,count in [('early',23),('first30',30)]:
        x,y=[v['early'] if stage=='early' else v for v in pair]
        assert x['request_types']==y['request_types']
        if stage=='early':assert x['targets']==y['targets']
        for i in range(count):
            for leg in [0,1]:
                if all(v['ordered'][i][7+leg*3]=='one_wake' for v in (x,y)):chosen.append((stage,i,leg))
    assert sum(t[0]=='first30' for t in chosen)==50
    return [measure(p,i,pair[i-1],chosen) for i,p in enumerate(paths,1)]

if __name__=='__main__':
    assert len(sys.argv)==3
    print(json.dumps(run(sys.argv[1:]),sort_keys=True,indent=2))
