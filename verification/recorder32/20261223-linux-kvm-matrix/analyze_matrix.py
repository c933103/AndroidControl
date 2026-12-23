import pathlib,json,hashlib,subprocess,re,statistics
root=pathlib.Path('/tmp/matrix2330')
out=pathlib.Path('android32-2330/evidence')
proc=pathlib.Path('android32-2230/perfetto-bin/linux-amd64/trace_processor_shell').resolve()
rows=[]
for d in sorted(root.glob('*/')):
 name=d.name.split('ubuntu24-')[1]
 j=json.loads((d/'report.json').read_text()); a=json.loads((d/'scoped-kvm-acl.json').read_text()); ident=json.loads((d/'matched-pinned-identity.json').read_text())
 media=[c for c in j['cases'] if 'decoder' in c]
 assert j['passed'] is True and len(j['cases'])==11 and len(media)==4
 assert ident['complete'] and ident['guestOnlineCpus']==int(name[0]) and ident['emulator_version_verified']
 assert a['final_restore']['restoration']=='verified-after-observed-revocation' and not a['final_restore']['post_restore_probe']['usable']
 trace_data=[]
 for c in media:
  o=c['decodeObservations']; assert o['inputEos'] and o['outputEos'] and c['decodedFrames']>0
  ext='m4a' if 'aac' in c['decoder'] else 'ogg'
  # File hash is verified by matching exact report digest to one of the two appropriate members.
  assert c['sha256'] in [hashlib.sha256(f.read_bytes()).hexdigest() for f in d.glob('*.'+ext)]
  if name.endswith('-on'):
   tr=json.loads((d/'guest-scheduler-binder.json').read_text()); tf=d/'guest-scheduler-binder.pftrace'
   assert tr['original_exit']==0 and tr['trace_stop_verified'] and tr['pull_verified'] and hashlib.sha256(tf.read_bytes()).hexdigest()==tr['trace_sha256']
   call=o['initializationCalls'][0]; tid=o['initializationScheduler']['callerTid']; lo=call['startElapsedNs']; hi=call['endElapsedNs']
   q=f"""INCLUDE PERFETTO MODULE android.binder;
SELECT 'state' AS kind,s.state AS label,round(sum(min(s.ts+s.dur,{hi})-max(s.ts,{lo}))/1e6,3) AS ms,count(*) AS n FROM thread_state s JOIN thread t USING(utid) WHERE s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo} AND t.tid={tid} GROUP BY s.state
UNION ALL SELECT 'binder-server',coalesce(server_process,'unknown'),round(sum(client_dur)/1e6,3),count(*) FROM android_binder_txns WHERE client_tid={tid} AND client_ts>={lo} AND client_ts+client_dur<={hi} AND is_sync GROUP BY server_process;"""
   r=subprocess.run([str(proc),'query','--format','csv',str(tf),q],capture_output=True,text=True,check=True)
   trace_data.append({'case':c['case'],'tid':tid,'start_ns':lo,'end_ns':hi,'query':q,'csv':r.stdout})
 row={'matrix':name,'passed':j['passed'],'guestCpus':ident['guestOnlineCpus'],'cases':len(j['cases']),'duration_ms':j['lifecycle'][-1]['elapsedMs']-j['lifecycle'][0]['elapsedMs'],'restoration':a['final_restore']['restoration'],'report_sha256':hashlib.sha256((d/'report.json').read_bytes()).hexdigest(),'artifact_sha256':hashlib.sha256(d.with_suffix('.zip').read_bytes()).hexdigest(),'media_cases':[{'case':c['case'],'frames':c['decodedFrames'],'input_eos':c['decodeObservations']['inputEos'],'output_eos':c['decodeObservations']['outputEos'],'create_ms':round((c['decodeObservations']['initializationCalls'][0]['endElapsedNs']-c['decodeObservations']['initializationCalls'][0]['startElapsedNs'])/1e6,3),'decode_ms':round(c['decodeObservations']['loop']['wallNs']/1e6,3),'sha256':c['sha256']} for c in media],'trace_allocation':trace_data}
 rows.append(row)
 print(name,row['duration_ms'],[c['create_ms'] for c in row['media_cases']],[c['decode_ms'] for c in row['media_cases']])
 if trace_data: print(trace_data[0]['csv'])
(out/'matrix-summary.json').write_text(json.dumps({'run':51462550986,'head':'72d872787b6d8fa330226c7d40c26ba6e2c713e6','rows':rows},indent=2)+'\n')
