# 배포 연동 계약

기존 팀 GitOps 플랫폼을 유지하면서 V2.1.1 Backend 및 Database를 연동하기 위한 요구사항입니다. 실제 Manifest 변경은 CI/CD 담당자와 협의하며 이 문서 자체는 배포 지시나 적용 완료 기록이 아닙니다.

## 서비스 및 환경변수

Frontend는 `release-guard-backend:8080`으로 `/api/`를 전달합니다. Backend는 `release-guard-postgrest:3000`, PostgREST는 `release-guard-database:5432`를 사용합니다. Backend `/healthz`는 프로세스 상태만 확인합니다.

| Backend 변수 | 요구값 |
|---|---|
| MODE | manager |
| NAMESPACE | Downward API metadata.namespace |
| RG_PREFIX | rg-v2- |
| RG_LABEL | releaseguard-v2 |
| RG_BUILT | 1 |
| RG_IMAGE | 실제 Backend 릴리스 이미지 Digest |
| RG_IMAGE_PULL_SECRET | ghcr-pull |
| RG_POSTGREST_URL | http://release-guard-postgrest:3000 |
| RG_AUTH_MODE | 공개 Route에서는 admin 권장, 합의 필요 |
| RG_TOKEN | rg-v2-auth/token |
| RG_PROBE_TOKEN | rg-v2-probe-auth/token |
| RG_JWT_SECRET | rg-v2-jwt-auth/secret |

인증 값은 32자 이상이며 Git 외부에서 관리합니다. Manager와 Probe의 Probe 토큰 및 Manager와 PostgREST의 JWT 비밀키는 각각 일치해야 합니다. 테스트베드 DB는 `rg-v2-customer-auth/password`를 사용합니다.

## 권한과 네트워크

Backend ServiceAccount 토큰을 활성화하고 Namespace Role 및 RoleBinding을 검토합니다. Probe의 ServiceAccount 토큰은 비활성 상태를 유지합니다.

| 리소스 | verbs |
|---|---|
| apps/deployments | get, list, create, delete, patch |
| core/services | get, create, delete |
| core/pods | get, list |
| networking.k8s.io/networkpolicies | get: 6개 프로파일 정책, patch: monitoring 제외 5개 |

정책 이름은 `rg-v2-profile-<profile>`입니다. Backend는 Kubernetes API, PostgREST, Probe Pod IP 9090 및 관리 앱 Service 8080에 접근할 수 있어야 합니다. 앱은 DNS, Control 및 프로파일 허용 대상에 접근합니다. NetworkPolicy의 허용 규칙은 합집합이므로 추가 정책의 영향도 검토합니다.

## DB 초기화

기존 StatefulSet과 PVC를 유지합니다. 팀 migration runner는 번호 및 체크섬을 확인하고 트랜잭션으로 적용합니다. 이미 적용한 SQL을 변경하지 않습니다. `database/migrations/0001_initial_schema.sql`을 사용하며 개인 설치용 Backend SQL을 직접 적용하지 않습니다.

마이그레이션 적용 후 승인된 절차로 `rg_authenticator` 비밀번호를 등록하고 `PGRST_DB_URI`에 동일한 로그인 정보를 반영합니다. `PGRST_DB_SCHEMAS=api`, `PGRST_JWT_SECRET` 공유, `PGRST_DB_ANON_ROLE` 제거가 필요합니다. 기존 public/web_anon 구성과 호환되지 않습니다.

## 테스트베드와 통합 확인

이미지 모드의 `backend/generate.py`가 생성하는 `team-testbed.json`은 7개 정책, Control 및 6개 업무 서비스, 6개 샘플 앱의 Deployment/Service로 구성합니다. 플랫폼과 RBAC는 포함하지 않습니다. 실제 Namespace, quota, 기존 리소스, Secret, 릴리스 Digest 확인 후 합의된 담당자가 최초 1회 적용합니다. 지속 ArgoCD Sync 및 개인 전체 설치 Manifest의 팀 적용은 제외합니다.

통합 시 실제 DB migration, JWT 역할, RBAC, 이미지 pull, Probe 접근, Frontend 조회 및 변경, 사건 저장을 확인합니다. 프로세스 smoke 및 PR CI만으로 전체 연동 성공을 주장하지 않습니다. 실제 팀 Namespace와 인증 모드 및 배포 순서는 담당자와 확정합니다.
