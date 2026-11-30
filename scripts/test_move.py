# 前进 / 后退定长脉冲测试
# 运行: .venv/bin/mpremote connect /dev/cu.usbserial-0001 run test_move.py
import time
from car import CAR

PULSE_MS = 300  # 每段脉冲时长，改这里即可

car = CAR()
time.sleep_ms(300)
car.stop()
time.sleep_ms(300)

for i in range(3):
    car.forward()
    time.sleep_ms(PULSE_MS)
    car.stop()
    print('forward %dms ->' % PULSE_MS, car.getJourney(), 'm')
    time.sleep_ms(1000)

    car.backward()
    time.sleep_ms(PULSE_MS)
    car.stop()
    print('backward %dms ->' % PULSE_MS, car.getJourney(), 'm')
    time.sleep_ms(1000)

print('done')
