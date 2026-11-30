# 超声波原始读数诊断：直接驱动 trig/echo，打印回波宽度
# 用法: .venv/bin/mpremote connect /dev/cu.usbserial-0001 run test_sonar.py
import time
from machine import Pin

trig = Pin(27, Pin.OUT)
echo = Pin(26, Pin.IN)

print('echo idle level =', echo.value())

got = 0
for i in range(15):
    trig.value(0)
    time.sleep_us(5)
    trig.value(1)
    time.sleep_us(10)
    trig.value(0)

    t0 = time.ticks_us()
    while echo.value() == 0:
        if time.ticks_diff(time.ticks_us(), t0) > 30000:
            break
    if echo.value() == 0:
        print(i, 'no rise (timeout 30ms)')
        time.sleep_ms(400)
        continue

    t1 = time.ticks_us()
    while echo.value() == 1:
        if time.ticks_diff(time.ticks_us(), t1) > 30000:
            break
    t2 = time.ticks_us()

    w = time.ticks_diff(t2, t1)
    if w > 0:
        got += 1
    print(i, 'width %5d us -> %6.1f cm' % (w, w / 58.0))
    time.sleep_ms(400)

print('done, valid echoes:', got, '/ 15')
