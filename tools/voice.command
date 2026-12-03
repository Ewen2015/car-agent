#!/bin/bash
# 给面板的「语音」开关用：让 Terminal 去起 voice.sh。
# （预览服务器进程被 macOS 拦住麦克风，只有终端里的进程拿得到真音频。）
exec "$(cd "$(dirname "$0")" && pwd)/voice.sh"
