#!/usr/bin/env bash
set -euo pipefail
image="$1"
context="$2"
fixture_path="${3:-}"
if [[ -z "$fixture_path" ]]; then
  hook="$context/scripts/release/smoke.sh"
  [[ -f "$hook" ]] || exit 0
  exec bash "$hook" "$image"
fi

container="$(docker run -d --user 10001:0 -p 127.0.0.1::8080 "$image")"
trap 'docker rm -f "$container" >/dev/null' EXIT
address="$(docker port "$container" 8080/tcp)"
curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-max-time 30 --retry-all-errors --max-time 3 "http://$address$fixture_path"
