# pyCar 综合炫技测试
# 开机动画 -> 倒计时 -> 灯光/转向编排 -> 传感器 HUD -> 结束动画
# 运行: .venv/bin/mpremote connect /dev/cu.usbserial-0001 run demo_show.py
#
# 注意: 这块板子的 PWM 通道被 4 路电机占满了(共 8 路)，板上 LED 只能用软件 PWM 做呼吸灯
import time
from machine import Pin, SoftI2C
from ssd1306 import SSD1306_I2C
from car import CAR

car = CAR()
car.stop()
car.light_off()

led = Pin(2, Pin.OUT)                          # 板上 LED
led.value(0)
i2c = SoftI2C(sda=Pin(25), scl=Pin(23))
oled = SSD1306_I2C(128, 64, i2c, addr=0x3c)


def soft_pwm(duty, period_us=2000, cycles=20):
    """软件 PWM：duty 0~100，一个周期 2ms(500Hz)，跑 cycles 个周期"""
    hi = period_us * duty // 100
    lo = period_us - hi
    for _ in range(cycles):
        if hi:
            led.value(1)
            time.sleep_us(hi)
        if lo:
            led.value(0)
            time.sleep_us(lo)
    if duty == 0:
        led.value(0)


def breathe(ms=900, peak=100):
    """三角波呼吸，peak 为最大亮度百分比"""
    steps = max(1, ms // 40)
    for i in range(steps + 1):
        k = i / steps
        soft_pwm(int(peak * (1 - abs(2 * k - 1))))


def distance_cm(timeout_ms=30):
    """带超时保护的超声波测距，无回波返回 -1"""
    car.trig.value(0)
    time.sleep_us(5)
    car.trig.value(1)
    time.sleep_us(10)
    car.trig.value(0)
    t0 = time.ticks_ms()
    while car.echo.value() == 0:
        if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
            return -1
    ts = time.ticks_us()
    while car.echo.value() == 1:
        if time.ticks_diff(time.ticks_ms(), t0) > timeout_ms:
            return -1
    return time.ticks_diff(time.ticks_us(), ts) / 58


def progress(label, ms=1200):
    """进度条 + 呼吸灯"""
    oled.fill(0)
    oled.text(label, 0, 2)
    steps = 30
    for i in range(steps + 1):
        oled.rect(4, 24, 120, 10, 1)
        oled.fill_rect(5, 25, int(118 * i / steps), 8, 1)
        oled.show()
        soft_pwm(int(100 * i / steps), cycles=10)
    led.value(0)
    time.sleep_ms(max(0, ms - steps * 20))


def splash():
    oled.fill(0)
    oled.text("01Studio", 28, 6)
    oled.text("p y C a r", 28, 22)
    # 从中间向两侧展开的横线
    for i in range(0, 64, 2):
        oled.hline(64 - i, 40, i * 2, 1)
        oled.show()
        time.sleep_ms(3)
    oled.text("SELF TEST", 32, 48)
    oled.show()
    breathe(700)
    car.light_on()
    time.sleep_ms(120)
    car.light_off()
    time.sleep_ms(80)
    car.light_on()
    time.sleep_ms(120)
    car.light_off()
    print('[1/5] splash ok')


def countdown():
    for n in ('3', '2', '1'):
        oled.fill(0)
        oled.text("GET READY", 28, 12)
        oled.text(n, 60, 28)
        oled.show()
        car.light_on()
        time.sleep_ms(500)
        car.light_off()
        time.sleep_ms(500)
    print('[2/5] countdown ok')


def strobe(n=3):
    for _ in range(n):
        car.light_on()
        time.sleep_ms(60)
        car.light_off()
        time.sleep_ms(60)


def dance():
    # 原地大幅转向，灯光打节拍
    for i in range(3):
        car.turn_left(1)
        strobe(2)
        time.sleep_ms(180)
        car.stop()
        time.sleep_ms(120)
        car.turn_right(1)
        strobe(2)
        time.sleep_ms(180)
        car.stop()
        time.sleep_ms(120)
    # 前后冲刺，车头灯常亮
    car.light_on()
    car.forward()
    time.sleep_ms(400)
    car.stop()
    time.sleep_ms(150)
    car.backward()
    time.sleep_ms(400)
    car.stop()
    car.light_off()
    print('[3/5] dance ok ->', car.getJourney(), 'm')


def hud(loops=22):
    for _ in range(loops):
        d = distance_cm()
        oled.fill(0)
        oled.text("pyCar HUD", 0, 0)
        if d < 0:
            oled.text("dist: --- cm", 0, 12)
        else:
            oled.text("dist:%3d cm" % int(d), 0, 12)
            oled.rect(0, 24, 122, 8, 1)
            oled.fill_rect(1, 25, int(min(d, 100) * 1.2), 6, 1)
        # 五路光电
        for i in range(5):
            v = (car.T1, car.T2, car.T3, car.T4, car.T5)[i]()
            x = 4 + i * 10
            if v == 0:
                oled.fill_rect(x, 38, 6, 6, 1)
            else:
                oled.rect(x, 38, 6, 6, 1)
        oled.text("ODO %s m" % car.getJourney(), 0, 52)
        oled.show()
        time.sleep_ms(80)
    print('[4/5] hud ok')


def finale():
    oled.fill(0)
    oled.text("ALL SYSTEMS OK", 8, 6)
    oled.fill_rect(34, 22, 8, 8, 1)
    oled.fill_rect(86, 22, 8, 8, 1)
    for x in range(38, 91):
        y = 44 + (x - 64) * (x - 64) // 300
        oled.pixel(x, y, 1)
        oled.pixel(x, y + 1, 1)
    oled.show()
    car.light_on()
    for _ in range(3):
        soft_pwm(100, cycles=30)
        time.sleep_ms(120)
        soft_pwm(0, cycles=5)
        time.sleep_ms(120)
    car.light_off()
    print('[5/5] finale ok')


splash()
countdown()
dance()
hud()
finale()

car.stop()
car.light_off()
led.value(0)
print('demo done, journey', car.getJourney(), 'm')
