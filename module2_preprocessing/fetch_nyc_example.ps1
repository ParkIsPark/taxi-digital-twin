$ErrorActionPreference = 'Stop'
$out = 'module2_preprocessing/module2_output'
$start = '2025-01-01T00:00:00'
$end = '2025-01-03T00:00:00'
$trafficStart = ([datetime]$start).AddHours(-1).ToString('yyyy-MM-ddTHH:mm:ss')
$trafficEnd = ([datetime]$end).AddHours(-1).ToString('yyyy-MM-ddTHH:mm:ss')
New-Item -ItemType Directory -Force -Path $out | Out-Null
$traffic = "SELECT substring(data_as_of::text,1,13) AS hour, avg(speed::number) AS mean_speed, count(*) AS observations WHERE data_as_of >= '$trafficStart' AND data_as_of < '$trafficEnd' AND borough='Manhattan' AND speed::number > 0 AND travel_time::number > 0 GROUP BY hour ORDER BY hour LIMIT 1000"
$events = "SELECT event_id,start_date_time,end_date_time,event_type WHERE start_date_time < '$end' AND end_date_time > '$start' AND event_borough='Manhattan' LIMIT 10000"
Invoke-WebRequest -Uri ("https://data.cityofnewyork.us/resource/i4gi-tjb9.json?`$query=" + [uri]::EscapeDataString($traffic)) -OutFile "$out/nyc_traffic_raw.json"
Invoke-WebRequest -Uri ("https://data.cityofnewyork.us/resource/bkfu-528j.json?`$query=" + [uri]::EscapeDataString($events)) -OutFile "$out/nyc_events_raw.json"
python module2_preprocessing/nyc_public_to_features.py "$out/nyc_traffic_raw.json" "$out/nyc_events_raw.json" "$out" "$start" "$end"
