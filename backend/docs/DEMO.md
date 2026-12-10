# 발표용 실제 검증 시나리오 (V2 실행 후 기록)

초기 설치 성공, 모든 Pod Ready, 스키마 Job Complete를 먼저 확인. 아래 수치는 기대 결과이며 V2 실측 결과는 별도로 기입한다. 단독 시나리오별 기본 정책을 복구한 다음 실행. 초기 여섯 앱 + debug-service가 정상인 경우 42개 경로.

| ID | 업무 상황 | UI 조작 | 기대 결과 |
|---|---|---|---|
| S0 | 정상 운영 | 기본 상태 | 36 PASS / 0 FAIL / 0 UNKNOWN |
| S1 | 신규 개발 앱 배포 | debug-service, demo-python, development, 실제 배포 | Deployment 생성, Pod 2/2, 42 PASS |
| S2 | 개발 앱의 운영 DB 노출 | development / customer-db / 금지 경로 열기 | 두 개발 앱 DENY/FAIL, 40 PASS, 2 FAIL |
| S3 | 정책 복구 | development / 복구 | 42 PASS, 2회 연속 PASS 뒤 RECOVERED |
| S4 | 정식 권한 부여 및 회수 | development customer-db 체크 후 적용, 이후 체크 해제 적용 | 기대와 실제 모두 바뀌므로 PASS 유지 |
| S5 | 협력사 과도한 권한 | partner / document-service / 금지 경로 열기 | partner-demo DENY/FAIL, 복구 후 PASS |
| S6 | 공개 앱 내부 접근 | public / customer-api / 금지 경로 열기 | public-demo DENY/FAIL |
| S7 | 과도한 차단 | privileged / customer-db / 허용 경로 막기 | privileged-demo ALLOW/FAIL |
| S8 | 기존 앱 업무 역할 변경 | debug-service의 프로파일 privileged로 변경 | 새 Pod rollout, DB ALLOW/PASS, 테스트 API DENY/PASS |
| S9 | 서비스 장애 | customer-api / target-down | 서비스 DOWN(기준 조건 정상 시), 대상 연결 실패 경로 UNKNOWN |
| S10 | 서비스 복구 | customer-api / target-up | UP, 정상 정책 판정 재개, 이력 복구 |
| S11 | HTTP 500 | customer-api / http-500 | 연결 성공 경로의 정책 PASS, 서비스 DOWN |
| S12 | HTTP 403과 비인가 연결 | customer-api / http-403, public의 금지 경로 열기 | Public은 TCP 연결 성공으로 DENY/FAIL, HTTP 403과 네트워크 차단 구별 |
| S13 | 앱/Probe 중단 | debug-service / app-down | 6개 경로 UNKNOWN, PROBE_DOWN 이력 |
| S14 | 앱/Probe 복구 | debug-service / app-up | 6개 경로 정상 검사, 2회 연속 정상 후 복구 |
| S15 | 앱 제거 | debug-service 삭제 | 실제 Deployment/Service 삭제, 36개 경로, 남은 사건은 APP_REMOVED 종료 |

HTTP 오류 복구: http-normal. 정책 오류 복구: 해당 프로파일 복구. 업무 서비스와 앱을 중단한 경우 up 동작으로 돌린다. S8의 debug-service를 development로 되돌리거나 삭제한다. 정상적인 정책 변경을 위해 의도한 기대값을 변경한 경우 S4처럼 해제까지 수행. 각 시나리오의 실제 `oc get` 결과, 상세 셀(DNS/TCP/HTTP), incident timestamps를 기록한다. 시연은 한 경로의 오류 주입이 이전 주입을 덮어쓰는 방식이다.

## 발표 시 증거
`YOUR_NAMESPACE`를 실제 합의된 Namespace로 교체한다.
```cmd
oc get pods -n YOUR_NAMESPACE -l app.kubernetes.io/part-of=releaseguard-v2
oc get deployment rg-v2-app-debug-service -n YOUR_NAMESPACE
oc get pods -n YOUR_NAMESPACE -l rg-app=debug-service,app.kubernetes.io/part-of=releaseguard-v2 --show-labels
oc get networkpolicy rg-v2-profile-development -n YOUR_NAMESPACE -o yaml
oc get pvc rg-v2-data -n YOUR_NAMESPACE
oc get job rg-v2-schema -n YOUR_NAMESPACE
```
검사 기준 시간: 정책 적용 성공 시점과 최초 FAIL 라운드 시각의 차이, 복구 시각은 연속 PASS 2회에 따른 사건 종결 시각. 탐지율은 시연한 주입 사례에서만 산정. 화면 캡처와 결과 로그로 주장 검증. PoC에서 확인한 36→42→40/2→42 결과와 V2 실측은 분리한다.
