#!/usr/bin/env bash
# Process/authentication smoke check only; no database or Kubernetes access.
set -euo pipefail
image="${1:?image reference required}"
# Ephemeral non-production values, deliberately not connected to any service.
container="$(docker run -d --user 10001:0 -p 127.0.0.1::8080 \
  -e RG_AUTH_MODE=admin -e RG_TOKEN=smoke-only-not-a-production-token-0000 \
  -e RG_PROBE_TOKEN=smoke-only-not-a-production-probe-0000 \
  -e RG_JWT_SECRET=smoke-only-not-a-production-jwt-00000 \
  -e RG_POSTGREST_URL=http://127.0.0.1:1 "$image")"
trap 'docker logs "$container" || true; docker rm -f "$container" >/dev/null' EXIT
address="$(docker port "$container" 8080/tcp)"
curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-max-time 30 --retry-all-errors --max-time 3 "http://$address/healthz" | grep -q '"ok": true'
curl --fail --silent --show-error --max-time 5 "http://$address/api/access-mode" | grep -q '"mode": "admin"'
[[ "$(curl --silent --output /dev/null --write-out '%{http_code}' --max-time 5 "http://$address/api/state")" == 401 ]]
echo 'Backend process/authentication smoke check passed (DB/Kubernetes not verified).'
