# extra.py — 安全/自主行驶：桌边保护、红外急停、巡线
#
# 单独成一个文件不是为了模块化，是为了内存：ESP32 开机编译 main.py 时堆只剩
# 几 KB，往里再加 2KB 代码就会 MemoryError: memory allocation failed。拆成两个
# 文件后各编各的，峰值立刻降下来（运行时堆还有 60KB 空闲）。
import os
import time
from machine import Pin

CLIFF_MS = 1500          # 「刚见过浅色地面」的有效期，防深色地毯误判
LINE_DUTY = 520          # 巡线基础占空比（>500 才走堵转保护）
LINE_SIGN = 1            # 纠偏方向反了就改 -1
cliff_on = cliff_lock = line_on = ir_on = False
line_err = -9            # 巡线偏差 -2(左)..2(右)，-9 = 没在巡线
ir_n = 0                 # 红外下降沿计数（中断里只加）
ir_hit = light = cliff_t = line_t = ir_t = 0
cc = lost = 0
car = stop = alarm = lr = None


def init(c, s, a, f):
    """由 main.py 在启动时调用：注入车对象和停车/报警/差速回调"""
    global car, stop, alarm, lr
    car, stop, alarm, lr = c, s, a, f

    def edge(p):
        global ir_n
        ir_n += 1

    try:
        car.IR.irq(edge, Pin.IRQ_FALLING)
    except Exception:
        pass


def page(conn):
    """把闪存里的 page.html 分块写给浏览器。

    不要整份读进来拼成一个响应：运行时堆很紧，实测连 2.4KB 的连续块都会
    MemoryError（页面变成 0 字节）。512B 一块地搬，常驻内存只要一个小缓冲。
    """
    try:
        size = os.stat('page.html')[6]
        head = ('HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n'
                'Content-Length: %d\r\nCache-Control: no-store\r\n'
                'Connection: close\r\n\r\n' % size)
        conn.write(head.encode())
        f = open('page.html', 'rb')
        while True:
            chunk = f.read(512)
            if not chunk:
                break
            conn.write(chunk)
        f.close()
    except Exception as e:
        print('page err', repr(e))
        body = '<h1>pyCar</h1><p>缺少 page.html</p>'
        conn.write(('HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n'
                    'Content-Length: %d\r\nConnection: close\r\n\r\n' % len(body)).encode()
                   + body.encode())
    try:
        time.sleep_ms(5)
        conn.close()
    except Exception:
        pass


def toggle(name, val):
    global cliff_on, cliff_lock, ir_on, ir_n, line_on, line_err, light
    if name == 'cliff':
        cliff_on = bool(val)
        cliff_lock = False
        light = time.ticks_ms()
        return '桌边保护 ' + ('开' if cliff_on else '关')
    if name == 'ir':
        ir_on = bool(val)
        ir_n = 0
        return '红外急停 ' + ('开' if ir_on else '关')
    line_on = bool(val)
    line_err = -9
    light = time.ticks_ms()
    return '巡线 ' + ('开' if line_on else '关')


def tick(now, moving, gear, wait):
    """主循环每圈调用；返回 'cliff'/'ir'/'line' 表示刚触发的停车事件"""
    global light, cliff_t, cc, cliff_lock, line_t, line_err, lost, ir_t, ir_n, ir_hit, line_on
    # 桌边：五路同时失去反射（1.5s 内还见过浅色地面）→ 悬空，硬停并锁住
    if cliff_on and not cliff_lock and moving and time.ticks_diff(now, cliff_t) >= 25:
        cliff_t = now
        if 1 in (car.T1(), car.T2(), car.T3(), car.T4(), car.T5()):
            light = now
            cc = 0
        elif time.ticks_diff(now, light) < CLIFF_MS:
            cc += 1
            if cc > 1:
                cliff_lock = True
                stop()
                alarm(2)
                return 'cliff'
    # 巡线：30ms 一片，按五路加权偏差做左右差速；避障等待时暂停
    if line_on:
        if not moving or gear in ('P', 'N'):
            line_on = False
        elif not wait and time.ticks_diff(now, line_t) >= 30:
            line_t = now
            s = (car.T1(), car.T2(), car.T3(), car.T4(), car.T5())
            sm = c = 0
            for i in range(5):
                if not s[i]:
                    sm += i - 2
                    c += 1
            if c:
                line_err = sm / c
                lost = 0
                d = int(line_err * 130) * LINE_SIGN
                lr(max(0, min(1023, LINE_DUTY + d)),
                   max(0, min(1023, LINE_DUTY - d)))
            else:
                lost += 1
                if lost > 20:
                    line_on = False
                    stop()
                    return 'line'
    # 红外：NEC 一帧 30+ 个下降沿，100ms 里数到 8 个就算按下了遥控器
    if ir_on and time.ticks_diff(now, ir_t) >= 100:
        ir_t = now
        n = ir_n
        ir_n = 0
        if n >= 8 and time.ticks_diff(now, ir_hit) > 700:
            ir_hit = now
            stop()
            return 'ir'
    return None
