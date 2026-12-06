#!/usr/bin/env bash
# Disposable Android Emulator only. Test the real Termux app/service boundary.
set -Eeuo pipefail
trap 'echo "Android probe failed at line $LINENO" >&2' ERR
test "$(adb shell getprop ro.kernel.qemu | tr -d '\r')" = 1
adb install "$RUNNER_TEMP/termux.apk"
adb install "$RUNNER_TEMP/termux-api.apk"
api=$(adb shell getprop ro.build.version.sdk | tr -d '\r')
if (( api >= 33 )); then
    adb shell pm grant com.termux android.permission.POST_NOTIFICATIONS
    adb shell pm grant com.termux.api android.permission.POST_NOTIFICATIONS
fi
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
adb shell am start -W -n com.termux/.app.TermuxActivity
home=/data/data/com.termux/files/home
private() { adb shell run-as com.termux "$@"; }
terminal_ready() {
    private test -d "$home" &&
        private test -x /data/data/com.termux/files/usr/bin/bash &&
        adb shell pidof bash >/dev/null
}
for _ in {1..60}; do
    if terminal_ready; then break; fi
    sleep 2
done
if ! terminal_ready; then
    adb shell dumpsys window | grep -E 'mCurrentFocus|mFocusedApp' || true
    private ls -ld "$home" /data/data/com.termux/files/usr/bin/bash || true
    adb shell df -h /data
    adb logcat -d | grep -Ei 'TermuxInstaller|bootstrap|AndroidRuntime|FATAL EXCEPTION' | tail -n 50 || true
    exit 1
fi
# Stage the file as adb's shell user, then open the destination as the app user.
# Checking the digest catches truncated transfers before scheduling a job.
put() {
    local stage="/data/local/tmp/glados-$1"
    adb push "$2" "$stage"
    adb shell "cat '$stage' | run-as com.termux tee '$home/$1' >/dev/null"
    local digest
    digest=$(sha256sum "$2" | cut -d' ' -f1)
    private sha256sum "$home/$1" | grep -F "$digest" >/dev/null
}
put probe-job.sh termux/probe-job.sh
put bootstrap.sh termux/bootstrap.sh
put init-config.py termux/init-config.py
private chmod 700 "$home/probe-job.sh"
cat > "$RUNNER_TEMP/accept.sh" <<'TERMUX'
set -eu
cd "$HOME"
exec >accept.log 2>&1
trap 'echo $? > "$HOME/accept.exit"' EXIT
export DEBIAN_FRONTEND=noninteractive
apt-get -o Acquire::Retries=2 update
bash bootstrap.sh
config="$HOME/.config/glados-termux/env"
test "$(stat -c %a "$config")" = 600
echo '# retained during second installation' >> "$config"
before=$(sha256sum "$config")
bash bootstrap.sh
test "$(sha256sum "$config")" = "$before"
python -c 'import requests'
echo 'PASS: installed ledger dependencies and preserved the private config on repeat'
touch ready
while [ ! -f register-now ]; do sleep 1; done
termux-job-scheduler --job-id 5403 --script "$HOME/probe-job.sh" --period-ms 86400000 --network none --persisted true
touch registered
TERMUX
put accept.sh "$RUNNER_TEMP/accept.sh"
# Use the foreground Termux terminal, not the adb shell identity, for Termux APIs.
type_command() { adb shell input text "$1"; adb shell input keyevent 66; }
type_command 'bash%saccept.sh'
for _ in {1..300}; do
    if private test -f "$home/ready" || private test -f "$home/accept.exit"; then break; fi
    sleep 2
done
private tail -n 20 "$home/accept.log"
private test -f "$home/ready"
receipt="$home/.local/state/glados-termux-probe/last-run"
if private test -e "$receipt"; then echo "Probe requires a fresh emulator"; exit 1; fi
adb shell input keyevent KEYCODE_SLEEP
for _ in {1..10}; do
    if adb shell dumpsys power | grep -F 'mWakefulness=Asleep' > /dev/null; then break; fi
    sleep 1
done
adb shell dumpsys power | grep -F 'mWakefulness=Asleep' > /dev/null
private touch "$home/register-now"
for _ in {1..30}; do
    if private test -f "$home/accept.exit"; then break; fi
    sleep 1
done
private test -f "$home/registered"
dispatch=natural
for _ in {1..30}; do
    if private test -f "$receipt"; then break; fi
    sleep 1
done
if ! private test -f "$receipt"; then
    dispatch=forced
    adb shell cmd jobscheduler run -f com.termux.api 5403
fi
for _ in {1..45}; do
    if private grep -q 'notification=accepted' "$receipt"; then break; fi
    sleep 2
done
private cat "$receipt"
private grep -q 'notification=accepted' "$receipt"
adb shell dumpsys power | grep -F 'mWakefulness=Asleep' > /dev/null
adb shell dumpsys notification --noredact > "$RUNNER_TEMP/emulator-notifications"
grep -Fq 'GLaDOS 调度测试' "$RUNNER_TEMP/emulator-notifications"
adb shell input keyevent KEYCODE_WAKEUP
adb shell wm dismiss-keyguard
adb shell am start -n com.termux/.app.TermuxActivity
cat > "$RUNNER_TEMP/cancel.sh" <<'TERMUX'
set -eu
exec >"$HOME/cancel.log" 2>&1
termux-job-scheduler --cancel --job-id 5403
termux-job-scheduler --pending
touch "$HOME/cancelled"
TERMUX
put cancel.sh "$RUNNER_TEMP/cancel.sh"
type_command 'bash%scancel.sh'
for _ in {1..15}; do
    if private test -f "$home/cancelled"; then break; fi
    sleep 2
done
private test -f "$home/cancelled"
cancel_log=$(private cat "$home/cancel.log")
echo "$cancel_log"
get_job_state() { adb shell cmd jobscheduler get-job-state com.termux.api 5403 2>&1 || true; }
state=$(get_job_state)
if [[ "$state" == *'Could not find job 5403 in package com.termux.api'* ]]; then
    echo "PASS: API $api: $dispatch screen-off dispatch and posted notification; Android confirmed cancellation by ID."
elif [[ "$state" == *waiting* ]] && { [[ $api == 30 && "$cancel_log" == *'Unsupported argument type: --el api_server_starttime'* ]] || [[ $api == 34 && -z "$cancel_log" ]]; }; then
    echo "::warning::API $api: Termux cancellation did not remove job 5403. Android reports it is still waiting."
    # Exercise the documented owner-authorized ADB fallback on this emulator.
    adb shell cmd jobscheduler cancel -u 0 com.termux.api 5403
    [[ $(get_job_state) == *'Could not find job 5403 in package com.termux.api'* ]]
    echo "PASS: API $api: $dispatch screen-off dispatch and posted notification; Android confirmed cancellation by ID using ADB."
else
    echo "Unexpected Android job state after cancellation: $state"
    exit 1
fi
