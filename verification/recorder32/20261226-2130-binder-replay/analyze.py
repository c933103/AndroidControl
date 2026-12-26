"""Replay the hosted recorder scheduler/Binder comparison. Requires perfetto==0.60.0."""
import argparse, hashlib, json, pathlib, tempfile, zipfile
from perfetto.trace_processor import TraceProcessor
P=argparse.ArgumentParser()
P.add_argument("archive", type=pathlib.Path)
p=P.parse_args()
digest=lambda b: hashlib.sha256(b).hexdigest()
assert digest(p.archive.read_bytes())=="58cd9b1725bb99deda190913db2042beed6ea93cac1667f7eea826403843c808"
out={"source_run":52005020356,"artifact_id":17935483825,"archive_sha256":digest(p.archive.read_bytes()),"scope":"post-replay trace only; original result authoritative","arms":[]}
with tempfile.TemporaryDirectory() as tmp:
 root=pathlib.Path(tmp)
 with zipfile.ZipFile(p.archive) as z:
  for name in z.namelist():
   assert not name.startswith("/") and ".." not in pathlib.PurePosixPath(name).parts
  z.extractall(root)
 apk=json.loads((root/"apk-identity.json").read_text());out["apk_identity"]=apk
 for cpu in (1,2):
  arm=root/f"cpu-{cpu}"; d=arm/"post-replay-trace"
  assert json.loads((arm/"apk-identity.json").read_text())==apk
  original=json.loads((arm/"report.json").read_text()); r=json.loads((d/"report.json").read_text()); replay=json.loads((d/"post-replay-result.json").read_text()); meta=json.loads((d/"guest-scheduler-binder.json").read_text())
  assert replay["originalNonce"]==original["runNonce"] and replay["replayNonce"]==r["runNonce"] and replay["replayPid"]==r["pid"] and replay["originalNonce"]!=replay["replayNonce"]
  assert int((arm/"original-exit.txt").read_text())==replay["originalExit"]==1 and replay["qualified"]
  trace=d/"guest-scheduler-binder.pftrace"; assert meta["trace_sha256"]==digest(trace.read_bytes()) and meta["trace_bytes"]==trace.stat().st_size and meta["trace_started"] and meta["trace_stop_verified"] and meta["pull_verified"]
  aout={"cpus":cpu,"original":{"exit":replay["originalExit"],"observations":original["encoderObservations"],"failure":original.get("failure"),"exit_info":json.loads((arm/"app-exit-info.json").read_text())},"replay":{"exit":replay["replayExit"],"passed":r.get("passed"),"cases":len(r["cases"]),"trace_sha256":meta["trace_sha256"],"observations":[]}}
  with TraceProcessor(trace=str(trace)) as tp:
   def q(sql):return [x.__dict__ for x in tp.query(sql)]
   # Perfetto query rows have __dict__; require explicit boot-clock identity.
   bounds=q("select * from trace_bounds")[0]; clocks=q("select * from clock_snapshot where clock_name='BOOTTIME' limit 1"); assert clocks and clocks[0]["ts"]==clocks[0]["clock_value"]
   losses=q("select name,idx,severity,value from stats where ((severity != 'info') or name like '%lost%' or name like '%overrun%' or name like '%drop%') and value!=0"); assert not losses, losses
   aout["replay"]["trace_bounds_ns"]=bounds; aout["replay"]["reported_loss_or_error_counters"]=losses
   tp.query("INCLUDE PERFETTO MODULE android.binder")
   for obs in r["encoderObservations"]:
    codec=obs["codec"]; tid=obs["callerScheduler"]["callerTid"]
    a=next(z["elapsedMs"] for z in r["lifecycle"] if z["event"]=="encoder-started" and z["details"]==codec)*1000000
    b=next(z["elapsedMs"] for z in r["lifecycle"] if z["event"] in ("encoder-output","encoder-failure-progress") and z["details"].startswith(codec))*1000000
    assert bounds["start_ts"]<=a<b<=bounds["end_ts"]
    row=q(f"select t.tid,t.utid,p.pid from thread t join process p using(upid) where t.tid={tid} and p.pid={r['pid']}"); assert len(row)==1
    states=q(f"select state,count(*) n,sum(min(ts+dur,{b})-max(ts,{a})) ns from thread_state where utid={row[0]['utid']} and dur>0 and ts<{b} and ts+dur>{a} group by state order by state")
    assert sum(x["ns"] for x in states)==b-a
    binder=q(f"select client_thread,server_process,count(*) n,sum(client_dur) client_ns,sum(server_dur) server_ns,max(client_dur) max_ns from android_binder_txns where client_pid={r['pid']} and is_sync=1 and client_ts>={a} and client_ts+client_dur<={b} group by 1,2 order by client_ns desc")
    codecstates=q(f"select p.name process,t.name thread,t.tid,state,sum(min(ts+dur,{b})-max(ts,{a})) ns from thread_state s join thread t using(utid) join process p using(upid) where s.dur>0 and s.ts<{b} and s.ts+s.dur>{a} and ((p.pid={r['pid']} and t.name='MediaCodec_loop') or (p.name='media.swcodec' and t.name like '%encoder%')) group by 1,2,3,4 order by 1,2,3,4")
    aout["replay"]["observations"].append({"codec":codec,"result":obs["outcome"],"queued_inputs":obs["queuedInputs"],"queued_frames":obs["queuedFrames"],"output_eos":obs["outputEos"],"window_start_ns":a,"window_end_ns":b,"caller_tid":tid,"caller_states":states,"in_app_scheduler_loop":obs["callerScheduler"],"binder_transactions":binder,"codec_thread_states":codecstates})
  out["arms"].append(aout)
print(json.dumps(out,indent=2,sort_keys=True))
