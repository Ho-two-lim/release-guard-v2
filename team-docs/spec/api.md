# HTTP API 계약

V2.1.1 Manager와 Frontend 간 인터페이스의 통합 제안입니다. 기존 API 경로와 필드 의미를 유지하며 실제 연동 검증 후 확정합니다.

## 접근과 인증

Frontend는 동일 출처의 `/api/`를 Manager 8080으로 전달합니다. `GET /api/access-mode`는 공개이며 `mode`, `authentication_required`를 반환합니다. demo 모드는 관리 인증이 없고 admin 모드는 조회 및 변경 API에 `X-RG-Token`이 필요합니다. 모드는 서버 환경변수로 설정합니다. `/health`, `/healthz`는 프로세스 응답만 확인합니다.

## 요청 인터페이스

| Method | 경로 | JSON 필드 또는 Query |
|---|---|---|
| GET | `/api/state` | 없음 |
| GET | `/api/access-mode` | 없음 |
| GET | `/api/app-preview` | `name` |
| POST | `/api/deploy` | `name`, `profile`, `image` |
| POST | `/api/delete` | `name` |
| POST | `/api/profile` | `name`, `profile` |
| POST | `/api/policy` | `profile`, `allowed`, `base_revision` |
| POST | `/api/fault` | `profile`, `target`, `how` |
| POST | `/api/repair` | `profile` |
| POST | `/api/scenario` | `mode`, `target` 또는 `name` |

이미지는 `demo-python`, `nginx`만 허용합니다. reference 포함 최대 12개 앱입니다. monitoring은 예약 프로파일입니다. `how=open`은 기대 DENY, `how=block`은 기대 ALLOW 경로에 사용합니다. 시나리오는 `target-down`, `target-up`, `http-500`, `http-403`, `http-normal`, `app-down`, `app-up`입니다. HTTP 시나리오는 HTTP 대상에만 적용하며 앱 시나리오는 `name`을 사용하고 reference를 제외합니다.

## 상태 응답

| 필드 | 의미 |
|---|---|
| `round_id`, `checked_at` | 라운드 UUID 및 UTC 검사 완료 시각 |
| `revision`, `config_revision` | 검사 버전 및 현재 설정 버전 |
| `pending`, `fresh`, `worker_error` | 재검사 필요 여부, 신선도, Worker 오류 |
| `apps` | 앱 이름, 프로파일, Pod, IP, readiness, replicas, Probe 및 Control 상태, 이미지 |
| `rows` | app, profile, target, expected, verdict, basis, observed |
| `services` | 대상별 UP, DOWN, UNKNOWN |
| `policies`, `actual_policies` | 기대 허용 대상 및 선언 정책 정보 |
| `open_count`, `incidents`, `audit` | 전체 OPEN 수, 최근 사건 200개 및 감사 100개 |

`observed`에는 DNS 성공 여부, TCP 연결 여부, HTTP 상태, identity, Control, Reference 전후 TCP, 검사 시각, 응답 시간 및 오류 정보가 포함될 수 있습니다. 미관측 필드를 성공이나 실패로 간주하지 않습니다. `actual_policies`의 `matches_expected_manifest`는 해당 선언 비교이며 전체 유효 정책의 증명이 아닙니다.

## 오류와 변경 처리

| 상태 | 의미 |
|---|---|
| 400 | 입력 오류 |
| 401 | 인증 오류 |
| 409 | 중복 또는 Revision 충돌 |
| 503 | API 또는 DB 오류, 일부 최신 조회의 재검사 대기 |

`partial=true`는 일부 변경 가능성을 나타내며 자동 롤백을 보장하지 않습니다. 관리 요청 성공은 실제 접근 정책 검증 성공과 구분합니다. 정책 초안의 `base_revision`은 조회 당시 `config_revision`을 사용합니다.

## 화면 상태 처리

기존 Frontend는 4초마다 조회하며 조회 20초, 관리 요청 90초의 시간 제한을 사용합니다. nginx 읽기 제한은 100초입니다. 조회 실패 또는 마지막 성공 조회나 검사 시각이 60초를 넘으면 UNKNOWN으로 표시하고 정책 적용을 막습니다. pending 상태에서는 이전 스냅샷을 현재 상태로 확정하지 않습니다. admin 토큰은 페이지 메모리에만 유지합니다.

DB View 조회는 [데이터 계약](data.md)을 따릅니다. 화면에서 RPC를 직접 호출하지 않습니다.
