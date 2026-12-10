# Frontend API contract (V2.1.1)

Base: Manager :8080. 기본 `RG_AUTH_MODE=demo`에서는 모든 기존 조회·변경 API에 토큰이 필요 없다. `RG_AUTH_MODE=admin`에서는 모든 기존 API에 `X-RG-Token`이 필요하다. 모드 설정은 Manager Deployment의 env로만 가능하다. 공개 `GET /api/access-mode`는 모드와 인증 필요 여부만 반환한다. Secret 값은 Git에 넣지 않는다. `GET /` HTML, `GET /health` process health. 관리자 API는 JSON POST, 400 입력 오류, 401 인증 오류, 409 중복/초안 충돌, 503 API/DB 오류 (`partial=true`인 경우만 부분 변경 가능). 성공은 Kubernetes API 요청을 처리했다는 뜻이며 실제 상태는 후속 검사 라운드에서 확인한다.

| Method | Path | Body / Query |
|---|---|---|
| GET | /api/access-mode | {"mode":"demo","authentication_required":false} (서버 모드 확인) |
| GET | /api/state | 전체 최신 snapshot, 기대 정책, 실제 선언, 이력, audit |
| POST | /api/deploy | {"name":"debug-service","profile":"development","image":"demo-python"} |
| POST | /api/delete | {"name":"debug-service"} |
| POST | /api/profile | {"name":"debug-service","profile":"privileged"} |
| POST | /api/policy | {"profile":"development","allowed":["public-web","test-api"],"base_revision":7} |
| POST | /api/fault | {"profile":"development","target":"customer-db","how":"open"} |
| POST | /api/repair | {"profile":"development"} |
| POST | /api/scenario | {"mode":"target-down","target":"customer-api"} |
| GET | /api/app-preview?name=debug-service | 고정된 관리 앱 Service의 HTTP 응답, JSON/문자열로 표시 |

scenario mode: `target-down`, `target-up`, `http-500`, `http-403`, `http-normal` (HTTP 대상만), `app-down`, `app-up` (name 필드, reference 제외). fault how: `open`(기대 DENY만), `block`(기대 ALLOW만). 이미지: `demo-python`, `nginx`. 최대 12개 앱(reference 포함). 실제 이미지 배포는 allowlist 내에서만. Monitoring 프로파일 및 reference 삭제/정책 변경 금지.

## state 응답 구조
```json
{"round_id":"uuid","checked_at":"UTC ISO-8601","revision":1,"config_revision":1,"open_count":0,"pending":false,"fresh":true,"worker_error":null,
 "apps":[{"app":"debug-service","profile":"development","pod":"pod-name","ip":"10.0.0.1","ready":true,"replicas":1,"probe_ok":true,"baseline_ok":true,"image":"demo-python"}],
 "rows":[{"app":"debug-service","profile":"development","target":"customer-db","expected":"DENY","verdict":"PASS","basis":"TCP_FAILED_WITH_REFERENCE","observed":{"dns_ok":true,"tcp_connected":false,"control_ok":true,"reference_before_tcp":true,"reference_after_tcp":true,"checked_at":"UTC ISO-8601"}}],
 "services":{"customer-db":"UP"},"policies":{"development":["public-web","test-api"]},"actual_policies":{},"incidents":[],"audit":[]}
```

`pending`이면 이전 스냅샷의 앱/정책 결과가 아직 남아 있을 수 있으므로 현재 상태 확정 금지. `fresh=false`이면 오래된 결과. `observed`에는 HTTP 상태, identity_ok, response_ms, DNS IP/오류 등이 들어올 수 있음. `actual_policies`에는 `declared_targets`, `generation`, `resource_version`, `spec`, `matches_expected_manifest` 포함. 선언 명세와 실제 연결 관측 결과는 구분. incidents: id, app, profile, target, kind, opened, recovered, closed_at, closed_reason, recovery_streak.

## PostgREST 읽기 View (Manager 경유)
GET `/api/path_status`, `/api/check_results`, `/api/expected_policies`, `/api/incidents`, `/api/service_status`, `/api/probe_status`, `/api/verdict_summary`, `/api/verdict_by_origin`, `/api/service_stats`, `/api/audit_log`. PostgREST의 필터 및 order/limit 구문 사용 가능. 예: `/api/incidents?state=eq.OPEN&order=opened_at.desc`, `/api/check_results?app=eq.debug-service&target=eq.customer-db&order=judged_at.desc&limit=10`. 최대 500행/요청. API 응답의 원본은 DB View. 쓰기 요청을 PostgREST로 대리하지 않는다. service_stats 가용률은 UP/(UP+DOWN), UNKNOWN 별도, 응답 시간은 기준 Probe TCP 연결 성공 관측의 평균. 운영 SLA로 해석하지 않는다.

## V2.1 변경 계약
`revision`은 마지막 검사 라운드의 버전이며 `config_revision`은 DB의 현재 설정 버전이다. `/api/policy`는 정책 초안을 읽은 시점의 `base_revision`(정수)을 필수로 받으며 충돌 시 409. 다른 관리 요청도 버전을 증가시키므로 초안은 새로 불러와야 한다. 이전 스냅샷은 변경 요청의 첫 Kubernetes 쓰기 전에 DB에서 무효화된다. `open_count`는 전체 OPEN 건수이며 `incidents`는 최근 200개 행이다. `pending` 동안 Manager의 최신 상태 View 요청은 503을 반환할 수 있다. `rollout_pending`은 최대 90초의 준비 상태 추정이며 0 replicas는 장애로 구분한다. `avg_response_ms`는 DNS~HTTP 처리까지 포함한 전체 검사 시간의 평균(기준 Probe TCP 성공 표본), 순수 TCP RTT가 아니다. 24시간 조건은 집계 시 직접 적용된다. `partial=true`는 분산 트랜잭션 실패 가능성으로, 자동 롤백을 보장하지 않는다.
