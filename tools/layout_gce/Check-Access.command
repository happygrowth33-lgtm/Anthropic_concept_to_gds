#!/bin/bash
# Run directly from the Mac whose gcloud account is already connected.
set -uo pipefail
if [[ "$(uname -s)" != Darwin ]];then
  echo 'Run this check on the Mac.'
  exit 2
fi
export PATH="$HOME/.local/bin:$PATH"
sdk="$HOME/.local/bin/gcloud"
runner="$HOME/.local/bin/gcp-vivado"
if [[ ! -x "$sdk" ]];then sdk=$(command -v gcloud) || exit 1;fi
"$sdk" auth list && "$sdk" billing projects describe spry-byway-355422 --format='table(projectId,billingEnabled)'
if [[ -x "$runner" ]];then
  "$runner" status
else
  "$sdk" compute instances describe vivado-fast-1 --project=spry-byway-355422 --zone=asia-northeast3-a --format='table(name,status,zone.basename(),machineType.basename())'
fi
