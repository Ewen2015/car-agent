#!/bin/sh
# 准备语音识别环境：Python 依赖 + Vosk 中文小模型（约 42MB）。
# 只跑一次；之后 tools/serve.sh 会把它们镜像到 /tmp 给预览进程用。
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PY=${PYTHON:-python3}

if [ ! -x "$ROOT/.venv/bin/pip" ]; then
  echo "创建虚拟环境 .venv ..."
  "$PY" -m venv "$ROOT/.venv"
fi
echo "安装依赖（vosk / sounddevice / numpy / mpremote）..."
"$ROOT/.venv/bin/pip" install -q --upgrade pip
"$ROOT/.venv/bin/pip" install -q mpremote vosk sounddevice numpy

MODEL_DIR="$ROOT/models/vosk-model-small-cn-0.22"
if [ ! -d "$MODEL_DIR" ]; then
  echo "下载中文语音模型（约 42MB）..."
  mkdir -p "$ROOT/models"
  curl -L --fail -o /tmp/vosk-cn.zip https://alphacephei.com/vosk/models/vosk-model-small-cn-0.22.zip
  unzip -q -o /tmp/vosk-cn.zip -d "$ROOT/models"
  rm -f /tmp/vosk-cn.zip
fi

echo "语音环境就绪：$MODEL_DIR"
echo "接着运行 ./tools/serve.sh 启动座舱，点「语音」或按 V 开关麦克风。"
