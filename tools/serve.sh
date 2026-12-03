#!/bin/sh
# 启动本地座舱界面（control/local_ui.py）。
#
# 先同步一份到 /tmp 再运行：macOS 上 Claude 预览服务器对 Documents 目录有 TCC
# 限制，直接执行业务目录里的脚本会被系统拒绝；/tmp 不受这个限制。
# 语音识别也受同一条限制，所以它的脚本、依赖库和模型同样镜像到 /tmp/pycar_ui。
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUN=/tmp/pycar_ui
mkdir -p "$RUN"
cp "$ROOT/control/local_ui.py" "$RUN/local_ui.py"
cp "$ROOT/control/voice_daemon.py" "$RUN/voice_daemon.py"
printf '%s\n' "$ROOT" > "$RUN/project.txt"

if [ -d "$ROOT/.venv/lib/python3.9/site-packages" ] && [ ! -d "$RUN/pylibs/vosk" ]; then
  echo "镜像语音依赖到 $RUN/pylibs ..."
  rm -rf "$RUN/pylibs"
  cp -R "$ROOT/.venv/lib/python3.9/site-packages" "$RUN/pylibs"
fi
if [ -d "$ROOT/models/vosk-model-small-cn-0.22" ] && [ ! -d "$RUN/models/vosk-model-small-cn-0.22" ]; then
  echo "镜像语音模型到 $RUN/models ..."
  mkdir -p "$RUN/models"
  cp -R "$ROOT/models/vosk-model-small-cn-0.22" "$RUN/models/"
fi

exec /usr/bin/env python3 "$RUN/local_ui.py" "$@"
