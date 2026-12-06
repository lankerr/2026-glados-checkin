#!/data/data/com.termux/files/usr/bin/bash
# Install the Termux tools used by the read-only ledger.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
pkg install -y python python-pip termux-api
python -m pip install requests
python "$here/init-config.py"
printf '%s\n' '在上面显示的配置文件中填写 Cookie，再从仓库目录运行 bash termux/run-ledger.sh 核对入账。'
