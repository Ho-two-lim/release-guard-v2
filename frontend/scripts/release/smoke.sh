#!/usr/bin/env bash
# Release 빌드 후 Frontend 이미지 스모크 검사입니다. scripts/release/smoke.sh가 이미지 참조를 인수로 호출합니다.
# GitOps 배포 조건과 같게 임의 UID와 그룹 0으로 실행하고 다음을 확인합니다.
#   - 8080의 / 가 200(Readiness 기준)이고 화면 HTML을 돌려줍니다.
#   - 운영 이미지는 /mock.js를 내보내지 않습니다(204).
#   - Backend가 없어도 nginx가 시작하고 /api/ 요청만 502로 응답합니다.
set -euo pipefail
image="${1:?이미지 참조가 필요합니다}"

container="$(docker run -d --user 10001:0 -p 127.0.0.1::8080 "$image")"
trap 'docker logs "$container" || true; docker rm -f "$container" >/dev/null' EXIT
address="$(docker port "$container" 8080/tcp)"

curl --fail --silent --show-error --retry 20 --retry-delay 1 --retry-max-time 30 --retry-all-errors --max-time 3 \
  "http://$address/" | grep -q '<title>ReleaseGuard</title>'

status() { curl --silent --output /dev/null --write-out '%{http_code}' --max-time 10 "http://$address$1"; }
[[ "$(status /mock.js)" == 204 ]] || { echo "/mock.js가 204가 아닙니다."; exit 1; }
[[ "$(status /api/access-mode)" == 502 ]] || { echo "Backend 없이 /api/가 502가 아닙니다."; exit 1; }
echo "Frontend 스모크 검사 통과: $image"
