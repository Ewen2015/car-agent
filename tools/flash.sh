#!/bin/sh
# 烧录板载固件：main.py（+ secrets.py，如果存在）。
#
#   ./tools/flash.sh [/dev/cu.usbserial-0001]
#
# 烧完后板子不会自动重启，需要复位或重新上电。注意 mpremote 在复位后会一直
# 挂着读串口输出（板子在跑主程序），报超时属于正常现象。
set -e
PORT=${1:-/dev/cu.usbserial-0001}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
MPREMOTE=${MPREMOTE:-mpremote}

"$MPREMOTE" connect "$PORT" cp "$ROOT/firmware/page.html" :page.html
echo "page.html -> 板子"

# 固件要先瘦身：ESP32 开机编译 main.py 的堆很紧，带注释的 31KB 源码会直接
# MemoryError 起不来。minify 只去注释/docstring/空行，逻辑不动。
MIN=${TMPDIR:-/tmp}/pycar_fw
python3 "$ROOT/tools/minify.py" "$ROOT/firmware/main.py" -o "$MIN.main.py"
python3 "$ROOT/tools/minify.py" "$ROOT/firmware/extra.py" -o "$MIN.extra.py"
"$MPREMOTE" connect "$PORT" cp "$MIN.extra.py" :extra.py
echo "extra.py（已瘦身）-> 板子"

if [ -f "$ROOT/firmware/secrets.py" ]; then
  "$MPREMOTE" connect "$PORT" cp "$ROOT/firmware/secrets.py" :secrets.py
  echo "secrets.py -> 板子"
else
  echo "提示：没有 firmware/secrets.py，板子会直接进入热点模式（见 secrets.example.py）"
fi

"$MPREMOTE" connect "$PORT" cp "$MIN.main.py" :main.py
echo "main.py（已瘦身）-> 板子"
echo "复位：$MPREMOTE connect $PORT exec 'import machine; machine.reset()'"
