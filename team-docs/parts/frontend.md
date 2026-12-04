# Frontend 파트 문서

## 개요

ReleaseGuard 대시보드입니다. PostgREST(`/api/`)에서 판정 결과를 조회해 서비스 상태, 접근 경로 판정, 위반과 장애 이력을 표시합니다. 담당자는 강주호(화면)와 권우림(API 연동 공동)입니다.

## 범위

구현한 기능은 다음과 같습니다.

| 화면 | 내용 |
|---|---|
| 개요 | 판정 요약(전체, PASS, FAIL, UNKNOWN), 열린 위반과 장애, 판정 분포, 출발점별 판정, 서비스 가용성, 테스트베드 구성도 |
| 접근 경로 | 출발점 × 대상 매트릭스와 경로 목록, 검색과 필터, 경로 상세(기대값, 판정 근거, 최근 검사 결과) |
| 이력 · 상태 | 위반과 장애 이력(OPEN, RECOVERED), Probe와 Proxy 상태 |
| 공통 | 10초 자동 갱신, 마지막 갱신 시각, API 실패 시 "데이터 지연" 배너와 판정 흐림 표시 |

제외한 기능은 다음과 같습니다.

- 판정과 통계 계산: Backend와 DB 값을 그대로 표시하며 화면에서 다시 계산하지 않습니다.
- 쓰기 요청: 화면은 조회만 하며, nginx도 `/api/`의 GET 이외 요청을 막습니다.
- 정책 수정과 자동 복구: 위반 경로와 근거를 보여 주는 데까지만 담당합니다.

## 구조와 인터페이스

| 경로 | 내용 |
|---|---|
| `frontend/src/index.html` | 사이드바(개요, 접근 경로, 이력 · 상태)와 페이지 틀 |
| `frontend/src/app.js` | 데이터 조회, 페이지 렌더링, 10초 자동 갱신, 데이터 지연 표시 |
| `frontend/src/style.css` | 다크 테마 스타일 |
| `frontend/src/mock.js` | 개발용 Mock 데이터. 주소에 `?mock=`을 붙였을 때만 사용합니다. |
| `frontend/nginx/api.conf` | `/api/`를 PostgREST로 전달하는 nginx 설정. GET만 허용하고 운영에서는 `mock.js`를 내보내지 않습니다. |

HTML, CSS, JavaScript만 사용하며 프레임워크와 빌드 단계가 없습니다. 웹 루트는 `frontend/src`입니다.

### 조회하는 API(초안)

공통 명세가 확정되기 전까지 화면이 기대하는 형식입니다. 명세가 `team-docs/spec/`에 확정되면 그 문서를 원본으로 삼고 이 절은 링크로 바꿉니다. 이름이나 열이 바뀌면 `app.js`의 `api(...)` 호출부와 `mock.js`를 함께 고칩니다.

| 항목 | 값 |
|---|---|
| 출발점 `origin`, `probe` | `internal`, `tenant`, `edge_direct`, `edge_office` |
| 대상 `target` | `public-web`, `customer-api`, `document-service`, `customer-db` |
| 기대 `expected` | `allow`, `deny` |
| 판정 `verdict` | `PASS`, `FAIL`, `UNKNOWN` |
| 시각 | ISO 8601(`timestamptz`) |

| 테이블 · View | 화면이 사용하는 열 | 상태 |
|---|---|---|
| `path_status` | origin, target, expected, verdict, basis, judged_at | 계획서에 있음 |
| `check_results` | probe, target, protocol, success, status_code, response_ms, failure_type, error_message, checked_at | 계획서에 있음 |
| `incidents` | id, kind, origin, target, state, opened_at, recovered_at, duration_sec, basis | 계획서에 있음. `duration_sec`은 추가 요청 |
| `probe_status` | probe, last_checked_at, age_sec, fresh, baseline_ok | 계획서에 있음. 열 이름은 제안 |
| `service_stats` | target, availability_24h, avg_response_ms | 계획서에 있음. 열 이름은 제안 |
| `verdict_summary` | total, pass, fail, unknown | 추가 요청 |
| `verdict_by_origin` | origin, total, pass, fail, unknown | 추가 요청 |

- 검사 대상이 아닌 경로는 `path_status`에 행이 없으면 "검사 제외"로 표시합니다.
- Edge 경로 결과는 `probe`를 `edge_direct`, `edge_office`로 구분해 저장해야 합니다.
- 대시보드용 PostgREST 역할은 위 테이블과 View에 `SELECT` 권한만 가집니다.

## 실행과 테스트

Backend 없이 Mock 데이터로 확인하려면 다음을 실행하십시오.

```bash
cd frontend/src
python3 -m http.server 8000
```

| 주소 | 시나리오 |
|---|---|
| `http://localhost:8000/?mock=0` | 정상 운영 |
| `http://localhost:8000/?mock=s2` | 시나리오 2(Tenant에서 고객정보 API 접근 위반) |
| `http://localhost:8000/?mock=e2b` | E2-b(외부 노출, 확장) |
| `http://localhost:8000/?mock=e4` | E4(Proxy 중단, 확장) |
| `http://localhost:8000/?mock=s2&offline=15` | 15초 뒤부터 API 실패를 흉내 내 데이터 지연 표시 확인 |

주소에 `?mock=`이 없으면 `/api/`(PostgREST)에서 조회합니다. 실제 연결 시 `frontend/nginx/api.conf`의 `releaseguard-api`를 PostgREST Service 이름으로 바꾸십시오.

정적 분석과 정책 검사는 다음과 같이 실행합니다.

```bash
scripts/check.sh frontend
```

## 현재 상태와 미구현

- 화면은 Mock 데이터 기준으로 동작합니다. PostgREST 연동은 Backend와 Database 구현 후 확인합니다.
- `frontend/tests`에 단위 테스트가 아직 없습니다.
- 글꼴(Pretendard)을 외부 CDN에서 불러오므로 정책 검사가 주의로 표시합니다. 클러스터에서 외부 접속이 막히면 시스템 글꼴로 표시됩니다.
- 컨테이너 이미지와 배포 Manifest는 아직 없습니다.

## 관련 결정

- 아직 없습니다.
