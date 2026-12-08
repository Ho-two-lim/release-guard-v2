# 시스템 아키텍처

본 문서는 V2.1.1 기반 통합 제안입니다. Backend PR #52 및 Database PR #53의 계약과 기존 Frontend 문서를 기준으로 하며 팀 배포 완료 또는 공동 승인 상태를 의미하지 않습니다.

## 구성과 데이터 흐름

```text
Browser -> Frontend nginx :8080 -> Manager :8080
                                      |-- Kubernetes API
                                      |-- Worker (동일 프로세스의 thread)
                                      |      |-- Probe :9090 -> DNS/TCP/HTTP -> 업무 서비스
                                      |-- PostgREST :3000 -> PostgreSQL :5432
```

| 구성 요소 | 책임 |
|---|---|
| Frontend | 상태 표시, 관리 요청, 인증 헤더 전달 |
| Manager | 관리 API, 입력 검증, 인증, Kubernetes 변경, 조회 중계 |
| Worker | 검사 라운드, 판정, 정합성 확인 및 결과 저장 |
| Probe | 관리 앱과 동일 Pod 네트워크에서 연결 관측 |
| PostgreSQL | 기대 정책, Revision, 검사 결과, 사건 및 감사 이력 |
| PostgREST | 역할별 View 조회 및 RPC 실행 |
| CI/CD 및 GitOps | 이미지 빌드, 릴리스, 플랫폼 배포 |

## 접근 모델

관리 앱은 application 컨테이너와 probe sidecar로 구성합니다. 동일 Pod의 네트워크 공간을 사용하므로 앱의 네트워크 권한을 기준으로 검사합니다. 실제 애플리케이션의 사용자 인증이나 모든 통신을 재현하는 것은 아닙니다.

기대 정책은 DB, 선언 정책은 Kubernetes NetworkPolicy, 관측 결과는 Probe에서 취득합니다. 세 정보는 서로 대체하지 않습니다. 정책 변경은 기대와 선언을 변경하고 오류 주입은 선언만 변경합니다.

## 공통 인터페이스

- [HTTP API](../spec/api.md)
- [데이터 계약](../spec/data.md)
- [판정 및 접근 정책](../spec/verdict.md)
- [배포 연동 계약](../spec/deployment.md)
- [검사 구조 변경 제안](../decisions/probe-architecture.md)
