#!/usr/bin/env python3
"""把固件源码压成要烧到板子上的最小版本。

ESP32 开机时是把整个 main.py 读进内存再编译的，Heap 只有几十 KB 且容易碎片化：
31 KB 的源码就可能在 `MemoryError: memory allocation failed` 卡住（板子起不来）。
仓库里的源码要留着注释当文档，烧录时用这个脚本去掉注释、docstring 和空行，
一般能省 30% 左右，编译就不会顶到天花板。

用法：
    python3 tools/minify.py firmware/main.py -o /tmp/main_min.py
    python3 tools/minify.py firmware/main.py            # 打印到 stdout
"""
import sys

try:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('src')
    ap.add_argument('-o', '--out')
    args = ap.parse_args()
    src_path, out_path = args.src, args.out
except Exception:
    src_path = sys.argv[1]
    out_path = sys.argv[3] if len(sys.argv) > 3 and sys.argv[2] in ('-o', '--out') else None

with open(src_path, encoding='utf-8') as f:
    lines = f.read().splitlines()

out = []
in_doc = False
for line in lines:
    s = line.strip()
    if in_doc:
        if s.endswith('"""'):
            in_doc = False
        continue
    if not s or s.startswith('#'):
        continue
    if s.startswith('"""'):
        # 单行 docstring 直接丢掉；多行的进入吞掉模式
        if not (s.endswith('"""') and len(s) > 3):
            in_doc = True
        continue
    out.append(line)

text = '\n'.join(out) + '\n'
if out_path:
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(text)
else:
    sys.stdout.write(text)
