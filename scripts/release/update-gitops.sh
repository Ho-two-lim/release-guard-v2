#!/usr/bin/env bash
set -euo pipefail

gitops="$1"
artifacts="$2"
case "$RELEASE_FIXTURE" in
  true|false) ;;
  *) echo "RELEASE_FIXTURE에는 true 또는 false를 지정해야 합니다." >&2; exit 1 ;;
esac
branch=main
upstream=main
validate_args=()
if [[ "$RELEASE_FIXTURE" == true ]]; then
  branch=release-fixture
  validate_args=(--strict --allow-fixture)
fi
if [[ "${GITOPS_BRANCH:-$branch}" != "$branch" ]]; then
  echo "Release 모드와 GitOps 대상 브랜치가 일치하지 않습니다." >&2
  exit 1
fi
python3 -I scripts/release/apply-gitops.py "$gitops" "$artifacts" --check-plan
if [[ "$branch" == release-fixture ]] &&
   git -C "$gitops" show-ref --verify --quiet "refs/remotes/origin/$branch"; then
  upstream="$branch"
  git -C "$gitops" switch --detach "refs/remotes/origin/$branch"
fi

# 비공개 GitOps의 rebase용 읽기와 Push에만 메모리에서 인증 헤더를 전달합니다.
set +x
auth="$(printf 'x-access-token:%s' "${GITOPS_PUSH_TOKEN:?GitOps 인증이 필요합니다.}" | base64 -w0)"
unset GITOPS_PUSH_TOKEN
if [[ "${GITHUB_ACTIONS:-}" == true ]]; then
  # 러너가 이 제어 명령을 처리하고 값을 로그에서 마스킹합니다.
  printf '::add-mask::%s\n' "$auth"
fi
git_remote() {
  GIT_CONFIG_COUNT=1 \
    GIT_CONFIG_KEY_0='http.https://github.com/.extraheader' \
    GIT_CONFIG_VALUE_0="AUTHORIZATION: basic $auth" \
    git -C "$gitops" "$@"
}

git_remote pull --rebase origin "$upstream"
if [[ "$branch" == main ]]; then
  existing_fixture="$(python3 -I scripts/release/detect.py --state-fixture "$gitops")"
  if [[ "$existing_fixture" == true ]]; then
    echo "main의 release-state.yaml에 fixture: true가 있습니다." >&2
    exit 1
  fi
fi
previous="$(python3 -I scripts/release/detect.py --state-source "$gitops")"
if [[ -n "$previous" ]] && ! git merge-base --is-ancestor "$previous" "$GITHUB_SHA"; then
  if git merge-base --is-ancestor "$GITHUB_SHA" "$previous"; then
    echo "대상 Commit($GITHUB_SHA)이 이미 반영된 GitOps sourceCommit($previous)보다 오래되어 갱신을 생략합니다."
    exit 0
  fi
  echo "GitOps sourceCommit($previous)과 대상 Commit($GITHUB_SHA)의 조상 관계를 확인할 수 없습니다. 소스 이력을 확인하십시오." >&2
  exit 1
fi
if [[ "$RELEASE_FIXTURE" != true && "$previous" != "$BASELINE" ]]; then
  if [[ "$previous" == "$GITHUB_SHA" ]]; then
    echo "동일 소스 Commit이 이미 반영되어 있습니다."
    exit 0
  fi
  echo "GitOps 기준 Commit이 변경되었습니다. 실패한 Job만 재실행하면 같은 오류가 반복됩니다. 전체 Workflow를 다시 실행(Re-run all jobs)하십시오." >&2
  exit 1
fi

temp="$(mktemp -d)"
trap 'rm -rf "$temp"' EXIT
kustomize version
python3 -I scripts/release/apply-gitops.py "$gitops" "$artifacts" > "$temp/message"

git -C "$gitops" add -- deploy/rosa components
if git -C "$gitops" diff --cached --quiet; then
  echo "GitOps 변경 사항이 없습니다."
  exit 0
fi
bash "$gitops/scripts/validate.sh" "${validate_args[@]}"
git -C "$gitops" -c user.name='github-actions[bot]' \
  -c user.email='41898282+github-actions[bot]@users.noreply.github.com' \
  commit --file "$temp/message"
git_remote push origin "HEAD:refs/heads/$branch"
