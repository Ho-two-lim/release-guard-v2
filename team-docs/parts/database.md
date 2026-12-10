# Database

## 개요

PostgreSQL 16에 기대 접근 정책, 검사 결과, 사건 및 감사 이력을 저장하고 PostgREST를 통해 Backend에 조회 및 변경 인터페이스를 제공합니다. 담당은 권우림입니다.

## 범위

- `rg` 내부 스키마 및 `api` 노출 스키마를 구성합니다.
- 검사 라운드, 경로 판정, 정책 Revision, 장애 이력 및 감사 이력을 저장합니다.
- 조회 전용 역할과 RPC 실행 역할을 분리합니다.
- Kubernetes 배포 설정과 실제 Secret 등록은 GitOps 운영 범위에 포함됩니다.

## 구조와 인터페이스

### 마이그레이션

`database/migrations/0001_initial_schema.sql`은 초기 스키마와 기본 정책 6개, View 10개, RPC 4개를 정의합니다. 기존 Backend의 개인 설치용 SQL과 데이터 계약을 유지합니다. 팀 Release는 이 파일을 GitOps Database ConfigMap으로 전달하고 PostgreSQL 시작 시 번호 순서대로 적용합니다. 적용된 파일은 변경하지 않고 이후 변경은 다음 번호의 SQL로 추가하십시오. 적용 전 기존 마이그레이션 번호와 체크섬을 확인하십시오.

### 데이터 모델

| 객체 | 역할 |
| --- | --- |
| `rg.settings` | 정책 Revision |
| `rg.policy` | 프로파일별 기대 접근 정책 |
| `rg.rounds` | 검사 라운드 및 원본 결과 |
| `rg.results` | 경로별 판정 및 관측값 |
| `rg.events` | 장애 발생, 복구, 종료 이력 |
| `rg.audit` | 관리 작업 감사 이력 |

`api`의 조회 View는 `path_status`, `check_results`, `expected_policies`, `incidents`, `service_status`, `probe_status`, `verdict_summary`, `verdict_by_origin`, `service_stats`, `audit_log`입니다. `api.runtime_state`, `api.begin_change`, `api.mark_change`, `api.commit_round`는 Backend가 사용하는 RPC입니다. Revision이 변경되면 이전 라운드의 판정을 무효화하며 60초를 초과한 검사 데이터는 UNKNOWN으로 처리합니다. 결과 보관은 새 라운드 저장 시 24시간 이전 라운드와 경로 결과를 삭제하는 방식입니다. 사건 및 감사 이력은 별도로 유지합니다. 별도 정기 삭제나 장기 보관 정책은 구현 범위에 포함하지 않습니다.

### 접근 권한과 배포 계약

| 역할 | 권한 |
| --- | --- |
| `rg_authenticator` | PostgREST 전용 로그인, NOINHERIT |
| `rg_reader` | `api` View SELECT |
| `rg_writer` | 지정된 네 개 RPC EXECUTE |

내부 `rg` 테이블은 직접 노출하지 않습니다. RPC는 정의자 권한으로 실행하며 검색 경로를 고정합니다. JWT의 `role` 클레임으로 역할을 선택합니다. 실제 인증 값은 SQL에 포함하지 않습니다.

기존 GitOps PostgreSQL StatefulSet과 PVC를 유지합니다. 운영자는 마이그레이션 적용 이후 승인된 DB 관리 절차에서 `rg_authenticator`의 로그인 비밀번호를 등록하고 아래 설정을 반영하십시오. 기존 데이터베이스 이름과 서비스 포트를 유지하며 인증 값은 Git 외부에서 관리하십시오.

| 설정 | 요구 값 |
| --- | --- |
| `release-guard-postgrest` Secret의 `PGRST_DB_URI` | `rg_authenticator` 역할의 비밀번호와 일치하는 DB URI, 호스트 `release-guard-database` |
| `PGRST_DB_SCHEMAS` | `api` |
| `PGRST_JWT_SECRET` | Backend `RG_JWT_SECRET`과 동일한 `rg-v2-jwt-auth/secret` 값 |
| `PGRST_DB_ANON_ROLE` | 설정 제거, 익명 접근 미허용 |
| Backend `RG_POSTGREST_URL` | `http://release-guard-postgrest:3000` |

DB 마이그레이션, 로그인 역할 비밀번호 등록, PostgREST 설정 변경 및 재시작 순서를 조율하십시오. 기존 `public` 및 `web_anon` 구성은 새 계약과 호환되지 않습니다. 실제 팀 DB의 기존 역할과 데이터 상태를 확인하기 전에는 운영 마이그레이션을 적용하지 마십시오.

## 실행과 테스트

저장소 루트에서 팀 SQL 검사 스크립트를 실행하십시오.

```bash
bash scripts/checks/database.sh
```

Windows에서는 동일 버전의 SQLFluff를 이용해 직접 검사할 수 있습니다. 번호 검사 및 추적 파일 검사는 팀 스크립트와 CI에서 추가로 수행합니다.

```cmd
py -3.12 -m sqlfluff lint --dialect postgres database/migrations/0001_initial_schema.sql
```

임시 PostgreSQL 및 PostgREST 컨테이너를 이용한 검증은 저장소 루트에서 다음 명령으로 실행하십시오. Docker가 실행 중이어야 하며 실제 팀 DB에는 접속하지 않습니다.

```cmd
py -3.12 database/tests/test_local.py
```

## 현재 상태와 미구현

초기 마이그레이션과 기존 Backend용 데이터 계약을 제공합니다. 실제 팀 DB의 마이그레이션 상태, 로그인 비밀번호 등록, GitOps 설정 반영 및 ROSA 통합은 별도 검증 대상입니다. 1Gi PVC에 대한 장시간 부하 및 보관 용량 검증은 완료 기준에 포함하지 않습니다.

## 관련 결정

팀 [CI/CD 운영](../ops/cicd.md) 및 [Git 운영 규칙](../ops/git.md)을 따릅니다. 공통 데이터 명세와 배포 계약의 변경 사항은 공동 협의 대상입니다.
