# ReleaseGuard V2 구조와 설계 근거

## 문제 정의
여러 업무 앱을 공유 OpenShift 환경에 배포할 때 과도한 권한 또는 잘못된 정책이 배포될 수 있다. 개발자는 표준 프로파일을 선택하고, 관리자는 접근 정책을 중앙에서 관리하며, 실제 연결 결과를 지속적으로 검증한다. 본 시스템은 사람의 HTTP 인증이나 데이터 열람 권한을 집행하지 않고 Pod의 L3/L4 연결을 관리한다.

## 전체 구조

```text
[관리자/개발자 UI] --X-RG-Token--> [Manager HTTP API :8080]
                                      | Kubernetes REST API (SA/RBAC)
                                      +--> Deployment / Service / Egress NetworkPolicy
                                      |
                                      +--> [Worker] -- GET /check + probe token --> [앱 Pod]
                                      |                                      ├ application :8080
                                      |                                      └ probe :9090
                                      |                                           |
                                      |                                      DNS -> TCP -> HTTP
                                      |                                           |
                                      |                                      [업무 Service/Pod 6개]
                                      |                                      [Control 서비스]
                                      |
                                      +--> PostgREST :3000 -- PostgreSQL :5432 / PVC 2Gi
                                             writer JWT -> RPC
                                             reader JWT -> 조회 View
```

Manager는 사용자 요청을 Kubernetes API로 전달한다. Worker는 같은 프로세스의 별도 스레드로 동작한다. 앱과 Probe 컨테이너는 동일 Pod 네트워크를 공유한다. Manager는 Pod IP의 9090 포트에서 결과를 수집한다. 앱의 Egress는 Label 선택 조건으로 제한된다. Probe 요청에 대한 응답 트래픽은 기존 연결에 대한 반환 트래픽이다. Pod 자체에는 Kubernetes API 토큰을 마운트하지 않는다. DNS와 Control 서비스 접근은 공통 허용 경로이다. 기존 Sandbox Ingress는 유지한다. 외부 사용자 출발지 IP의 의미를 모사하지 않는다.

## 프로파일
`public`, `partner`, `internal`, `privileged`, `development`, `monitoring` 6개. Monitoring은 예약 프로파일, 기준 검사 전용. 일반 배포는 5개 중 선택한다. 6개의 검사 대상: 공개 웹, 협력 API, 문서, 고객 API, 실제 테스트 PostgreSQL, 테스트 API. Customer DB 포트 5432, 나머지 8080. Control 8080은 36개 업무 경로에서 제외한다. 최초 6개 앱 × 6대상=36, 일반 앱 1개 추가 시 42.

## 정책 관리
- 기대 정책의 원본은 이번 V2에서 PostgreSQL의 `rg.policy`다. 초기값은 `schema.sql`; Git에서 실시간 기대 정책을 읽는 기존 계획을 변경했다. 런타임 API로 변경하고 `rg.audit`에 기록한다.
- 실제 정책은 Kubernetes의 `rg-v2-profile-*` NetworkPolicy. Default-deny Egress로 허용되지 않는 관리 앱을 제한한다.
- 정식 변경은 실제 정책과 기대 정책 모두 갱신. 오류 주입/복구는 실제 정책만 변경한다. DB와 Kubernetes를 원자적으로 변경할 수 없으므로 실패 시 실제/기대 상태를 점검한다.
- 여러 NetworkPolicy의 허용 규칙은 합집합이다. 선언 명세 비교는 개별 프로파일 정책 비교이지 전체 유효 권한 증명이 아니다. 최종 판정은 실제 연결 관측값 기반.
- 권한 변경은 Deployment metadata와 Pod template label을 함께 patch, 새 Pod rollout. 단일 준비 완료 Pod만 채택. 정식 프로파일 변경 및 앱 제거로 종료된 사건은 복구로 표시하지 않는다.

## 검사/판정
Worker는 기준 Probe 선검사 -> 전체 앱 병렬 검사 -> 기준 Probe 재검사. 각 관측에는 시각을 기록하고 DNS 해석, TCP 연결, HTTP 응답 및 서비스 식별자 검사를 구분한다. 라운드 UUID로 묶는다. 검사 도중 관리 변경, 프로파일 정책 리소스 버전 변화, 앱 Pod 변경이 감지되면 이전 라운드를 폐기한다. 대상 서비스 중간 상태는 완전히 동기화할 수 없다. 기준 선/후 검사는 이 한계를 줄인다. 주기: 한 라운드 완료 후 5초 대기, 라운드 자체에는 시간이 걸림. 조회 시 신선도 60초.

| 기대 | TCP 연결 | 기준 | 판정 |
|---|---|---|---|
| ALLOW | 성공 | 무관 | PASS |
| DENY | 성공 | 무관 | FAIL |
| ALLOW | 실패 | DNS, Control, 기준 대상 연결 정상 | FAIL |
| DENY | 실패 | DNS, Control, 기준 대상 연결 정상 | PASS |
| 공통 | 결과 없음/불충분 | - | UNKNOWN |

HTTP 403/500도 TCP 연결 성공이다. 서비스 health는 기준 Probe의 HTTP 200+식별자, DB는 TCP 연결 여부로 계산한다. 서비스 장애 시 차단 판정은 UNKNOWN일 수 있다. `SERVICE_DOWN`은 기준 검사 출발지에서 반복 실패가 관측됐다는 뜻이지 근본 원인 단정이 아니다. `PROBE_DOWN`은 수집 불가(앱 중단/rollout 포함)다.

## 저장소와 API
`rg.settings` revision, `rg.policy` 기대 정책, `rg.rounds` 라운드 스냅샷, `rg.results` 경로별 원본/판정, `rg.events` 사건, `rg.audit` 관리 변경. PostgREST의 `api.commit_round`는 revision 확인, 결과 기록, 사건 상태 변경을 하나의 PostgreSQL 트랜잭션으로 실행한다. 동일 UUID 중복 방지. 검사 원본 24h 보관, 사건/감사 이력 보존. FAIL에서 사건 OPEN, 연속 PASS 2회에서 RECOVERED, UNKNOWN은 복구 아님. 최신 결과 View는 revision과 시간에 따라 UNKNOWN으로 변경. Reader role은 View SELECT만, Writer role은 정해진 RPC EXECUTE만. 앱 UI 요청은 Manager가 인증하고 reader JWT로 PostgREST 조회를 대리한다. DB credentials는 Manager에 넣지 않는다. Manager에는 JWT 서명 비밀이 있어 관리 권한을 갖는 신뢰 컴포넌트다.

## 발표의 가치와 제한
앱 배포 표준화, YAML 수작업 감소, 프로파일 전체의 권한 회수, 실제 경로 위반 탐지와 복구 확인. 별도의 EC2/NAT/LB 외부 경로를 제거한 이유는 현재 인프라의 출발지 IP 처리 검증/제어 제약이다. 실제 사용자 업무 앱은 fixture이고 권한 설정은 데모 관리자만 수행한다. Namespace 내부 Label 기반 통제는 악의적인 개발자 계정까지 격리하지 못한다. 운영 적용에는 Namespace RBAC/Admission, 정식 사용자 인증/승인, NetworkPolicy 관리 범위 강화, 이미지 서명/검증 등이 필요하다.

## V2.1 안정화 변경
`store.begin_change` → `Mutation.write` → `mark_change` 순으로 실행한다. 첫 쓰기 전 기존 DB revision을 조건부 증가시켜 수집 중인 라운드를 폐기하고 조회를 무효화한다. 쓰기 응답 유실/DB 기록 실패 시 무조건 되돌리지 않고 실제 선언과 기대 정책을 재조회하여 경고한다. 단일 Manager/신뢰 앱 전제는 그대로다. Pod UID/IP/Deployment generation을 비교하며 대상 Endpoint 및 외부 정책의 전수 비교는 하지 않는다. 배포·권한 변경 후 최대 90초 준비 상태는 UNKNOWN으로 유지하고 신규 PROBE_DOWN 생성은 유예한다. 0 replicas는 장애로 처리한다. 전체 OPEN 수를 DB에서 조회하고 24시간 통계를 조회 시각으로 제한한다. 자세한 배포 범위 및 검증 수준은 README.md와 docs/HANDOFF.md를 참조한다.

## V2.1.1 Manager 실행 모드
Manager의 브라우저-facing API 인증 정책만 변경했다. `RG_AUTH_MODE=demo`(기본)는 동일한 관리/조회 API를 토큰 없이 이용한다. `admin`은 원래 V2.1과 동일하게 토큰을 검증한다. HTML은 서버 모드를 반영한다. 앱의 Egress 프로파일, Worker의 자동 검사, Probe token, PostgREST JWT, SA/RBAC는 모두 동일하다. 관리자 모드를 UI에서 해제할 수 없으며 모드 전환에는 Deployment 설정 변경 및 Manager 재시작이 필요하다. 인증이 없는 데모는 접근이 제한된 교육용 환경 전용이다.
