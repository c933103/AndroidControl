-- SPDX-FileCopyrightText: 2026 AndroidControl contributors
-- SPDX-License-Identifier: Apache-2.0
-- The caller prepends INCLUDE PERFETTO MODULE android.binder; on a real trace.
-- Half-open intervals, clipped to completed test-only AAC queue markers.
WITH calls AS (
  SELECT s.id, s.ts AS lo, s.ts+s.dur AS hi, s.dur, tt.utid, t.upid
  FROM slice s JOIN thread_track tt ON tt.id=s.track_id
  JOIN thread t ON t.utid=tt.utid JOIN process p ON p.upid=t.upid
  WHERE s.name='RecorderFixture.AacQueueInput' AND s.dur>0
    AND p.name='org.androidcontrol.app'
),
state_parts AS (
  SELECT c.id, ts.state, max(c.lo,ts.ts) AS lo, min(c.hi,ts.ts+ts.dur) AS hi
  FROM calls c JOIN thread_state ts ON ts.utid=c.utid
    AND ts.dur>0 AND ts.ts<c.hi AND ts.ts+ts.dur>c.lo
),
states AS (
  SELECT id, sum(hi-lo) AS known_ns,
    sum(CASE WHEN state='Running' THEN hi-lo ELSE 0 END) AS running_ns,
    sum(CASE WHEN state IN ('R','R+') THEN hi-lo ELSE 0 END) AS runnable_ns,
    sum(CASE WHEN state IN ('S','D','DK','I') THEN hi-lo ELSE 0 END) AS sleeping_ns,
    sum(CASE WHEN state NOT IN ('Running','R','R+','S','D','DK','I') THEN hi-lo ELSE 0 END) AS other_ns
  FROM state_parts GROUP BY id
),
-- Binder can run on the codec's looper, not just on the caller thread. Scope
-- to the same test process and interval, but keep direct-caller vs other
-- thread counts separate. This is association, not a causal attribution.
binder AS (
  SELECT c.id,
    count(DISTINCT CASE WHEN b.client_utid=c.utid THEN b.binder_txn_id END) AS caller_binder_count,
    count(DISTINCT CASE WHEN b.client_utid<>c.utid THEN b.binder_txn_id END) AS process_peer_binder_count
  FROM calls c JOIN android_binder_txns b ON b.client_upid=c.upid
    AND b.client_dur>0 AND b.client_ts<c.hi AND b.client_ts+b.client_dur>c.lo
  GROUP BY c.id
)
SELECT c.dur AS wall_ns,
       coalesce(st.running_ns,0) AS running_ns,
       coalesce(st.runnable_ns,0) AS runnable_ns,
       coalesce(st.sleeping_ns,0) AS sleeping_ns,
       coalesce(st.other_ns,0) AS other_ns,
       max(0,c.dur-coalesce(st.known_ns,0)) AS uncovered_ns,
       CASE WHEN coalesce(st.known_ns,0)>c.dur THEN 1 ELSE 0 END AS invalid_coverage,
       coalesce(b.caller_binder_count,0) AS caller_binder_count,
       coalesce(b.process_peer_binder_count,0) AS process_peer_binder_count
FROM calls c LEFT JOIN states st USING(id) LEFT JOIN binder b USING(id)
ORDER BY c.lo, c.id;
