#!/bin/bash
# Run from the folder containing inputs.tar.gz and inputs.sha256.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
project=spry-byway-355422
zone=asia-northeast3-a
vm=vivado-fast-1
mode=${1:-route}
selection=${2:-both}
case "$mode" in route|check|status) ;; *) echo 'Use status, check or route';exit 2;; esac
case "$selection" in both|attn_group|hbm_ctrl_ram) ;; *) echo 'Unknown block selection';exit 2;; esac
if [[ -x "$HOME/.local/bin/gcloud" ]];then
  sdk="$HOME/.local/bin/gcloud"
else
  sdk=$(command -v gcloud) || { echo 'gcloud CLI required';exit 1; }
fi
compute() { "$sdk" --quiet compute "$@" --project="$project" --zone="$zone"; }
current() { compute instances describe "$vm" --format='value(status)'; }
echo "$project / $zone / $vm"
initial=$(current)
echo "VM $initial"
if [[ "$mode" = status ]];then exit 0;fi
shasum -a 256 -c inputs.sha256
hash=$(awk 'NR==1 {print $1}' inputs.sha256)
[[ $hash =~ ^[0-9a-f]{64}$ ]] || exit 2
run="asap7-$(date -u +%Y%m%d-%H%M%S)-$$"
mkdir -m 700 "$run"
echo "VM folder  ~/$run"
echo "Local folder  $PWD/$run"
started=0
finish_run() {
  result=$?
  trap - EXIT HUP INT TERM
  if [[ "$started" == 1 ]];then
    echo "Stopping $vm, initially TERMINATED"
    if ! compute instances stop "$vm" || [[ "$(current)" != TERMINATED ]];then
      echo "STOP NOT VERIFIED. Check $vm in Google Cloud now." >&2
      exit 5
    fi
    echo "$vm TERMINATED"
  else
    echo "No VM stop requested by this run."
  fi
  exit "$result"
}
trap finish_run EXIT
trap 'exit 130' HUP INT TERM
case "$initial" in
  TERMINATED)
    echo "Starting $vm for $mode, Google Cloud compute charges apply"
    compute instances start "$vm"
    started=1 ;;
  RUNNING) echo 'Using the running VM. It will stay running.' ;;
  *) echo 'Wait for the current VM operation to finish.'; exit 3 ;;
esac
remote() {
  compute ssh "$vm" --command="$1" --ssh-flag="-oConnectTimeout=20" --ssh-flag="-oServerAliveInterval=30"
}
ready=0
for attempt in 1 2 3 4 5 6;do
  if remote 'test "$(uname -m)" = x86_64 && command -v python3 curl sha256sum bash timeout flock tar nproc && test "$(df -Pk "$HOME" | awk "END{print \$4}")" -ge 2097152';then
    ready=1
    break
  fi
  sleep 10
done
[[ "$ready" == 1 ]] || { echo 'SSH or Linux worker check failed.'; exit 4; }
remote "umask 077 && mkdir '$run'"
compute scp inputs.tar.gz "$vm:$run/inputs.tar.gz"
remote "set -e; umask 077; cd '$run'; echo '$hash  inputs.tar.gz' | sha256sum -c -; tar xzf inputs.tar.gz"
echo "Remote limit 4 hours total. Leave this terminal open."
rc=0
remote "cd '$run' && timeout -k 60s 4h bash run-vm.sh '$mode' '$selection'" 2>&1 | tee "$run/session.log" || rc=$?
if remote "cd '$run' && test -d results && tar --exclude='maze.log' -czf output.tar.gz results && sha256sum output.tar.gz > output.sha256";then
  compute scp "$vm:$run/output.tar.gz" "$vm:$run/output.sha256" "$run/"
  (cd "$run" && shasum -a 256 -c output.sha256)
  echo "Downloaded $PWD/$run/output.tar.gz"
else
  echo "No result archive. See $run/session.log"
  exit 6
fi
if [[ "$rc" -ne 0 ]];then echo "Batch interrupted or failed ($rc). Check partial outputs.";exit "$rc";fi
echo "Completed $mode. Detailed routing alone does not qualify a layout."
