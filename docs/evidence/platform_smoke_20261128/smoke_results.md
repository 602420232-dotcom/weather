# Platform smoke evidence — 2026-11-28 05:14:51

| name | method | status | ms | body(截断) |
|---|---|---|---|---|
| gw-health | GET | 200 | 157 | `123 34 115 116 97 116 117 115 34 58 34 85 80 34 44 34 103 114 111 117 112 115 34 58 91 34 108 105 118 101 110 101 115 115 34 44 34 114 101 97 100 105 110 101 115 115 34 93 44 34 99 111 109 112 111 110 101 110 116 115 34 58 123 34 100 105 115 99 111 118 101 114 121 67 111 109 112 111 115 105 116 101 34 58 123 34 115 116 97 116 117 115 34 58 34 85 80 34 44 34 99 111 109 112 111 110 101 110 116 115 3...` |
| gw-wrf-stats | GET | 503 | 729 | `响应状态代码未指示成功: 503 (Service Unavailable)。` |
| gw-wrf-list | GET | 503 | 16 | `响应状态代码未指示成功: 503 (Service Unavailable)。` |
| gw-wrf-layers | GET | 503 | 11 | `响应状态代码未指示成功: 503 (Service Unavailable)。` |
| gw-platform-weather | GET | 503 | 41 | `响应状态代码未指示成功: 503 (Service Unavailable)。` |
| gw-planning-full | POST | 503 | 62 | `响应状态代码未指示成功: 503 (Service Unavailable)。` |
| direct-forecast-models | GET | 401 | 26 | `响应状态代码未指示成功: 401 (Unauthorized)。` |
| direct-forecast-realtime | GET | 401 | 11 | `响应状态代码未指示成功: 401 (Unauthorized)。` |
| direct-assim-variance | POST | 401 | 18 | `响应状态代码未指示成功: 401 (Unauthorized)。` |
| direct-wrf-turbulence | GET | 401 | 12 | `响应状态代码未指示成功: 401 (Unauthorized)。` |
| frontend-root | GET | 200 | 112 | `<!DOCTYPE html> <html lang="zh-CN"> <head> <meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.jsdelivr.net https://unpkg.com; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://unpkg.com; img-src 'self' data: blob: https: https://*.tile.openstreetmap.org https://*.cesium.com; font-src 'self' data:...` |
