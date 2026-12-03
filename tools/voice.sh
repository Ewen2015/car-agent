#!/bin/bash
# 在终端里直接起语音守护进程。
#
# 为什么要手动起：Claude 预览服务器（面板那个网页）所在的进程被 macOS 拦住
# 麦克风权限，它拉起的子进程只会收到全 0 音频，看上去 READY 其实什么都听不到。
# 终端里的进程有权限，所以从终端起好之后，面板上的「语音」开关会直接接管它
# （两边靠 /tmp/pycar_voice.pid 认亲），不用再改任何东西。
#
# 用法：./tools/voice.sh        然后点面板里的「语音」
#       Ctrl-C 结束
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=$ROOT/.venv/bin/python
LOG=/tmp/pycar_voice.log

if [ ! -x "$PY" ]; then
  echo "还没有语音环境，先运行：./tools/setup_voice.sh"
  exit 1
fi
if [ ! -d "$ROOT/models/vosk-model-small-cn-0.22" ]; then
  echo "还没有语音模型，先运行：./tools/setup_voice.sh"
  exit 1
fi

echo "语音守护进程启动中（模型加载约 2 秒）…"
echo "识别结果会打到这个窗口，同时在面板里生效。Ctrl-C 退出。"
exec "$PY" "$ROOT/control/voice_daemon.py" \
  --url "http://127.0.0.1:${CAR_PORT:-8765}" \
  --model "$ROOT/models/vosk-model-small-cn-0.22" 2>&1 | tee -a "$LOG"
