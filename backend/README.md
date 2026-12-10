# ReleaseGuard Backend

팀 저장소의 `backend/` 컴포넌트입니다. Python 3.12 표준 라이브러리를 사용하며 Manager, Worker, Probe 및 테스트 대상의 런타임을 제공하는 단일 이미지입니다. 팀 Frontend를 수정하거나 대체하지 않습니다.

배포 및 실행 계약은 [Backend 구현 및 배포 명세](../team-docs/parts/backend.md)를 참고하십시오. `schema.sql` 및 `migration-v21.sql`은 개인 독립 설치용이며 팀 DB에 직접 적용하지 않습니다. 팀 DB 마이그레이션은 별도 협의 및 PR이 필요합니다.
