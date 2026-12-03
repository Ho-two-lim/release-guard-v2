# CI/CD 운영

현재 구축된 범위와 계획을 구분해 적습니다. 계획 항목은 해당 기능 Issue에서 구축하며, 구축하면 이 문서를 갱신합니다.

## 현재 구축된 CI

작업 브랜치와 PR을 검사하는 `ci.yml`과 `develop` 병합 결과를 검사하는 `integration.yml`이 있습니다.

### 작업 브랜치와 PR(`ci.yml`)

| Job | 역할 |
|---|---|
| `meta` | `origin/develop` 대비 변경 파일로 검사 영역을 식별합니다(`scripts/changed-areas.sh`). |
| `checks` | 브랜치와 PR 제목 규칙, 변경 영역별 검사를 실행합니다(`scripts/run-checks.sh`). |
| `ci-gate` | 결과를 종합해 통과 여부를 판정합니다(`scripts/ci-gate.py`). |

실행 시점은 두 가지입니다.

| 이벤트 | 목적 |
|---|---|
| 작업 브랜치 Push | 경량 검사 |
| `develop` 대상 PR | 기능 검증 |

### develop 통합 CI(`integration.yml`)

- `develop`에 병합될 때마다 실행되며, 변경 영역과 관계없이 전체 영역과 `integration`을 검사합니다.
- 브랜치와 PR 이름 규칙 검사는 하지 않습니다.
- 통합 테스트는 이 Workflow에서만 실행합니다. `scripts/checks/integration.sh`가 없으면 SKIPPED입니다.
- 병합 후 `ci-gate`가 실패하면 원인을 확인하고 수정 PR로 복구합니다.

`main` 릴리스 검사와 Workflow는 아직 없으며 해당 Issue에서 추가합니다.

## 검사 영역

| 영역 | 해당 경로 | 현재 검사 |
|---|---|---|
| `backend` | `backend/` | 연결 구조만 있음 |
| `frontend` | `frontend/` | HTML, CSS, JavaScript 정적 검사와 단위 테스트 |
| `database` | `database/` | 연결 구조만 있음 |
| `monitoring` | `monitoring/` | 연결 구조만 있음 |
| `docs` | `team-docs/`, `README.md` | 문서 검사 |
| `ci` | `.github/`, `scripts/` | 스크립트 구문 검사 |
| `integration` | 전체 | 통합 CI에서만 실행, 통합 테스트 추가 전까지 SKIPPED |

`scripts/check.sh <영역>`을 로컬과 CI가 같이 사용합니다.

## 판정

| 상태 | 의미 | 게이트 |
|---|---|---|
| PASS | 검사 통과 | 통과 |
| FAIL | 검사 실패 | 실패 |
| UNVERIFIED | 코드가 있으나 검사가 구현되지 않아 검증하지 못함 | 실패 |
| SKIPPED | 검사할 코드가 없음(`.gitkeep`만 있음) | 통과 |

- UNVERIFIED와 SKIPPED는 검증 성공으로 세지 않습니다. 필수 검사가 실패했거나 검증하지 못했으면 작업은 완료가 아닙니다.
- 선행 Job이 성공하지 않으면 `ci-gate`는 실패합니다.

## Frontend 검사

`scripts/checks/frontend.sh`가 다음을 검사합니다. Python 3과 Node.js가 필요합니다.

| 대상 | 검사 |
|---|---|
| HTML | 태그 짝, doctype, `lang`, `charset`, `title`, 로컬 참조 대상 존재 |
| CSS | 주석과 중괄호 짝 |
| JavaScript | `node --check` 구문 검사(스크립트와 모듈 모두 허용) |
| 의존성 | `frontend/package.json`의 프레임워크 의존 금지(React, Vue, Angular, Svelte 등) |
| 단위 테스트 | `frontend/tests`의 `*.test.js`, `*.test.mjs`를 `node --test`로 실행 |

외부 리소스 참조는 주의로만 표시합니다.

## 컴포넌트 검사 추가 방법

컴포넌트의 첫 코드를 추가하는 Issue에서 `scripts/checks/<영역>.sh`를 함께 추가합니다.

- 종료 코드 0이면 PASS, 아니면 FAIL입니다.
- 필요한 도구(린터, 테스트 러너)는 그 Issue에서 프로젝트 단위로 추가하고, 워크플로의 설치 단계도 함께 추가합니다.
- 이 파일이 없는 상태에서 영역에 코드가 있으면 UNVERIFIED가 되어 `ci-gate`가 실패합니다.
- 컴포넌트의 이미지 빌드 Workflow도 해당 컴포넌트 Issue에서 추가합니다.

## 이름 규칙 검사

`scripts/check-naming.py`가 브랜치 이름과 PR 제목 형식, 두 type의 일치를 검사합니다. 규칙은 [git.md](git.md)를 따릅니다.

## 배포 방침(계획, 미구축)

| 항목 | 방침 |
|---|---|
| 배포 방식 | GitHub Actions의 이미지 빌드와 GHCR 업로드, Argo CD의 GitOps 저장소 Digest 기준 배포 |
| 이미지 | 이름 `release-guard-{component}`, 태그 커밋 SHA, 배포 지정 Digest |
| 설정 | 애플리케이션 고유 설정은 이미지에 포함합니다. 환경별 설정은 ConfigMap, 인증 정보는 Secret으로 이미지 밖에 둡니다. |
| 시크릿 | 값은 저장소에 두지 않고 클러스터에서 직접 생성 |
| GHCR | 비공개로 시작하고 ROSA의 Pull 가능 여부를 확인한 뒤 결정합니다. 소스나 내부 설정의 공개는 별도 협의 없이 하지 않습니다. |
| 보안 검사 | Trivy는 CI/CD 품질 검사이며 ReleaseGuard의 핵심 기능이 아님 |
| 릴리스 재실행 | 마지막 성공 릴리스 상태 기준으로 이미지 변경 누락 방지 |
| 롤백 | GitOps 저장소의 `git revert`, 스키마 변경은 앞으로만 진행 |
| Argo CD 동기화 실패 | 일부 리소스만 변경될 수 있어 복구 절차를 별도로 작성할 예정 |
| 클러스터 접근 | CI에는 ROSA 인증 정보를 두지 않습니다. 배포 후 ROSA 검증은 수동으로 합니다. |
| Testbed | 별도 저장소와 별도 CI/CD를 사용합니다. 공통 명세 원본은 `spec/`입니다. |
