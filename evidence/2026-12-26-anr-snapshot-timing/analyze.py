import json,re,pathlib,sys,zipfile,hashlib,tempfile
expected=['e2c9b4a6c67f4e6c4f56cc0b5ecf28a7e07b4ff87af9b0cf16f8569721558f49','58cd9b1725bb99deda190913db2042beed6ea93cac1667f7eea826403843c808']
out=[]
for first,cpu,archive,sha in zip((1,2),(1,2),sys.argv[1:],expected):
 p=pathlib.Path(archive); assert hashlib.sha256(p.read_bytes()).hexdigest()==sha
 with zipfile.ZipFile(p) as z:
  assert z.testzip() is None
  get=lambda f:z.read(f'cpu-{cpu}/{f}').decode()
  e=json.loads(get('app-exit-info.json'));t=json.loads(get('anr-threads.json'));r=json.loads(get('report.json'))
  assert e['pid']==t['pid']==r['pid'] and e['records'][0]['timestampMs']==t['timestampMs'] and e['records'][0]['reasonName']=='ANR'
  assert 'recorder_media_stage=application-idle' in get('instrumentation.txt')
  l=next(x for x in t['threads'] if 'schedstat=' in x)
  run,wait,slices=map(int,re.search(r'schedstat=\(\s*(\d+)\s+(\d+)\s+(\d+\s*)\)',l).groups())
  out.append({'arm':f'first-{first}/cpu-{cpu}','pid':r['pid'],'createdWallMs':e['startedMs'],'exitTimestampMs':t['timestampMs'],'exitMinusCreatedMs':t['timestampMs']-e['startedMs'],'traceTimestampPreserved':False,'mainHeader':t['threads'][0],'mainSchedRuntimeNs':run,'mainRunqueueWaitNs':wait,'mainTimeslices':slices,'mainStackRelevant':[s for s in t['threads'] if any(k in s for k in ['RecorderMediaInstrumentation.onCreate','BaseBundle.putLong','MessageQueue.next','Looper.pollOnce'])],'lifecycle':r['lifecycle'],'appCodecMarkers':[s for s in get('app-codec.txt').splitlines() if 'allocate(' in s or 'previous call to allocate' in s or 'Created component' in s or 'read media type' in s]})
assert len(out)==2
print(json.dumps(out,indent=2))
