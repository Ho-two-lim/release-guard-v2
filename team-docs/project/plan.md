# 프로젝트 계획 요약

12월 2일 개정 계획서의 요약입니다. 계획서 원본과 내용이 다르면 원본이 우선하며, 이후 확정한 결정은 `ops/`와 `decisions/`에 기록합니다.

## 목적

OpenShift(ROSA) 클러스터에서 서비스 가용성과 네트워크 접근 정책을 블랙박스 방식으로 검증합니다.

## 검증 범위

| 항목 | 내용 |
|---|---|
| 확인 출발지 | Internal, Tenant, Edge-Direct, Edge-Office 4곳 |
| 검증 경로 | 14개. 내부 8개는 필수, 외부 6개는 확장 |
| 판정 | PASS, FAIL, UNKNOWN |
| 차단 정책 PASS 조건 | Probe 최신성 90초 이내, 기준 경로 성공, 같은 대상에 대한 내부 Probe 성공, DNS 성공 |
| 성능 목표 | 장애 감지 45초 이내 |

## 기술 스택

| 영역 | 기술 |
|---|---|
| 모니터링 | Gatus(10초 주기) |
| 판정 | Python 3.12 Worker |
| 데이터 | PostgreSQL 16, PostgREST |
| 화면 | HTML, CSS, JavaScript(프레임워크 없음), nginx |
| 배포 | GitHub Actions CI, Argo CD GitOps, GHCR 이미지 |
| 외부 경로 | EC2 tinyproxy(Terraform, 확장) |

## 일정

| 구간 | 기간 | 내용 |
|---|---|---|
| Sprint 2 | 12월 4일까지 | 공통 설계와 계약 확정 |
| Sprint 3 | 12월 4일부터 18일까지 | 병렬 개발, 통합, 확장, 검증과 발표 |

## 저장소 구성

| 저장소 | 상태 | 역할 |
|---|---|---|
| `release-guard-v2` | 사용 중 | 플랫폼 소스, 팀 문서, 공통 명세 |
| `release-guard-testbed` | 별도 세션에서 설계 | 검증 대상 환경과 시나리오 |
| `release-guard-gitops` | 추후 생성 | 배포 매니페스트, 이미지 Digest, Argo CD 설정 |

Testbed 없이도 Mock 데이터와 Fixture로 플랫폼을 개발할 수 있어야 합니다.
