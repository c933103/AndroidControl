INCLUDE PERFETTO MODULE android.binder;
WITH windows(label,lo,hi) AS (VALUES('request-to-created',751424000000,759259000000),('allocate-to-watchdog',752096000000,755408000000),('watchdog-to-query-return',755408000000,758882000000),('configure',759364000000,761623000000))
SELECT label,t.tid,t.name,s.state,round(sum(min(s.ts+s.dur,hi)-max(s.ts,lo))/1e6,3) AS ms,count(*) AS n
FROM windows JOIN thread_state s ON s.dur>0 AND s.ts<hi AND s.ts+s.dur>lo JOIN thread t USING(utid)
WHERE t.tid IN (2931,2977,2986) GROUP BY label,t.tid,t.name,s.state ORDER BY label,t.tid,ms DESC;
SELECT client_tid,server_tid,server_process,round(client_ts/1e6,3) AS start_ms,round(client_dur/1e6,3) AS client_ms,round(server_dur/1e6,3) AS server_ms,is_sync
FROM android_binder_txns WHERE client_tid IN (2931,2977,2986) AND client_ts BETWEEN 751424000000 AND 761623000000 ORDER BY client_ts;
