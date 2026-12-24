WITH waits AS(
SELECT s.ts AS lo,s.ts+s.dur AS hi FROM thread_state s JOIN thread t USING(utid)
WHERE t.tid=2789 AND s.state IN ('R','R+') AND s.dur>0 AND s.ts<718918000000 AND s.ts+s.dur>715609000000
), clipped AS (SELECT max(lo,715609000000) AS lo,min(hi,718918000000) AS hi FROM waits)
SELECT t.tid,t.name,p.name AS process,round(sum(min(s.ts+s.dur,hi)-max(s.ts,lo))/1e6,3) AS ms,count(*) AS n FROM clipped JOIN sched s ON s.ts<hi AND s.ts+s.dur>lo JOIN thread t USING(utid) LEFT JOIN process p USING(upid) GROUP BY t.tid,t.name,p.name ORDER BY ms DESC LIMIT 30;
SELECT cpu,round(sum(min(ts+dur,718918000000)-max(ts,715609000000))/1e6,3) AS sched_ms FROM sched WHERE ts<718918000000 AND ts+dur>715609000000 GROUP BY cpu;
