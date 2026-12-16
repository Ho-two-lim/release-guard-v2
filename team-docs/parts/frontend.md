# Frontend 파트 문서

## 개요

ReleaseGuard 대시보드입니다. Backend Manager의 `/api/`를 4초마다 조회해 판정 현황, 접근 매트릭스, 앱과 정책 상태, 위반과 장애 이력을 표시하고, 앱 배포와 정책 변경, 시나리오 실행 요청을 Manager에 보냅니다. 담당자는 강주호(화면)와 권우림(API 연동 공동)입니다.

API 계약의 원본은 [팀 공통 API 명세](../spec/api.md)이고, 요청과 응답의 세부 형식은 [Backend API 문서](../../backend/docs/API.md)를 따릅니다. 이 문서는 Frontend가 사용하는 범위만 요약합니다.

## 범위

구현한 기능은 다음과 같습니다.

| 화면 | 내용 |
|---|---|
| 운영 현황 | PASS, FAIL, UNKNOWN, 진행 중 사건 수, 판정 분포, 업무 서비스 6개 가용성, 진행 중 사건과 관리 앱 목록 |
| 접근 검증 | 앱 × 업무 서비스 접근 매트릭스(기대 ALLOW/DENY와 판정), 셀별 DNS, TCP, HTTP 근거, Probe 상태 |
| 앱 관리 | 승인 이미지와 권한 프로파일로 앱 배포, 권한 변경, 실제 HTTP 응답 확인, 삭제 |
| 정책 관리 | 프로파일별 기대 허용 대상 편집과 정식 적용, 기대 정책으로 복구, 선언된 NetworkPolicy 비교 |
| 시나리오 | 정책 오류 주입(금지 경로 열기, 허용 경로 막기), 업무 서비스 중단과 HTTP 오류, 앱과 Probe 중단 |
| 이력 | 위반과 장애 이력(OPEN, RECOVERED, CLOSED 필터), 최근 24시간 서비스 통계, 관리 요청 감사 이력 |
| 공통 | 접근 모드 확인(demo 자동 연결, admin 토큰 인증), 결과 신선도 표시, 확인 창과 결과 알림 |

화면의 상태 처리 규칙은 Backend 검증 UI와 같습니다.

- 재검사 중(`pending`)이거나 오래된 결과(`fresh=false`)는 Manager가 UNKNOWN으로 내려 주며 화면도 그대로 표시합니다.
- 조회가 실패하거나 마지막 성공 조회 또는 검사 시각이 60초를 넘으면 모든 판정과 서비스를 UNKNOWN으로 바꾸고 정책 적용을 막습니다.
- 관리 요청을 처리하는 동안 기존 결과를 무효로 표시하고 다른 관리 요청을 막습니다.
- 정책 초안은 불러온 시점의 `config_revision`을 `base_revision`으로 보냅니다. 그 뒤 설정이 바뀌면 적용 버튼을 막고 다시 불러오도록 안내합니다.

제외한 기능은 다음과 같습니다.

- 판정과 통계 계산: Manager와 DB 값을 그대로 표시합니다.
- 권한 결정: 화면의 인증 상태는 편의용입니다. 실제 인증은 Manager가 모든 요청마다 검사합니다.

## 구조와 인터페이스

| 경로 | 내용 |
|---|---|
| `frontend/src/index.html` | 사이드바와 6개 화면의 틀, 확인 창 |
| `frontend/src/app.js` | 접근 모드 확인, 상태 조회와 렌더링, 관리 요청, 신선도와 정책 초안 처리 |
| `frontend/src/style.css` | 다크 테마 스타일 |
| `frontend/src/fonts/` | Pretendard 글꼴 4종(Regular, Medium, SemiBold, Bold, 한글 2,780자 subset)과 라이선스(SIL OFL 1.1) |
| `frontend/src/mock.js` | 개발용 Mock. 주소에 `?mock=`을 붙였을 때만 Manager API 대신 가짜 응답을 돌려줍니다. |
| `frontend/nginx/default.conf.template` | nginx server 설정 템플릿. 8080에서 화면을 제공하고 `/api/`를 Backend로 전달하며, 운영에서는 `mock.js`를 내보내지 않습니다. |
| `frontend/nginx/18-release-guard-api.envsh` | 컨테이너 시작 시 `/api/` 전달 대상과 DNS resolver를 정해 템플릿에 넣는 스크립트 |
| `frontend/Dockerfile` | `nginx-unprivileged:1.27-alpine`(CI fixture와 같은 Digest) 기반 이미지. 임의 UID와 그룹 0으로 실행할 수 있습니다. |
| `frontend/scripts/release/smoke.sh` | Release 빌드 후 이미지 스모크 검사(`/` 200, `/mock.js` 204, Backend 없이 기동) |
| `frontend/tests/app.test.js` | `app.js` 상태 처리 단위 테스트 |

HTML, CSS, JavaScript만 사용하며 프레임워크와 빌드 단계가 없습니다. 웹 루트는 `frontend/src`입니다. 글꼴을 포함한 모든 화면 파일을 이미지 안에서 제공하므로 화면을 여는 브라우저에 인터넷 연결이 없어도 같은 모양으로 표시됩니다.

### 배포 조건과 /api/ 전달

배포 Manifest는 `release-guard-gitops`의 `components/frontend/`에 있습니다. 이미지는 그 조건에 맞춰 만듭니다.

| 조건 | GitOps 값 | 이미지 처리 |
|---|---|---|
| 실행 사용자 | `runAsNonRoot: true`, 권한 상승 금지, Capability 전체 제거 | 숫자 UID `1001`로 실행하고, 시작 시 쓰는 경로를 그룹 0에 쓰기 가능하게 둡니다. |
| 포트와 Readiness | 8080, `/` | nginx가 8080에서 `index.html`을 200으로 응답합니다. |
| 외부 접근 | Route(edge TLS)와 Router 유입 허용 NetworkPolicy | 화면과 `/api/`가 같은 Route로 공개됩니다. |
| Backend 연결 | Backend Service `release-guard-backend:8080`, Frontend에서의 유입 허용 | `/api/`의 기본 전달 대상입니다. |

`/api/` 전달 대상은 컨테이너 환경 변수로 바꿀 수 있습니다.

| 변수 | 기본값 | 내용 |
|---|---|---|
| `RG_API_SERVICE` | `release-guard-backend` | 전달할 Service 이름. 짧은 이름에는 Pod의 첫 번째 search 도메인(`<namespace>.svc.cluster.local`)을 붙입니다. |
| `RG_API_PORT` | `8080` | 전달할 포트 |
| `RG_API_UPSTREAM` | 없음 | `host:port`를 직접 지정하면 위 두 값보다 우선합니다. |
| `RG_RESOLVER` | `/etc/resolv.conf`의 nameserver | nginx가 대상 이름을 찾을 DNS 서버 |

nginx는 `/api/` 대상 이름을 요청할 때마다 찾습니다. Backend Service가 없거나 아직 준비되지 않아도 Frontend는 시작하며, 그동안 `/api/` 요청만 502로 응답하고 화면은 조회 실패로 표시합니다. Backend를 검사 환경 생성기의 기본 이름(`rg-v2-manager`)으로 따로 배포하는 경우 `RG_API_SERVICE=rg-v2-manager`를 지정하십시오.

### 사용하는 API

| Method | 경로 | 화면 |
|---|---|---|
| GET | `/api/access-mode` | 접근 모드 확인(인증 불필요) |
| GET | `/api/state` | 모든 화면의 현재 상태, 4초 주기 |
| GET | `/api/app-preview?name=<앱>` | 앱 관리의 응답 확인 |
| GET | `/api/service_stats` | 이력의 서비스 통계 |
| POST | `/api/deploy`, `/api/delete`, `/api/profile` | 앱 관리 |
| POST | `/api/policy`, `/api/repair` | 정책 관리 |
| POST | `/api/fault`, `/api/scenario` | 시나리오 |

- admin 모드에서는 모든 요청에 `X-RG-Token` 헤더를 붙입니다. 토큰은 페이지 메모리에만 두며 새로 고침하면 다시 인증해야 합니다.
- 응답 `partial=true`는 일부만 변경되었을 수 있다는 뜻이므로 오류 메시지 앞에 `[부분 변경 가능]`을 붙여 표시합니다.
- 조회 요청은 20초, 관리 요청은 90초 뒤 시간 초과로 처리합니다. nginx의 `proxy_read_timeout`은 100초입니다.
- 경로, 필드, 오류 형식이 바뀌면 Backend가 [공통 API 명세](../spec/api.md)를 먼저 갱신하고 Frontend가 그 PR을 리뷰합니다.

## 실행과 테스트

Backend 없이 Mock으로 확인하려면 다음을 실행하십시오.

```bash
cd frontend/src
python3 -m http.server 8000
```

| 주소 | 시나리오 |
|---|---|
| `http://localhost:8000/?mock=0` | 정상 운영(앱 6개, 36개 경로 PASS) |
| `http://localhost:8000/?mock=s2` | development 프로파일의 customer-db 금지 경로 열림(40 PASS, 2 FAIL) |
| `http://localhost:8000/?mock=s9` | customer-api 서비스 중단 |
| `http://localhost:8000/?mock=admin` | 관리자 인증 모드(토큰 `mock-admin-token`) |
| `http://localhost:8000/?mock=0&offline=15` | 15초 뒤부터 API 실패를 흉내 내 결과 무효 표시 확인 |

Mock은 배포, 정책 변경, 오류 주입, 복구, 시나리오 요청을 메모리 안에서 반영하므로 화면 흐름을 그대로 확인할 수 있습니다. 주소에 `?mock=`이 없으면 `/api/`의 Manager를 조회합니다.

정적 분석, 정책 검사, 단위 테스트는 다음과 같이 실행합니다.

```bash
scripts/check.sh frontend
```

컨테이너로 확인하려면 다음을 실행하십시오. Backend 없이 실행하면 화면은 열리고 `/api/`는 502로 응답합니다. 로컬 Backend에 연결하려면 `RG_API_UPSTREAM`을 지정하십시오.

```bash
docker build -t release-guard-frontend:local frontend
docker run --rm --user 10001:0 -p 8080:8080 release-guard-frontend:local
docker run --rm --user 10001:0 -p 8080:8080 -e RG_API_UPSTREAM=host.docker.internal:8080 release-guard-frontend:local
```

## 현재 상태와 미구현

- Backend(#52)와 공통 명세(#55)가 병합되었습니다. Frontend가 쓰는 API 경로, `/api/state` 필드, 오류 형식, 인증 방식, Service 이름을 코드로 대조했고 일치합니다. 실제 Backend와의 연동은 ROSA에 Backend, PostgREST, 검사 환경이 배포된 뒤 확인합니다.
- 계획서의 출발지 4곳(Internal, Tenant, Edge-Direct, Edge-Office) 기준 화면은 검사 구조 변경 제안에 맞춰 제외했습니다.
- GitOps의 Backend는 `RG_AUTH_MODE=admin`으로 설정되어 있습니다. [배포 연동 명세](../spec/deployment.md)에는 아직 팀 합의가 필요한 항목으로 남아 있습니다. Frontend는 공개 Route로 열리고 `/api/`가 같은 Route로 전달되므로 demo 모드로 배포하지 않습니다.
- Release 빌드(2026-12-10)에서 이미지 빌드와 스모크 검사가 통과했습니다. 임의 UID 실행, `/` 200, `/mock.js` 204, Backend 없이 `/api/` 502를 확인했습니다.
- Backend Service 이름은 배포 연동 명세와 GitOps의 `release-guard-backend:8080`입니다.

## 관련 결정

- [내부 Probe 기반 검사 구조 변경 제안](../decisions/probe-architecture.md)(팀 승인 요청 중): Frontend는 이 구조에 맞춰 출발지 4곳 기준 화면을 제외하고 앱 × 업무 서비스 매트릭스로 표시합니다.
