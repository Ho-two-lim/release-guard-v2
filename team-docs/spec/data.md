# 데이터 계약

PostgreSQL 16 및 PostgREST의 V2.1.1 데이터 인터페이스 제안입니다. 초기 마이그레이션의 생성 스냅샷과 Backend 호출 코드를 기준으로 하며 최종 SQL 포맷 변경본 및 실제 데이터 연동은 추가 대조 대상입니다.

## 저장 모델

| 내부 객체 | 책임 |
|---|---|
| `rg.settings` | 현재 Revision |
| `rg.policy` | 프로파일별 기대 허용 대상 |
| `rg.rounds` | 라운드 UUID, 시각, Revision, 전체 payload |
| `rg.results` | 라운드별 경로 관측 및 판정 |
| `rg.events` | 사건 및 복구 상태 |
| `rg.audit` | 관리 요청 이력 |

## 조회 인터페이스

Manager의 `GET /api/<view>`는 아래 View만 중계합니다. PostgREST 필터, order, limit를 지원하며 요청당 최대 500행입니다.

| View | 의미 |
|---|---|
| `path_status` | 최신 경로 판정, stale 및 Revision 마스킹 |
| `check_results` | 과거 경로 판정과 원본 관측 |
| `expected_policies` | 기대 정책 |
| `incidents` | 사건 상태 및 시각 |
| `service_status` | 최신 서비스 가용성 |
| `probe_status` | 최신 Probe 상태 |
| `verdict_summary` | 판정 집계 |
| `verdict_by_origin` | 출발 앱별 판정 집계 |
| `service_stats` | 최근 24시간 서비스 통계 |
| `audit_log` | 관리 요청 이력 |

`path_status`의 주요 필드는 `origin`, `app`, `profile`, `target`, `expected`, `verdict`, `basis`, `observed`, `judged_at`, `round_id`입니다. `origin`은 앱 이름의 별칭입니다. `check_results`는 원본 이력이며 현재 상태를 보장하지 않습니다. `incidents`는 `opened_at`, `recovered_at`, `closed_at`, `closed_reason`, `recovery_streak`, `state`를 제공합니다.

## 변경 인터페이스

| RPC | 인자 | 의미 |
|---|---|---|
| `runtime_state` | 없음 | 현재 Revision, 정책, snapshot 및 이력 |
| `begin_change` | `p_revision` | 조건부 Revision 증가, 불일치 시 null |
| `mark_change` | `p_action`, `p_detail`, `p_profile`, `p_allowed`, `p_app`, `p_close_reason` | 변경 기록, 기대 정책 및 사건 갱신, Revision 증가 |
| `commit_round` | `p_payload`, `p_revision` | 일치하는 Revision의 라운드 저장, 성공 여부 반환 |

라운드 payload에는 `round_id`, `checked_at`, `revision`, `apps`, `rows`, `services`, `actual_policies`, `evidence`가 포함됩니다. 경로 저장과 사건 갱신은 하나의 DB 트랜잭션에서 처리합니다. 중복 UUID는 재삽입하지 않습니다.

## 권한과 보관

`rg_authenticator`는 NOINHERIT 로그인 역할이며 JWT role에 따라 `rg_reader` 또는 `rg_writer`를 사용합니다. Reader는 View SELECT, Writer는 지정 RPC EXECUTE만 허용합니다. 내부 테이블과 익명 접근은 노출하지 않습니다. RPC는 고정 search_path의 정의자 권한으로 실행합니다.

24시간 이전 라운드는 신규 라운드 저장 시 삭제합니다. 사건과 감사 이력은 별도 보존하며 장기 보관 정책은 미확정입니다. `availability_pct`는 UP/(UP+DOWN)의 백분율이며 분모가 0이면 null입니다. UNKNOWN 표본은 별도 집계합니다. `avg_response_ms`는 reference의 TCP 성공 표본에서 DNS부터 검사 종료까지의 평균이며 RTT나 SLA가 아닙니다.
