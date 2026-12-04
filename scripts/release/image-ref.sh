#!/usr/bin/env bash
set -euo pipefail

case "$1" in
  prepare)
    prefix=sha
    [[ "$RELEASE_FIXTURE" != true ]] || prefix=fixture-sha
    tag="$IMAGE:$prefix-${GITHUB_SHA:0:12}"
    printf 'tag=%s\n' "$tag" >> "$GITHUB_OUTPUT"
    [[ "$PUBLISH" == true ]] || exit 0
    if digest="$(docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$tag" 2>&1)"; then
      [[ "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]
      printf 'existing=%s\n' "$digest" >> "$GITHUB_OUTPUT"
    elif [[ "$digest" != *': not found' && "$digest" != *'manifest unknown'* ]]; then
      printf '이미지 태그 조회 실패: %s\n' "$digest" >&2
      exit 1
    fi
    ;;
  verify)
    [[ "$EXPECTED_DIGEST" =~ ^sha256:[0-9a-f]{64}$ ]]
    actual="$(docker buildx imagetools inspect --format '{{.Manifest.Digest}}' "$TAG")"
    [[ "$actual" == "$EXPECTED_DIGEST" ]] || { echo "게시 이미지 Digest 불일치" >&2; exit 1; }
    printf 'digest=%s\n' "$actual" >> "$GITHUB_OUTPUT"
    ;;
  *)
    exit 2
    ;;
esac
