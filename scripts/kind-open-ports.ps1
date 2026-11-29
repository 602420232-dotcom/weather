# 为 Docker Desktop 的 kind 内部容器开放本机 loopback 端口（可重复执行）
# 注意：2375 已被 Docker Desktop 占用，cloud-provider 2375 映射到 12375。
$ErrorActionPreference = "Stop"
docker rm -f kind-registry-mirror-port kind-cloud-provider-port 2>$null | Out-Null
docker run -d --name kind-registry-mirror-port --network kind `
  -p 127.0.0.1:5000:5000 alpine/socat `
  TCP-LISTEN:5000,fork,reuseaddr TCP:kind-registry-mirror:1273
docker run -d --name kind-cloud-provider-port --network kind `
  -p 127.0.0.1:2376:2376 -p 127.0.0.1:12375:2375 alpine/socat `
  TCP-LISTEN:2376,fork,reuseaddr TCP:kind-cloud-provider:2376
Write-Output "registry: http://127.0.0.1:5000/v2/"
Write-Output "cloud-provider: 127.0.0.1:2376 / 12375 (upstream listener 由 kind 集群提供)"
