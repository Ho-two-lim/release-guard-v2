# ReleaseGuard v2

OpenShift(ROSA) 클러스터에서 서비스 가용성과 네트워크 접근 정책을 블랙박스 방식으로 검증하는 플랫폼입니다.

## 디렉터리 구조

| 경로 | 내용 |
|---|---|
| `backend/` | 판정 Worker와 기대 접근 정책(`config/`) |
| `frontend/` | HTML, CSS, JavaScript 화면 |
| `database/` | PostgreSQL 스키마와 PostgREST 설정 |
| `monitoring/` | Gatus 설정과 Probe |
| `scripts/` | 검사와 CI 스크립트 |
| `team-docs/` | 팀 공통 문서([안내](team-docs/README.md)) |
| `.github/` | Workflow, Issue Form, PR 템플릿 |

각 컴포넌트의 실행 파일과 설정 파일은 해당 기능 Issue에서 추가합니다.

## 개발 시작

1. 담당 Issue와 작업 브랜치(`<type>/<Issue 번호>-<kebab>`)를 확인합니다.
2. 브랜치를 가져와 작업합니다.

   ```bash
   git fetch origin
   git switch <브랜치 이름>
   ```

3. 커밋과 Push를 반복합니다. Push마다 CI가 실행됩니다.
4. PR을 `develop`으로 만듭니다. 제목은 `<type>(<scope>): <한국어 명사구>` 형식입니다.
5. 병합은 관리자가 합니다.

자세한 규칙은 [Git 운영 규칙](team-docs/ops/git.md), [문서 규칙](team-docs/ops/docs.md), [CI/CD 운영](team-docs/ops/cicd.md)을 따릅니다.

## 로컬 검사

CI와 같은 스크립트를 로컬에서 실행할 수 있습니다. Python 3와 Bash가 필요하며, Frontend 검사에는 Node.js도 필요합니다.

```bash
scripts/changed-areas.sh origin/develop   # 변경된 검사 영역
scripts/check.sh docs                     # 영역별 검사(frontend, backend 등)
scripts/check-naming.py --branch <브랜치> --title "<PR 제목>"
```
