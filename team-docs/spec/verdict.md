# 접근 정책 및 판정 계약

접근 판정은 L3/L4 연결 관측과 기대 정책의 일치 여부입니다. HTTP 서비스 상태와 분리하며 증거가 불충분하면 UNKNOWN으로 처리합니다. 본 문서는 V2.1.1 구현 기준의 통합 제안입니다.

## 초기 접근 정책

| 프로파일 | 초기 허용 업무 대상 |
|---|---|
| public | public-web |
| partner | public-web, partner-api |
| internal | public-web, document-service, customer-api |
| privileged | public-web, document-service, customer-api, customer-db |
| development | public-web, test-api |
| monitoring | 전체 6개 대상 |

customer-db는 TCP 5432, 나머지 업무 대상과 Control은 TCP 8080입니다. 모든 관리 앱은 DNS와 Control을 공통 허용합니다. Control은 경로 집계에서 제외합니다. 초기 6개 앱은 36개 경로이며 앱당 6개 경로가 추가됩니다. 실제 기대 정책은 DB에서 조회합니다.

## 판정 조건

| 기대 | 대상 TCP | 추가 증거 | 판정 |
|---|---|---|---|
| ALLOW | 성공 | 불필요 | PASS |
| DENY | 성공 | 불필요 | FAIL |
| ALLOW | 실패 | DNS 성공, Control 정상, Reference 전후 대상 TCP 성공 | FAIL |
| DENY | 실패 | DNS 성공, Control 정상, Reference 전후 대상 TCP 성공 | PASS |
| 공통 | 미관측 또는 실패 | 증거 불충분 | UNKNOWN |

Control 정상은 TCP 성공, HTTP 200 및 응답 identity 일치입니다. Reference는 monitoring 프로파일의 예약 앱이며 전체 업무 대상에 접근하도록 구성합니다. TCP 성공은 HTTP 403 또는 500이어도 접근 성공입니다. TCP 실패가 NetworkPolicy에 의해 발생했다고 단정하지 않습니다.

## 검사 라운드와 신선도

Reference 선검사, 앱 병렬 검사, Reference 후검사 순서입니다. 관리 앱의 Pod UID/IP, Deployment generation, 프로파일 정책 선언 및 Revision 변경을 검사하여 불일치 라운드를 폐기합니다. 정상 반복은 라운드 종료 후 5초 대기하며 고정 5초 검사 주기를 보장하지 않습니다.

라운드 또는 개별 관측이 60초를 초과하거나 설정이 변경되면 최신 판정을 UNKNOWN으로 마스킹합니다. 준비 중인 앱의 Probe 미응답은 최대 90초 동안 ROLLOUT_PENDING으로 처리하며 0 replicas는 장애로 구분합니다. 대상 Endpoint 변경의 완전한 동기화는 보장하지 않습니다.

## 서비스와 사건

서비스 UP은 Reference 전후 정상, DOWN은 양쪽 모두 비정상이며 Control 및 DNS와 TCP 관측 조건이 충족된 경우입니다. 그 외는 UNKNOWN입니다. HTTP 정상은 200 및 identity 일치, DB 정상은 TCP 성공입니다.

사건 종류는 `UNAUTHORIZED_ACCESS`, `EXPECTED_ACCESS_FAILED`, `PROBE_DOWN`, `SERVICE_DOWN`입니다. FAIL은 OPEN 사건을 생성하거나 유지합니다. 연속 PASS 두 번이면 RECOVERED로 종료하며 UNKNOWN은 복구 연속 횟수를 초기화합니다. 기대 변경 또는 앱 제거 등은 CLOSED로 구분합니다. SERVICE_DOWN 및 PROBE_DOWN은 관측된 장애 유형이며 근본 원인을 확정하지 않습니다.
