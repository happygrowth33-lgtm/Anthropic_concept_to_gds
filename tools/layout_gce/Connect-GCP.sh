#!/bin/bash
# Run inside this Codex Cloud terminal. Authentication stays in the CLI's user profile.
set -euo pipefail
umask 077
if [[ "$(uname -s)" != Linux || ! -d /workspace/Anthropic_concept_to_gds ]];then
  echo '이 채팅의 SSH 터미널 안에서 실행해 주세요.'
  exit 2
fi
sdk="$HOME/.local/bin/gcloud"
if [[ ! -x "$sdk" ]];then
  sdk=$(command -v gcloud)
fi
if ! "$sdk" auth list --format='value(status)' | grep -qx ACTIVE; then
  echo 'Google 인증 코드는 이 터미널 안에만 입력하세요.'
  "$sdk" auth login --no-launch-browser
fi
"$sdk" compute instances describe vivado-fast-1 --project=spry-byway-355422 \
 --zone=asia-northeast3-a --format='table(name,status,zone.basename(),machineType.basename())'
