# Backend 구현 및 배포 명세

## 개요

Backend 담당은 권우림이며, 권한 프로파일별 네트워크 접근을 검사하고 기대 정책과 비교하여 판정 및 사건 이력을 관리합니다. 기존 Frontend의 API 계약을 유지합니다.

## 범위

Manager는 관리 및 조회 API를 제공하고 Worker는 검사 라운드를 실행합니다. Probe는 DNS, TCP, HTTP를 검사하며 PostgreSQL 및 PostgREST는 판정과 이력을 저장하고 조회합니다. 외부 네트워크 전체, 실제 패킷 추적 및 완전한 Zero Trust는 지원하지 않습니다. Gatus, Frontend, 공용 CI/CD는 변경하지 않습니다.

## 구조와 인터페이스

- `backend/src/`: Manager, Worker, Probe, 리소스 모델, Kubernetes 및 PostgREST 클라이언트입니다.
- `backend/tests/`: 단위 테스트 및 검증용 UI 테스트입니다.
- `backend/Dockerfile`: Python 3.12 단일 이미지이며 `MODE` 환경변수로 역할을 선택합니다.
- `backend/generate.py`: 개인 검증용 전체 명세와 팀 테스트베드 전용 명세를 생성합니다.
- API 세부 계약은 [Backend API](../../backend/docs/API.md)를 참고하십시오.

### 배포 환경 계약

팀 GitOps의 `release-guard-backend` Service와 8080 포트, `/healthz` 경로를 유지합니다. `/healthz`는 HTTP 프로세스 응답만 검증하며 DB 및 검사 엔진 정상 상태를 보장하지 않습니다. 실제 상태는 인증된 `/api/state`의 `fresh`, `pending`, `worker_error` 및 검사 결과를 확인하십시오.

기존 팀 GitOps에는 아래 환경변수와 권한을 별도로 반영해야 합니다. 이는 적용 요청 명세이며 GitOps 변경 완료를 뜻하지 않습니다.

| Backend 변수 | 값 또는 주입 방법 |
| --- | --- |
| `MODE` | `manager` |
| `NAMESPACE` | Downward API `metadata.namespace` (`team4` 예정) |
| `RG_PREFIX` | `rg-v2-` |
| `RG_LABEL` | `releaseguard-v2` |
| `RG_BUILT` | `1` (Dockerfile 기본) |
| `RG_IMAGE` | 실제 Backend 릴리스 이미지 `ghcr.io/ho-two-lim/release-guard-backend@sha256:실제_digest` |
| `RG_IMAGE_PULL_SECRET` | `ghcr-pull` |
| `RG_POSTGREST_URL` | `http://release-guard-postgrest:3000` |
| `RG_AUTH_MODE` | 공개 Route에서는 `admin` 권장, 팀 합의 후 확정 |
| `RG_TOKEN` | `rg-v2-auth` Secret의 `token` |
| `RG_PROBE_TOKEN` | `rg-v2-probe-auth` Secret의 `token` |
| `RG_JWT_SECRET` | `rg-v2-jwt-auth` Secret의 `secret` |

인증 값은 각각 32자 이상으로 구성하고 Git 외부에서 관리하십시오. Probe와 Manager의 Probe 토큰, PostgREST와 Manager의 JWT 비밀키는 각각 동일해야 합니다. 실제 토큰 값을 카카오톡, PR, 로그에 남기지 마십시오. 테스트베드 Customer DB에는 `rg-v2-customer-auth` Secret의 `password`가 필요합니다.

### RBAC 및 네트워크

기존 `release-guard-backend` ServiceAccount를 사용하고 Backend Pod의 ServiceAccount 토큰을 활성화하십시오. 다음 Namespace Role과 RoleBinding을 검토하여 적용하십시오.

| API group | 리소스 | verbs |
| --- | --- | --- |
| `apps` | deployments | get, list, create, delete, patch |
| core | services | get, create, delete |
| core | pods | get, list |
| `networking.k8s.io` | networkpolicies | get (아래 6개 프로파일 정책), patch (monitoring 제외 5개 정책) |

NetworkPolicy의 resourceNames는 `rg-v2-profile-public`, `rg-v2-profile-partner`, `rg-v2-profile-internal`, `rg-v2-profile-privileged`, `rg-v2-profile-development`, `rg-v2-profile-monitoring`입니다. patch 권한에서 monitoring 정책을 제외하십시오. Deployment와 Service의 생성 권한은 일반 Namespace RBAC만으로 이름 접두사 제한이 불가능하므로 Manager의 소유권 검사와 admin 인증 및 Namespace 격리를 병행합니다. 클러스터 관리자 권한은 필요하지 않습니다.

Backend에서 Kubernetes API, PostgREST 3000, Probe Pod IP 9090, 관리 앱 Service 8080에 접근할 수 있어야 합니다. 테스트 앱은 DNS 및 프로파일 정책에 따른 대상 포트 8080/5432만 접근하도록 유지하십시오. 팀의 다른 NetworkPolicy가 해당 Pod에 추가 허용을 부여하는지 확인하십시오. Probe Pod의 ServiceAccount 토큰은 비활성 상태를 유지합니다.

### DB 및 PostgREST

팀 PostgreSQL StatefulSet과 PVC를 그대로 사용합니다. 초기 SQL은 `rg` 내부 스키마, `api` 노출 스키마와 `rg_authenticator`, `rg_reader`, `rg_writer` 역할을 필요로 합니다. Database 담당 확인 후 `database/migrations/0001_initial_schema.sql`을 별도 PR로 반영하십시오. 기존 개인용 `backend/schema.sql`을 팀 DB에 직접 적용하지 마십시오. 팀 마이그레이션 실행기는 외부 트랜잭션을 사용하므로 psql 메타 명령, 바깥 BEGIN/COMMIT, 비밀번호 치환 문장을 분리해야 합니다. 이미 마이그레이션이 등록된 환경에서는 번호와 체크섬을 먼저 확인하십시오.

PostgREST는 기존 Service 이름과 포트를 유지하되 `PGRST_DB_SCHEMAS=api`, `PGRST_JWT_SECRET`을 `rg-v2-jwt-auth/secret`에서 주입하고 `PGRST_DB_ANON_ROLE=web_anon`을 제거하는 방향으로 협의하십시오. 기존 `release-guard-postgrest/PGRST_DB_URI`의 DB 로그인 역할은 `rg_authenticator`이며 실제 DB에 별도로 등록한 비밀번호와 일치해야 합니다. 기존 DB 이름은 `release-guard-database/POSTGRESQL_DATABASE` 값을 따릅니다. 실제 역할 생성, 비밀번호 주입 및 JWT 호출은 Database/CI/CD 담당자와 검증해야 합니다.

### 테스트베드 초기화

`generate.py`는 이미지 모드에서 `team-testbed.json`을 추가 생성합니다. 이 파일은 기본 Egress 거부 정책, 6개 프로파일 정책, Control 및 6개 업무 서비스, 6개 샘플 앱과 각 Service만 포함합니다. 팀 Backend, PostgreSQL, PostgREST, RBAC는 포함하지 않습니다. 기존 `deploy.json`, `gitops-platform.json`, `runtime-seed.json`은 개인 독립 설치용이므로 팀 환경에 그대로 적용하지 마십시오.

```bash
NAMESPACE=team4 RG_BUILT=1 RG_IMAGE='실제_릴리스_이미지_digest' RG_IMAGE_PULL_SECRET=ghcr-pull RG_AUTH_MODE=admin python3 backend/generate.py --output-dir /tmp/rg-team-seed
```

생성한 `team-testbed.json`은 담당자와 대상 Namespace, 자원 할당량, 기존 리소스 및 Secret을 확인한 후 최초 1회 적용하십시오. 실제 릴리스 Digest를 사용하십시오. 반복 적용 시 사용자 변경 정책과 앱이 초기 상태로 돌아갈 수 있으므로 ArgoCD 지속 Sync 대상으로 등록하지 않습니다. 개인 테스트베드 파일은 팀 Organization에 별도 등록하지 않습니다.

## 실행과 테스트

팀 저장소 루트의 `scripts/check.sh backend` 및 `scripts/check.sh docs`를 사용하십시오. Windows에서는 Git Bash 또는 아래 명령을 사용하십시오.

```bash
python -m ruff check backend
python -m ruff format --check backend
cd backend
python -m compileall -q src tests generate.py
python -m unittest discover -s tests -v
node tests/test_ui.js
node tests/test_access_ui.js
```

`backend/scripts/release/smoke.sh`는 기존 팀 Release hook이며 임의 UID, 8080 응답 및 admin 인증 거부를 검증합니다. DB나 Kubernetes에 연결하지 않습니다. 실제 데이터 연동은 별도로 확인하십시오.

## 현재 상태와 미구현

로컬 단위 테스트는 44개이며 두 UI VM 테스트를 포함한 실행 결과는 PR에 별도로 기재하십시오. Ruff 검사, Docker 이미지 빌드 및 스모크 실행, SQLFluff, 실제 팀 DB, ROSA 통합은 이 문서만으로 검증 완료를 주장할 수 없습니다. 기존 관리 앱의 이미지 업그레이드와 정책 외부 변경, 대상 Endpoint 정합성 등은 추가 안정화 대상입니다.

## 관련 결정

공통 CI/CD 절차는 [CI/CD 운영](../ops/cicd.md), 협업 방식은 [Git 운영 규칙](../ops/git.md)을 따릅니다. 배포 계약은 팀 확인 후 확정합니다.
