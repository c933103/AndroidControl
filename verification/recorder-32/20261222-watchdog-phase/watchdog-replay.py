"""Read-only replay: all timestamps from a single logcat monotonic presentation."""
import json,re,sys,pathlib
LINE=re.compile(r'^\s*(\d+\.\d+)\s+(\d+)\s+(\d+)\s+([DIWE])\s+(\S+)\s*:\s*(.*)$')
def analyze(text):
    sessions=[]; watch=[]; active={}
    for line in text.splitlines():
        m=LINE.match(line)
        if not m:continue
        ts,pid,tid,level,tag,msg=m.groups()
        ms=int(round(float(ts)*1000)); key=int(pid),int(tid); pid,tid=key
        a=re.fullmatch(r'allocate\(([^)]+)\)',msg)
        if tag=='CCodec' and a:
            ses={'pid':pid,'tid':tid,'name':a.group(1),'start':ms,'created':None,'mime':None,'query_return':None}
            sessions.append(ses);active[key]=ses
        ses=active.get(key)
        if ses:
            if tag=='CCodec' and msg==f"Created component [{ses['name']}]":ses['created']=ms
            if tag=='CCodecConfig' and msg.startswith('read media type:') and ses['mime'] is None:ses['mime']=ms
            if tag=='CCodecConfig' and re.match(r'query failed after returning \d+ values \([^)]+\)$',msg) and ses['query_return'] is None:ses['query_return']=ms
        w=re.fullmatch(r'(?:\[([^]]+)\] )?previous call to allocate exceeded timeout( and the component is already released)?',msg)
        if tag=='CCodec' and w:
            watch.append({'pid':pid,'tid':tid,'timestamp':ms,'name':w.group(1),'null_component_log':bool(w.group(2))})
    for w in watch:
        end=w['timestamp']; opts=[s for s in sessions if s['pid']==w['pid'] and s['start']<=end and (s['query_return'] is None or s['query_return']>=end) and (w['name'] is None or s['name']==w['name'])]
        w['overlapping_candidates']=[{'thread':s['tid'],'name':s['name'],'start_to_watch_ms':end-s['start'],'created_relative_to_watch_ms':s['created']-end if s['created'] is not None else None} for s in opts]
        w['identity']='named-log-candidate' if w['name'] and len(opts)==1 else 'unnamed-unattributed' if not w['name'] else 'ambiguous-or-absent'
    return {'sessions':sessions,'watchdog':watch}
def line(ms,pid,tid,tag,msg,lev='D'):return f'{ms/1000:.3f} {pid} {tid} {lev} {tag}: {msg}'
def controls():
    def run(s):return analyze('\n'.join(s))['watchdog'][0]
    a=line(1000,1,2,'CCodec','allocate(c2.a)')
    w=line(4300,1,3,'CCodec','previous call to allocate exceeded timeout and the component is already released')
    n=line(4300,1,3,'CCodec','[c2.a] previous call to allocate exceeded timeout','W')
    c=line(4500,1,2,'CCodec','Created component [c2.a]')
    assert run([a,w,c])['identity']=='unnamed-unattributed'
    assert run([a,w,c])['overlapping_candidates'][0]['created_relative_to_watch_ms']==200
    assert run([a,line(3000,1,2,'CCodec','Created component [c2.a]'),n])['identity']=='named-log-candidate'
    assert not run([a,line(4300,2,3,'CCodec','[c2.a] previous call to allocate exceeded timeout')])['overlapping_candidates']
    assert run([a,line(1001,1,4,'CCodec','allocate(c2.a)'),n])['identity']=='ambiguous-or-absent'
    q=line(2000,1,2,'CCodecConfig','query failed after returning 10 values (BAD_INDEX)','I')
    assert not run([a,q,n])['overlapping_candidates']
    print('PASS 6 identity/timing controls')
if __name__=='__main__':
    controls()
    r=analyze(pathlib.Path(sys.argv[1]).read_text())
    assert len(r['sessions'])==4 and len(r['watchdog'])==2
    a,o=r['watchdog']
    assert a['name'] is None and a['overlapping_candidates']==[{'thread':2530,'name':'c2.android.aac.encoder','start_to_watch_ms':3325,'created_relative_to_watch_ms':398}]
    assert o['name']=='c2.android.opus.encoder' and o['overlapping_candidates']==[{'thread':3063,'name':'c2.android.opus.encoder','start_to_watch_ms':3327,'created_relative_to_watch_ms':-2307}]
    pathlib.Path('watchdog-results.json').write_text(json.dumps(r,indent=2))
    print(json.dumps(r,indent=2))
