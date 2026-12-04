#!/usr/bin/env bash
set -euo pipefail

# GitHub-hosted Ubuntu x86_64용입니다. 고정 SHA256으로 바이너리를 검증합니다.
directory="$(mktemp -d)"
trap 'rm -rf "$directory"' EXIT
bin="$RUNNER_TEMP/release-guard-bin"
mkdir -p "$bin"
printf '%s\n' "$bin" >> "$GITHUB_PATH"

install_binary() {
  local tool="$1" url="$2" checksum="$3" archive_member="${4:-}"
  curl --fail --silent --show-error --location --retry 3 "$url" -o "$directory/download"
  printf '%s  %s\n' "$checksum" "$directory/download" | sha256sum -c -
  if [[ -n "$archive_member" ]]; then
    tar -xOf "$directory/download" "$archive_member" > "$directory/$tool"
    install -m 0755 "$directory/$tool" "$bin/$tool"
  else
    install -m 0755 "$directory/download" "$bin/$tool"
  fi
}

"python$(cat .python-version)" -m venv "$RUNNER_TEMP/release-guard-python"
printf '%s\n' "$RUNNER_TEMP/release-guard-python/bin" >> "$GITHUB_PATH"
python="$RUNNER_TEMP/release-guard-python/bin/python"
pip_install() {
  "$python" -m pip install --no-deps --disable-pip-version-check "$@"
  "$python" -m pip check
}

# actionlint, hadolint, ruff의 SHA256은 게시자 체크섬과 일치합니다.
for area in "$@"; do
  case "$area" in
    ci)
      # Ubuntu 러너 기본 0.9.0 대신 로컬과 같은 0.10.0을 사용합니다.
      # 게시자 체크섬 파일은 없습니다. 압축 내 바이너리 SHA256
      # f35ae15a4677945428bdfe61ccc297490d89dd1e544cc06317102637638c6deb은 공식 이미지
      # koalaman/shellcheck@sha256:2097951f02e735b613f4a34de20c40f937a6c8f18ecb170612c88c34517221fb
      # 내부 /bin/shellcheck와 일치합니다.
      install_binary shellcheck \
        https://github.com/koalaman/shellcheck/releases/download/v0.10.0/shellcheck-v0.10.0.linux.x86_64.tar.xz \
        6c881ab0698e4e6ea235245f22832860544f17ba386442fe7e9d629f8cbedf87 shellcheck-v0.10.0/shellcheck
      install_binary kustomize \
        https://github.com/kubernetes-sigs/kustomize/releases/download/kustomize%2Fv5.8.3/kustomize_v5.8.3_linux_amd64.tar.gz \
        cb9e31198d3f63b44848bd0afc4c8efc56e6cfef9c93a4a39a211940e6decd61 kustomize
      install_binary actionlint \
        https://github.com/rhysd/actionlint/releases/download/v1.7.7/actionlint_1.7.7_linux_amd64.tar.gz \
        023070a287cd8cccd71515fedc843f1985bf96c436b7effaecce67290e7e0757 actionlint
      install_binary hadolint \
        https://github.com/hadolint/hadolint/releases/download/v2.12.0/hadolint-Linux-x86_64 \
        56de6d5e5ec427e17b74fa48d51271c7fc0d61244bf5c90e828aab8362d55010
      ;;
    backend)
      if [[ -n "$(git ls-files backend | sed '/\/\.gitkeep$/d')" ]]; then
        install_binary ruff \
          https://github.com/astral-sh/ruff/releases/download/0.11.6/ruff-x86_64-unknown-linux-gnu.tar.gz \
          ccfaf04f1f912c77ff12890717a4390166ea955e51d504a6f68c2fd2bc70c39e ruff-x86_64-unknown-linux-gnu/ruff
        pip_install pytest==8.3.5 iniconfig==2.1.0 packaging==24.2 pluggy==1.5.0
      fi
      ;;
    database)
      if [[ -n "$(git ls-files 'database/*.sql')" ]]; then
        pip_install sqlfluff==3.3.1 chardet==5.2.0 click==8.1.8 colorama==0.4.6 \
          diff-cover==9.2.4 jinja2==3.1.6 markupsafe==3.0.2 pathspec==0.12.1 \
          pyyaml==6.0.2 regex==2024.11.6 tblib==3.0.0 tqdm==4.67.1 \
          platformdirs==4.3.7 pygments==2.19.1 pluggy==1.5.0
      fi
      ;;
    monitoring)
      if [[ -n "$(git ls-files 'monitoring/*.yaml' 'monitoring/*.yml')" ]]; then
        pip_install yamllint==1.37.0 pathspec==0.12.1 pyyaml==6.0.2
      fi
      ;;
  esac
done
