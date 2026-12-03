# 팀 문서 안내

ReleaseGuard v2의 팀 공통 문서입니다. 팀 문서에는 사람용과 AI용 구분이 없습니다.

## 문서 위치

| 내용 | 위치 | 비고 |
|---|---|---|
| 프로젝트 목적, 범위, 일정 | [project/plan.md](project/plan.md) | 최신 계획서 요약 |
| 시스템 구조 | `architecture/` | 구조가 확정되면 추가 |
| 공통 명세(계약) | `spec/` | 컴포넌트 간 인터페이스의 원본. Testbed와 공유하는 명세 포함 |
| 컴포넌트별 문서 | `parts/` | 담당자가 직접 최신 상태로 유지 |
| Git 운영 규칙 | [ops/git.md](ops/git.md) | 브랜치, PR, 병합, Issue |
| 문서 규칙 | [ops/docs.md](ops/docs.md) | 작성 규칙, 파트 문서 틀 |
| CI/CD 운영 | [ops/cicd.md](ops/cicd.md) | 검사 구조, 판정, 배포 방침 |
| 설계 결정 기록 | `decisions/` | 결정과 핵심 근거 |
| 작업 기록 | `records/` | 장애와 테스트 기록 등 |

이 표는 안내용입니다. 모든 문서를 빠짐없이 나열하도록 검사하지 않습니다.

## 기록 책임

Issue, Issue 댓글, Commit, PR, PR 댓글, 파트 문서에 각각 무엇을 기록하는지는 [Git 운영 규칙](ops/git.md#기록별-역할)에 정리했습니다.
