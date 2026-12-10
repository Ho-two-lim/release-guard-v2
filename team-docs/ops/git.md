# Git 운영 규칙

## 브랜치

| 브랜치 | 용도 | 병합 방식 |
|---|---|---|
| `main` | 릴리스 | develop에서 PR, 병합 커밋 |
| `develop` | 통합 | 작업 브랜치에서 PR, 병합 커밋 |
| `docs/common` | 공통 명세와 문서 | develop에서 분기, 삭제하지 않음 |
| `feat/frontend` | Frontend | 같음 |
| `feat/backend` | Backend | 같음 |
| `feat/database` | Database | 같음 |
| `feat/monitoring` | Monitoring | 같음 |
| `ci/pipeline` | CI/CD | 같음 |

- `main`과 `develop`에 직접 Push하지 않습니다.
- 작업 브랜치는 영역별 고정 브랜치입니다. PR을 병합해도 자동으로 삭제되지 않으며, 계속 같은 브랜치에서 작업합니다.
- 작업을 시작하기 전에 최신 `develop`을 반영합니다.

  ```bash
  git fetch origin
  git switch feat/backend            # 자기 영역 브랜치
  git merge origin/develop           # 최신 develop 반영(rebase하지 않음)
  ```

## 이름 규칙

| 대상 | 형식 | 예 |
|---|---|---|
| 브랜치 | `<type>/<이름>`(Issue 번호 없음) | `feat/backend` |
| 커밋과 PR 제목 | `<type>(<scope>): <한국어 명사구>` | `feat(backend): 판정 Worker 구현` |
| Issue 제목 | 번호 없이 `<type>(<scope>): 요약` | |

- type: `feat`, `fix`, `refactor`, `docs`, `chore`, `ci`, `test`
- scope: `backend`, `frontend`, `database`, `monitoring`, `scripts`, `docs`, `ci`, `gitops`, `common`
- 브랜치 이름과 커밋·PR 제목 형식은 CI가 각각 독립적으로 검사하며, 서로의 type을 맞추지 않습니다. 고정 브랜치는 담당 영역을, 커밋과 PR의 type은 실제 변경 목적을 뜻합니다(`feat/backend`에서 `fix`, `refactor`, `test` PR도 올릴 수 있습니다).
- head가 `main`이고 대상이 `develop`인 역반영 PR은 브랜치 이름을 검사하지 않고 제목만 검사합니다. 제목 scope는 위 목록의 값만 허용하며, 목록에 없는 값(예: `ops`)은 `naming` 검사에서 실패합니다.

## 작업 흐름

1. 관리자가 Issue를 만들고 담당자를 배정합니다. Issue는 기능 단위(공통 명세, Frontend, Monitoring, Backend, Database, CI/CD)이며, Sprint별 개발 작업은 본문 체크리스트로 관리합니다.
2. 담당자가 자기 영역 브랜치에 최신 `develop`을 반영한 뒤 구현하며, 커밋과 Push를 반복합니다. Push마다 CI가 실행됩니다.
3. 기능 검증과 파트 문서 갱신 후 `develop` 대상 PR을 만듭니다. PR 본문의 `관련 이슈`에 Issue 번호를 적어 연결합니다.
4. 리뷰와 CI 통과 후 관리자가 병합 커밋 방식으로 병합합니다. 병합 후 `develop` 통합 CI 결과를 확인합니다.
5. 병합 후 다른 영역의 변경이 `develop`에 들어오므로, 다음 작업을 시작하기 전에 다시 최신 `develop`을 반영합니다.
6. 완료 기준을 충족하면 Issue를 닫습니다.

## 릴리스와 역반영

- `develop`에서 `main`으로 릴리스 PR을 병합하면 `main`에만 병합 커밋이 생깁니다. 두 브랜치의 이력을 맞추기 위해 `main`에서 `develop`으로 역반영 PR을 올립니다.
- 역반영 PR은 파일 변경이 없고, 제목은 `chore(common): main 병합 커밋을 develop에 반영`, 본문의 `관련 이슈`에는 릴리스 PR 번호를 적습니다.

## 기록별 역할

| 기록 | 목적 | 작성 범위 |
|---|---|---|
| Issue | 무엇을 만들 것인가 | 요약, 확인한 사실, 작업 범위(Sprint별 체크리스트), 결정 필요 항목, 완료 기준. 본문은 항상 현재 상태를 반영하도록 고칩니다. |
| Issue 댓글 | 작업일지 | 작업 일자, 수행한 작업, 검증 결과, 문제 발생과 조사 결과, 결정 사항과 범위 변경, 다음 작업. 작업 단위로 한 건씩 작성하며 커밋마다 쓰지 않습니다. |
| Commit | 무엇을 변경했는가 | 변경 내용 요약(제목)과 변경 이유(짧은 개조식 본문) |
| PR | 무엇을 구현하고 검증했는가 | 관련 이슈, 주요 변경 사항, 검증 결과(미확인 항목 포함) |
| PR 댓글 | 코드 리뷰 | 리뷰 의견과 수정 요청, 그에 대한 답변 |
| 파트 문서 | 현재 어떻게 동작하는가 | 구현의 현재 상태: 구조, 인터페이스, 실행과 테스트 방법, 알려진 한계 |

원칙:

- 같은 내용을 여러 곳에 쓰지 않습니다. 다른 기록에 있는 내용은 링크나 번호(`#12`)로 가리킵니다.
- 작업일지는 Issue 댓글에 작성합니다. 진행 상태는 Issue 본문 체크리스트와 커밋, PR 상태로 드러나므로, 작업일지에는 그 내용을 반복하지 않고 링크나 번호로 가리킵니다.
- Issue는 구현 방법을 적지 않고, 파트 문서는 작업 이력을 적지 않습니다. 이력은 Commit과 PR이 맡습니다.
- 공통 명세와 설계 결정은 `team-docs/spec/`, `team-docs/decisions/`에 둡니다.

## PR과 기록

- Issue와 PR의 연결은 PR 본문의 `관련 이슈: #번호`로 관리하며, 브랜치 이름에는 Issue 번호를 쓰지 않습니다. 실행하지 못한 검증은 성공으로 적지 않습니다.
- PR을 만든 사람은 직접 병합하지 않습니다. CI가 실패했거나 UNVERIFIED인 PR은 병합하지 않습니다.
- 병합으로 Issue가 자동 종료된다고 가정하지 않습니다.
- 커밋과 PR에 AI 도구 서명(`Co-Authored-By`, 자동 생성 문구)을 넣지 않습니다. 실제 작성자 정보는 정확히 유지합니다.
- 개인 도구 설정 파일과 비밀 값(토큰, 비밀번호, 인증서)은 커밋하지 않습니다.
