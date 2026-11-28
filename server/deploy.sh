#!/usr/bin/env bash
# 服务器端部署脚本：在腾讯云服务器上执行一次即可。
#
# 用法（先把整个项目传到服务器，见 docs/04-服务器部署.md）：
#   sudo bash server/deploy.sh
set -euo pipefail

APP_DIR="/opt/jinghunye"
echo "==> 部署到 ${APP_DIR}"

# 1) 同步代码（从当前 server/deploy.sh 所在项目的上一级整体复制）
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "${APP_DIR}"
rsync -a --delete --exclude '__pycache__' --exclude '.deps_ok' \
      --exclude 'db/*.db-shm' --exclude 'db/*.db-wal' \
      "${SRC_DIR}/" "${APP_DIR}/"

# 2) Python 依赖（Ubuntu/Debian；其他发行版自行替换包管理器）
if ! command -v python3 >/dev/null; then
    apt-get update && apt-get install -y python3 python3-pip
fi
python3 -m pip install --break-system-packages -q -r "${APP_DIR}/server/requirements.txt" \
  || python3 -m pip install -q -r "${APP_DIR}/server/requirements.txt"

# 3) 数据库（无库时灌 mock，保证服务能起来）
[ -f "${APP_DIR}/db/app.db" ] || python3 "${APP_DIR}/server/seed_mock.py"

# 4) systemd 服务
install -m 644 "${APP_DIR}/server/jinghunye.service" /etc/systemd/system/jinghunye.service
systemctl daemon-reload
systemctl enable --now jinghunye
systemctl restart jinghunye

echo "==> 完成。验证："
echo "    curl http://127.0.0.1:8000/api/health"
echo "    systemctl status jinghunye --no-pager"
echo "==> 别忘了腾讯云控制台【安全组】放行 TCP 8000 端口！"
