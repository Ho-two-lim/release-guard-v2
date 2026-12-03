# Git 운영 규칙

## 브랜치

| 브랜치 | 용도 | 병합 방식 |
|---|---|---|
| `main` | 릴리스 | develop에서 PR, 병합 커밋 |
| `develop` | 통합 | 작업 브랜치에서 PR, 스쿼시 |
| `<type>/<Issue 번호>-<kebab>` | 작업 | develop에서 분기 |

- `main`과 `develop`에 직접 Push하지 않습니다.
- 작업 브랜치는 관리자가 Issue와 함께 만들어 배정하며, 선행 PR이 병합된 뒤 최신 `develop`에서 분기합니다.
- 병합 후 작업 브랜치는 자동 삭제됩니다.

## 이름 규칙

| 대상 | 형식 | 예 |
|---|---|---|
| 브랜치 | `<type>/<Issue 번호>-<kebab>` | `feat/10-backend` |
| 커밋과 PR 제목 | `<type>(<scope>): <한국어 명사구>` | `feat(backend): 판정 Worker 구현` |
| Issue 제목 | 번호 없이 `<type>(<scope>): 요약` | |

- type: `feat`, `fix`, `refactor`, `docs`, `chore`, `ci`, `test`
- scope: `backend`, `frontend`, `database`, `monitoring`, `scripts`, `docs`, `ci`, `gitops`, `common`
- 브랜치 type과 PR 제목 type은 같아야 하며, CI가 검사합니다.

## 작업 흐름

1. 관리자가 Issue를 만들고 담당자와 브랜치를 배정합니다. Issue는 독립적으로 구현하고 검증할 수 있는 기능 단위이며, 세부 작업과 조사는 해당 Issue에 포함합니다.
2. 담당자가 구현하며 커밋과 Push를 반복합니다. Push마다 CI가 실행됩니다.
3. 기능 검증과 파트 문서 갱신 후 `develop` 대상 PR을 만듭니다.
4. 리뷰와 CI 통과 후 관리자가 병합합니다. 병합 후 `develop` 통합 CI 결과를 확인합니다.
5. 완료 기준을 충족하면 Issue를 닫습니다.

## PR과 기록

- PR 본문에는 `관련 이슈: #번호`, 주요 변경 사항, 검증 결과를 적습니다. 실행하지 못한 검증은 성공으로 적지 않습니다.
- PR을 만든 사람은 직접 병합하지 않습니다. CI가 실패했거나 UNVERIFIED인 PR은 병합하지 않습니다.
- 병합으로 Issue가 자동 종료된다고 가정하지 않습니다.
- 커밋과 PR에 AI 도구 서명(`Co-Authored-By`, 자동 생성 문구)을 넣지 않습니다. 실제 작성자 정보는 정확히 유지합니다.
- 개인 도구 설정 파일과 비밀 값(토큰, 비밀번호, 인증서)은 커밋하지 않습니다.

## 서버에서 강제하지 못하는 규칙

무료 Organization의 비공개 저장소에서는 브랜치 보호와 필수 검사를 쓸 수 없으므로, `main`과 `develop` 직접 Push 금지와 CI 실패 PR 병합 금지는 사람이 지킵니다.
