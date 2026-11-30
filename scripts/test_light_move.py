# 车头灯闪 3 次 / 前进 300ms / 闪 3 次 / 后退 300ms / 闪 3 次
# 运行: .venv/bin/mpremote connect /dev/cu.usbserial-0001 run test_light_move.py
import time
from car import CAR

car = CAR()
time.sleep_ms(300)
car.stop()
car.light_off()
time.sleep_ms(300)

def blink(n=3, on_ms=200, off_ms=200):
    for _ in range(n):
        car.light_on()
        time.sleep_ms(on_ms)
        car.light_off()
        time.sleep_ms(off_ms)
    print('light x%d done ->' % n, car.getJourney(), 'm')

blink(3)

car.forward()
time.sleep_ms(300)
car.stop()
print('forward 300ms ->', car.getJourney(), 'm')
time.sleep_ms(500)

blink(3)

car.backward()
time.sleep_ms(300)
car.stop()
print('backward 300ms ->', car.getJourney(), 'm')
time.sleep_ms(500)

blink(3)

car.light_off()
print('done')
