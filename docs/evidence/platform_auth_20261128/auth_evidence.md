# Demo auth evidence — 2026-11-28 05:46:20  | case | result | |---|---|
| /api/auth/login (gateway) | 200 user=admin roles=ADMIN token_len=304 |
| /api/auth/login wrong pwd | 401  |
| /api/wrf/stats | anon=401 auth=500  |
| /api/platform/weather?fileId=demo | anon=401 auth=500  |
| /api/forecast/models | anon=401 auth=500  |
