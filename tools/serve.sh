#!/bin/sh
# 启动本地座舱界面（control/local_ui.py）。
#
# 先同步一份到 /tmp 再运行：macOS 上 Claude 预览服务器对 Documents 目录有 TCC
# 限制，直接执行业务目录里的脚本会被系统拒绝；/tmp 不受这个限制。
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p /tmp/pycar_ui
cp "$ROOT/control/local_ui.py" /tmp/pycar_ui/local_ui.py
exec /usr/bin/env python3 /tmp/pycar_ui/local_ui.py "$@"
