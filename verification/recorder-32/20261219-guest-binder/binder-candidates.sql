-- Trace Processor shell: prepend "INCLUDE PERFETTO MODULE android.binder;".
-- First inspect: SELECT * FROM stats WHERE severity IN ('error','data_loss') AND value != 0;
-- Replace NULL with the exact inspected thread-slice ID from this trace (not a PID/TID).
-- This is a candidate inventory, not an attribution by itself.
WITH input(marker_id) AS (VALUES (NULL)),
marker AS (
  SELECT s.id, t.utid, s.ts, s.ts+s.dur AS end_ts
  FROM input i JOIN slice s ON s.id=i.marker_id
  JOIN thread_track t ON t.id=s.track_id
  WHERE s.dur>0
)
SELECT m.id AS marker_id, m.ts AS marker_start_ns, m.end_ts AS marker_end_ns,
       b.binder_txn_id, b.binder_reply_id, b.client_process, b.server_process,
       b.client_utid, b.server_utid, b.is_sync, b.aidl_name,
       b.client_ts, b.client_ts+b.client_dur AS client_end_ns,
       b.server_ts, b.server_ts+b.server_dur AS server_end_ns,
       CASE
         WHEN b.client_ts < m.ts OR b.client_dur IS NULL OR b.client_dur<=0
           OR b.client_ts+b.client_dur > m.end_ts THEN 'crosses-or-incomplete'
         WHEN b.is_sync IS NOT 1 THEN 'not-synchronous'
         WHEN b.binder_reply_id IS NULL OR b.server_utid IS NULL
           OR b.server_utid=b.client_utid OR b.server_ts IS NULL
           OR b.server_dur IS NULL OR b.server_dur<=0 THEN 'missing-reply'
         WHEN b.server_ts<b.client_ts
           OR b.server_ts+b.server_dur>b.client_ts+b.client_dur THEN 'not-nested'
         ELSE 'check-exact-endpoint'
       END AS candidate_state
FROM marker m JOIN android_binder_txns b ON b.client_utid=m.utid
WHERE b.client_ts<m.end_ts
  AND (b.client_ts>=m.ts OR b.client_ts+max(b.client_dur,0)>m.ts)
ORDER BY b.client_ts,b.binder_txn_id;
