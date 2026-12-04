# ReleaseGuard v2

OpenShift(ROSA) 클러스터에서 서비스 가용성과 네트워크 접근 정책을 블랙박스 방식으로 검증하는 플랫폼입니다.

## 주요 기능

- 4개 출발지(Internal, Tenant, Edge-Direct, Edge-Office)에서 14개 경로를 점검합니다. 내부 8개는 필수, 외부 6개는 확장 범위입니다.
- 점검 결과를 기대 접근 정책과 비교해 PASS, FAIL, UNKNOWN으로 판정합니다.
- 판정 결과를 저장하고 대시보드에 표시합니다. 장애 감지 목표는 45초 이내입니다.

## 저장소 구조

| 경로 | 내용 |
|---|---|
| `backend/` | 판정 Worker와 기대 접근 정책(`config/`) |
| `frontend/` | HTML, CSS, JavaScript 화면 |
| `database/` | PostgreSQL 스키마와 PostgREST 설정 |
| `monitoring/` | Gatus 설정과 Probe |
| `scripts/` | 검사와 CI 스크립트 |
| `team-docs/` | 팀 공통 문서 |
| `.github/` | Workflow, Issue·PR 템플릿 |

## 관련 문서

- [팀 문서 안내](team-docs/README.md)
- [프로젝트 계획 요약](team-docs/project/plan.md)
- [Git 운영 규칙](team-docs/ops/git.md)
- [문서 규칙](team-docs/ops/docs.md)
- [CI/CD 운영](team-docs/ops/cicd.md)
