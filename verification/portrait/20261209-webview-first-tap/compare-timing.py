import hashlib,json,re
from pathlib import Path
v={}
for lane in ("control","alpha"):
    p=Path(lane)/"web-return-witness.txt"
    lines=p.read_text().splitlines()
    ev=[]
    for line in lines:
        m=re.match(r'^\s*([\d.]+)\s+\d+\s+\d+\s+\w\s+(.*)',line)
        if m:
            t=round(float(m[1])*1000)
            ev.append((t,m[2]))
    cases={}
    for mode in ('true','false'):
        events={re.search(r'stage=([\w-]+)',s)[1]:t for t,s in ev if 'case=new-task:'+mode+' ' in s}
        assert len(events)==6
        start=events['close-request'];end=events['first-tap-observed']
        requests=[(t,int(m[1]),int(m[2])) for t,s in ev if start<=t<=end
                  for m in [re.search(r'Portrait focus requested=(\d+); actual=(\d+)',s)] if m]
        old=[t for t,s in ev if t<start and 'ActivityTaskManager: START' in s and 'PortraitFocusActivity' in s]
        current=[t for t,s in ev if start<=t<=end and 'ActivityTaskManager: START' in s and 'PortraitFocusActivity' in s]
        assert len(current)==1
        bridge=current[0]
        ready=[t for t,s in ev if bridge<t<=end and 'PortraitFocusActivity' in s and 'Setting back callback null' in s]
        assert len(ready)==1
        up=[t for t,s in ev if events['first-tap-start']<=t<=end and re.search(r'FocusTrial: target=org.androidcontrol.regression.target action=1 ',s)]
        assert len(up)==1
        down=[t for t,s in ev if events['first-tap-start']<=t<=end and re.search(r'FocusTrial: target=org.androidcontrol.regression.target action=0 ',s)]
        assert len(down)==1 and down[0]<=up[0]
        prev_done=[t for t,s in ev if old and old[-1]<=t<start and 'PortraitFocusActivity' in s and 'Setting back callback null' in s]
        cases[mode]=dict(closeToBridgeMs=bridge-start,bridgeToWindowCallbackRemovalMs=ready[0]-bridge,
                     closeToFirstDownMs=down[0]-start,closeToFirstUpMs=up[0]-start,
                     closeToTapInjectionMs=events['first-tap-start']-start,
                     previousBridgeStartToCloseMs=start-old[-1] if old else None,
                     previousBridgeCleanupToCloseMs=start-prev_done[-1] if prev_done else None,
                     previousBridgeStartToCurrentStartMs=bridge-old[-1] if old else None,
                     firstRequestedRootAtClose=requests[0][1] if requests else None,
                     initialActualRootAtClose=requests[0][2] if requests else None)
    v[lane]=dict(artifactSha256=hashlib.sha256(Path(lane+".zip").read_bytes()).hexdigest(),cases=cases)
out={"run":48229253615,"recording":"Android13 guest monotonic logcat, real fixture DOWN/UP",
     "limits":"Two cases per lane. All taps followed the fixture's focus readiness; no drop reproduced. Callback removal is a window lifecycle witness, not a callback-cause assertion.",
     "results":v}
print(json.dumps(out,indent=2))
