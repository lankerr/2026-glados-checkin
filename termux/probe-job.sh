#!/data/data/com.termux/files/usr/bin/bash
# A scheduler acceptance probe. Never load the ledger configuration or contact GLaDOS.
set -eu
umask 077
dir="$HOME/.local/state/glados-termux-probe"
mkdir -p "$dir"
# Keep evidence of script execution even if the Android notification bridge fails.
receipt=$(mktemp "$dir/.receipt.XXXXXXXX")
trap 'rm -f "$receipt"' EXIT
started=$(date -u '+started_utc=%Y-%m-%dT%H:%M:%SZ')
printf '%s\n' "$started" > "$receipt"
printf 'notification=pending\n' >> "$receipt"
mv "$receipt" "$dir/last-run"
receipt=$(mktemp "$dir/.receipt.XXXXXXXX")
printf '%s\n' "$started" > "$receipt"
if timeout 15 termux-notification --id glados-scheduler-probe --title 'GLaDOS 调度测试' \
        --content '安卓已启动测试脚本；没有读取账号或发起签到。'; then
    status=accepted; result=0
else
    status=failed; result=1
fi
printf 'notification=%s\n' "$status" >> "$receipt"
mv "$receipt" "$dir/last-run"
exit "$result"
