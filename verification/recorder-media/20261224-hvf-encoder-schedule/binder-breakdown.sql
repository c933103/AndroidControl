INCLUDE PERFETTO MODULE android.binder;
WITH matched AS (
SELECT * FROM android_binder_txns WHERE client_tid=2977 AND is_sync AND client_ts>=752096000000 AND client_ts+client_dur<=755408000000 AND server_ts>=client_ts AND server_ts+server_dur<=client_ts+client_dur
)
SELECT server_process,count(*) AS n,round(sum(client_dur)/1e6,3) AS client_ms,round(sum(server_ts-client_ts)/1e6,3) AS pre_server_ms,round(sum(server_dur)/1e6,3) AS server_ms,round(sum(client_ts+client_dur-server_ts-server_dur)/1e6,3) AS post_server_ms FROM matched GROUP BY server_process;
WITH matched AS (
SELECT * FROM android_binder_txns WHERE client_tid=2977 AND is_sync AND client_ts>=752096000000 AND client_ts+client_dur<=755408000000 AND server_ts>=client_ts AND server_ts+server_dur<=client_ts+client_dur
), spans AS (
SELECT 'before-server' AS phase, server_utid AS target,client_ts AS lo,server_ts AS hi FROM matched
UNION ALL SELECT 'during-server',server_utid,server_ts,server_ts+server_dur FROM matched
UNION ALL SELECT 'after-server',client_utid,server_ts+server_dur,client_ts+client_dur FROM matched
)
SELECT phase,s.state,round(sum(min(s.ts+s.dur,hi)-max(s.ts,lo))/1e6,3) AS ms,count(*) AS n
FROM spans JOIN thread_state s ON s.utid=target AND s.dur>0 AND s.ts<hi AND s.ts+s.dur>lo GROUP BY phase,s.state ORDER BY phase,ms DESC;
