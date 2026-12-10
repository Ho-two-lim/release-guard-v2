# CI/CD 운영

## 작업 브랜치와 PR 검사

| 실행 시점 | 검사 |
|---|---|
| 작업 브랜치 Push | 이름 규칙과 변경 영역의 경량 검사 |
| `develop` 대상 PR | 이름 규칙과 변경 영역의 기능 검사 |
| `develop` Push | 변경과 관계없이 전체 영역과 통합 검사 |
| `main` 대상 PR | 변경 영역 검사와 Release 드라이런 |
| `main` Push | 변경 이미지 빌드, GHCR 게시, Digest 검증, GitOps 갱신 |

`ci.yml`의 `meta` Job은 작업 브랜치에서 `origin/develop`, PR에서 대상 브랜치와 비교합니다. `checks` Job은 `scripts/run-checks.sh`를 호출하고 `ci-gate`가 결과를 판정합니다. 이름 검사 규칙은 [git.md](git.md)를 따르며, 통합 CI와 `main` 대상 PR에서는 이름 검사를 생략합니다. head가 `main`이고 대상이 `develop`인 역반영 PR은 브랜치 이름 검사만 생략하고 제목은 검사합니다(`scripts/check-naming.py --base`).

`pull_request`는 `opened`, `synchronize`, `reopened`, `edited`에서 실행됩니다. PR 제목이나 본문을 고치면 CI가 새 내용으로 다시 실행되며, 동시성 그룹이 앞선 실행을 취소합니다. 실행 중인 워크플로와 검사 스크립트는 PR과 대상 브랜치를 합친 병합 트리 기준이므로, 이들을 바꾼 PR의 효과는 그 PR 병합 뒤에 새로 실행되는 PR부터 적용됩니다. 병합 직후 곧바로 PR을 다시 열면 병합 트리가 갱신되기 전 기준으로 실행될 수 있습니다.

`release-check.yml`은 모든 main 대상 PR의 병합 트리에서 실제 컴포넌트 빌드를 검사합니다. `scripts/release/**` 또는 `.github/workflows/release*.yml`이 바뀐 PR에서는 fixture 빌드도 검사합니다. PR은 비공개 GitOps 기준에 접근할 수 없으므로 첫 릴리스와 같은 전체 검사 경로를 사용합니다. 빌드 결과는 러너에 로드하고 `push: false`를 사용합니다.

## 검사 영역

| 영역 | 해당 경로 | 검사 |
|---|---|---|
| `backend` | `backend/` | Ruff 린트·서식 검사, `compileall` 문법 검사, `unittest` 단위 테스트, Node 테스트(`tests/test_ui.js`, `tests/test_access_ui.js`) |
| `frontend` | `frontend/` | HTMLHint, Stylelint, ESLint, 프로젝트 정책, Node 단위 테스트 |
| `database` | `database/` | SQLFluff PostgreSQL 방언 |
| `monitoring` | `monitoring/` | yamllint |
| `docs` | `team-docs/`, `README.md` | 제목, 문서 링크·앵커, 코드 블록, 이미지 설명 검사 |
| `ci` | `.github/`, `scripts/`, 런타임 버전 파일 | ShellCheck, actionlint, Action SHA 정책, Hadolint, Release 감지 단위 테스트, GitOps 갱신 통합 검사 |
| `integration` | 전체 | 통합 CI에서 검사 스크립트가 추가되면 실행 |

| 상태 | 의미 | 게이트 |
|---|---|---|
| PASS | 검사 통과 | 통과 |
| FAIL | 검사 실패 | 실패 |
| UNVERIFIED | 코드가 있으나 검사 도구나 검사 항목이 준비되지 않음 | 실패 |
| SKIPPED | 검사 대상이 없음 | 통과 |

UNVERIFIED와 SKIPPED는 검증 성공 건수에서 제외합니다. 선행 Job이 실패하면 `ci-gate`도 실패합니다.

### 로컬 검사

```bash
scripts/changed-areas.sh origin/develop
for area in $(scripts/changed-areas.sh --all); do
  scripts/check.sh "$area"
done
python3 -I scripts/release/test-detect.py -v
python3 -I scripts/release/test-update-gitops.py
```

로컬과 CI에서 `scripts/check.sh <영역>`을 사용합니다. CI는 Python 3.12를 `.python-version`에서 읽고, Node.js 24를 `.node-version`에서 읽습니다. Frontend 검사 도구는 `scripts/lint/package-lock.json`을 기준으로 `npm ci`가 설치합니다.

### Frontend 검사 기준

| 대상 | 검사 기준 |
|---|---|
| HTML | 태그 짝, doctype, `lang`, `title`, 중복 `id`, 빈 `src` |
| CSS | `stylelint-config-recommended`의 구문 검사 |
| JavaScript | `eslint:recommended`의 구문 검사와 미사용 변수 경고 |
| 프로젝트 정책 | `<meta charset>`, 로컬 리소스 대상 존재, 프레임워크 의존 금지 |
| 단위 테스트 | `frontend/tests`의 `*.test.js`, `*.test.mjs`에 `node --test` 실행 |

외부 리소스 참조는 주의로 표시합니다. 검사 도구를 올릴 때는 `scripts/lint`에서 `npm install --save-exact <패키지>@<버전>`을 실행하고 lockfile을 함께 갱신합니다.

## Release 처리

1. `release.yml`이 GitOps `main`의 `deploy/rosa/release-state.yaml`에서 마지막 정상 반영 `sourceCommit`을 읽습니다. 기준이 비어 있거나 비교할 수 없으면 감지는 전체 컴포넌트를 대상으로 합니다.
2. 감지는 레지스트리로 변경을 분류합니다. `shared/**`는 모든 이미지에 영향을 주며, `team-docs/**`, 루트 `README.md` 또는 CI 파일만 바뀌면 설정 복사와 이미지 게시를 생략합니다. Dockerfile이 없는 이미지는 `SKIPPED(Dockerfile 없음)`을 기록합니다.
3. Buildx가 이미지별로 빌드하고 GHCR에 `sha-<소스 Commit 앞 12자리>` 태그를 게시합니다. 이미 해당 태그가 있으면 Digest를 재사용합니다. 빌드 시 소스 Commit을 OCI revision 라벨에 기록하고, 게시된 Digest를 다시 조회해 확인합니다.
4. 모든 이미지 검증이 성공하거나 설정 처리만 필요할 때 GitOps를 갱신합니다. 갱신 전에 GitOps의 소스 Commit이 대상의 조상인지 확인합니다. 순서가 역전된 실행은 로그에 이유를 남기고 종료합니다. 두 Commit이 서로의 조상이 아니거나 이력을 확인할 수 없으면 갱신이 실패합니다.
5. `kustomize edit set image`로 Digest를 지정하고 설정을 복사한 뒤 GitOps의 `scripts/validate.sh`를 실행합니다. 변경이 있을 때만 소스 Commit, 실행 URL, Digest를 담은 GitOps Commit을 게시합니다. 갱신 전에 원격 브랜치를 한 번 rebase하고 검증한 결과를 한 번 Push합니다.
6. Argo CD는 자동 동기화 활성화 후 GitOps `main`을 ROSA에 반영합니다. GitHub Actions에는 ROSA 접근 권한이 필요하지 않습니다. ConfigMap 이름의 해시가 바뀌면 해당 설정을 쓰는 Pod만 재시작됩니다.

GitOps 기준 SHA가 감지 이후에 바뀌면 실패한 Job만 다시 실행해도 같은 오류가 반복되므로 전체 Workflow를 다시 실행(Re-run all jobs)해야 합니다. Push 거절(`[rejected]`)은 GitOps의 기준 SHA가 그대로라면 갱신 Job만 다시 실행해도 복구됩니다.

`rebuild_all` 수동 실행은 main Push와 같은 `release-main` 그룹을 사용해 변경 감지부터 GitOps 갱신까지 직렬화합니다. fixture 모드는 `release-fixture` 그룹을 사용하고, GitOps 갱신은 `gitops-update` 그룹에서 직렬화합니다.
GitHub Actions 동시성 그룹은 실행 중인 작업 외에 대기 실행을 한 건 유지합니다. 새 실행이 대기하면 이전 대기 실행이 취소될 수 있으므로, 대기 중인 `rebuild_all`이 이후 Push 실행에 취소되면 실행 목록에서 확인하고 같은 입력으로 다시 실행합니다.
취소된 실행은 GitOps의 `sourceCommit`을 전진시키지 않으므로 다음 실행은 마지막으로 반영된 SHA부터 비교해 취소된 릴리스의 변경도 포함합니다.

## Fixture 검증

`main`의 수동 실행에서 `fixture: true`를 선택하면 `scripts/release/fixtures/`의 컨텍스트를 사용합니다. GHCR 패키지는 `<image>-fixture`, 태그는 `fixture-sha-<12자리>`이며, 컨테이너를 임의 UID와 그룹 0으로 실행해 frontend의 `/`와 backend의 `/healthz`를 확인합니다. GitOps 상태에는 `fixture: true`가 기록됩니다. Fixture 갱신은 GitOps `main`에서 처음 분기하는 `release-fixture` 브랜치에 게시합니다. 이 브랜치의 Kustomize `newName`에도 전용 패키지를 지정하고 `scripts/validate.sh --strict --allow-fixture`로 검증합니다. ROSA `team4`의 Argo CD Application은 현재 `main`을 추적하며(2026-12-08 조회) 수동 Sync로 운영합니다. `main`에는 Backend 자리표시자 Digest가 남아 있어 `--strict`를 통과하지 못하고 Backend Deployment가 OutOfSync입니다. Backend는 `Recreate` 전략이므로 이 상태에서 Application 전체를 Sync하지 않고 이미지가 준비된 컴포넌트만 선택 Sync하며, 모든 컴포넌트의 실제 Digest가 준비된 뒤 Auto Sync를 검토합니다.

### 컴포넌트 확장

`scripts/release/components.json`에 항목을 추가하고 `scripts/checks/<영역>.sh`를 연결합니다. 영역 이름은 최상위 디렉터리 이름을 사용합니다. 검사 스크립트 종료 코드 0은 PASS, 3은 UNVERIFIED, 4는 SKIPPED입니다. 다른 비정상 종료는 FAIL입니다.

- 이미지 항목은 변경 경로 `paths`, `dockerfile`, `context`, GHCR `image`, GitOps Kustomize의 `gitops_image_name`을 지정합니다. 컨텍스트의 `scripts/release/smoke.sh`를 제공하면 이미지 참조를 인수로 받아 컨테이너 실행과 헬스 응답을 검사합니다.
- 설정 항목은 `paths`와 소스 경로에서 파일 이름으로의 `files` 매핑을 지정합니다. 대상은 GitOps `components/<name>/config/`입니다. `database/migrations/NNNN_이름.sql`은 `components/database/config/`에 같은 이름으로 복사하고 ConfigMap에 포함합니다. 번호는 `0001`부터 연속으로 부여하며 GitOps에서 순서대로 각 파일을 한 번만 적용합니다. `monitoring/config.yaml`은 `components/monitoring/config/config.yaml`로 복사합니다. 설정 원본이 없으면 GitOps의 기존 파일을 유지합니다.
- `shared/`가 있으면 일반 이미지 빌드에 명명된 컨텍스트로 전달하며, Dockerfile에서 `COPY --from=shared <원본> <대상>`으로 사용합니다.
- 검사 대상이 생기면 이미지 빌드와 통합 CI에 레지스트리 항목이 자동으로 반영됩니다.

## 버전과 인증

| 구성 | 고정 기준과 확인 상태 |
|---|---|
| PostgreSQL 16, PostgREST | ROSA에서 동작한 기존 구성의 Digest를 채택했습니다. PostgREST는 Digest 기준, Tag 미확인 상태입니다. |
| Gatus v5.25.0 | 확정 명세에서 지정한 기존 이미지 Digest를 사용합니다. 이번 작업에서는 원격 조회를 실행하지 않았습니다. |
| Frontend와 Backend fixture | 명세의 nginx-unprivileged 1.27-alpine과 UBI9 Python 3.12 Digest를 사용합니다. 로컬 Docker 빌드 후 임의 UID로 실행한 스모크 검사에서 frontend와 backend가 각각 5회 연속 통과했습니다. |
| Kustomize v5.8.3, kubeconform v0.8.0 | GitOps 검증과 일치하는 명세 버전입니다. GitOps의 SHA256 검증 설치 스크립트를 재사용합니다. |
| GitHub Actions | 확정 명세의 전체 Commit SHA를 사용하고 버전 계열을 주석에 기록합니다. |

`GITOPS_PUSH_TOKEN`에는 `release-guard-gitops` 저장소의 Contents 쓰기 전용 fine-grained PAT를 사용합니다. GHCR은 비공개로 운영하며 쓰기 권한은 Release 빌드 Job의 `GITHUB_TOKEN`에 부여합니다. ROSA에서 비공개 GHCR 이미지를 Pull하는 인증은 별도로 관리합니다.

ShellCheck 0.10.0, actionlint, Hadolint, Ruff는 고정 SHA256으로 다운로드 파일을 검증합니다. ShellCheck는 러너 기본 0.9.0 대신 로컬과 동일한 0.10.0을 사용합니다. ShellCheck 릴리스 압축의 바이너리 해시는 공식 컨테이너 이미지의 바이너리와 대조했습니다. CI에서 ShellCheck 진단은 직접 검사와 actionlint 연동 검사 모두 경고 이상을 실패로 판정합니다.

Kustomize 버전과 체크섬은 v2와 GitOps에 고정되어 있으므로 버전 갱신 시 두 저장소를 함께 수정합니다.

## GitOps 롤백

GitOps 롤백은 `git revert`로 해당 릴리스의 이미지 Digest와 같은 릴리스에 포함된 설정 변경을 되돌리고 `release-state.yaml`의 `sourceCommit`을 되돌린 릴리스의 값으로 유지합니다. 다음 Release가 해당 소스 Commit 이후의 변경만 비교하므로 무관한 컴포넌트 릴리스에서 되돌린 이미지가 다시 배포되지 않습니다. 영구 해결은 v2 소스 변경을 되돌리는 PR로 반영합니다. 실행 절차는 [GitOps 롤백 문서](https://github.com/Ho-two-lim/release-guard-gitops/blob/main/docs/rollback.md)를 따릅니다.
롤백으로 되돌아간 정상 컴포넌트를 다시 반영하려면 배포할 소스를 확인한 뒤 Release를 `rebuild_all: true`로 수동 실행합니다.

## 구축 범위와 현장 검증

Fixture 이미지 기준으로 Release, GHCR, GitOps 갱신, ROSA `team4`의 Argo CD 수동 동기화까지 검증했습니다. 실제 서비스 이미지는 2026-12-07 `main` Release(실행 `47721495145`)에서 Frontend만 GHCR에 게시하고 GitOps `main`에 Digest를 반영했습니다. 이 Push로 Release의 GitOps `main` 직접 반영이 확인됐습니다. Backend는 Dockerfile이 없어 자리표시자 Digest가 남아 있고, 이 Frontend Digest는 같은 날 ROSA `team4`에 Sync되어 Pod 2개가 Ready이고 Route가 HTTP 200으로 응답합니다. 무중단 동작은 확인하지 못했습니다(**UNVERIFIED**). 이 저장소에는 소스 CI, Release 드라이런, GHCR·GitOps 갱신 절차와 검증용 fixture가 있습니다. GitOps 매니페스트는 `release-guard-gitops`에 있고, ROSA의 GHCR Pull 인증과 Argo CD 등록은 `team4`에 완료했습니다. Backend 이미지의 반영과 실제 이미지 기준 무중단 배포 재검증은 서비스 코드가 준비된 뒤의 작업입니다. `main`은 기본 `scripts/validate.sh`로 자리표시자 Digest를 허용하고 `fixture: true`는 거부하므로, 이미지가 준비된 컴포넌트부터 부분 반영할 수 있습니다. `main`에서 Auto Sync를 켜기 전에 `scripts/validate.sh --strict`를 통과해야 합니다.

GitOps 갱신 통합 테스트는 `validate.sh`를 스텁으로 두고 롤백 절차를 임시 Git 원격에서 재현합니다. 실제 GitOps 저장소와의 계약은 **UNVERIFIED**이며 Orchestrator가 수동으로 확인합니다.
