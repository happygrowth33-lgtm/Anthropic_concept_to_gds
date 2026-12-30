#!/bin/bash
# Run on the already authorized Mac with its existing SSH profile for this Codex environment.
set -euo pipefail
umask 077
profile=${1:-}
[[ $profile =~ ^[a-zA-Z0-9_][a-zA-Z0-9._-]*$ ]] || { echo 'Pass the existing Codex SSH profile name as the first argument.'; exit 2; }
dir=$(mktemp -d "$HOME/asap7-relay.XXXXXXXX")
cd "$dir"
echo "Logs and output stay available at $dir"
ssh -o BatchMode=yes "$profile" 'test -s /workspace/output/Google-Cloud-Layout-Mac.zip && cd /workspace/output && shasum -a 256 Google-Cloud-Layout-Mac.zip' > archive.sha256
grep -Eq '^[0-9a-f]{64}  Google-Cloud-Layout-Mac.zip$' archive.sha256
ssh -o BatchMode=yes "$profile" 'cat /workspace/output/Google-Cloud-Layout-Mac.zip' > Google-Cloud-Layout-Mac.zip
shasum -a 256 -c archive.sha256
unzip -q Google-Cloud-Layout-Mac.zip
cd Google-Cloud-Layout
rc=0
# A Mac-initiated run will only stop the VM if the script itself started it.
bash Run-Layout.command route both 2>&1 | tee "$dir/start.log" || rc=$?
for output in asap7-*/output.tar.gz; do
    [[ -s "$output" ]] || continue
    run=$(dirname "$output")
    [[ $run =~ ^asap7-[0-9]{8}-[0-9]{6}-[0-9]+$ ]] || exit 2
    (cd "$run" && shasum -a 256 -c output.sha256)
    dest="/workspace/scratch/layout-cont/advance/dec29d/remote/$run"
    ssh -o BatchMode=yes "$profile" "umask 077; mkdir '$dest'"
    for file in output.tar.gz output.sha256 session.log; do
        ssh -o BatchMode=yes "$profile" "umask 077; cat > '$dest/$file'" < "$run/$file"
    done
    ssh -o BatchMode=yes "$profile" "cd '$dest' && sha256sum -c output.sha256 && touch received"
    echo "Verified in Codex at $dest"
done
exit "$rc"
