# car-agent / pyCar 车载固件 v3 — Tesla 座舱
# 板子连上路由器后跑一个迷你 HTTP 服务，手机/电脑浏览器打开板子的 IP 就能开车
# 用法: ./tools/flash.sh（main.py + page.html + secrets.py）
# 板子自带的手机页面在 page.html（闪存文件，不占内存），改完要一起烧
#
# v3 在 v2 基础上加了「驾驶」这一层：
#   - 档位 P/R/N/D（R 档时前进键=后退，和 Tesla 一样）
#   - 油门斜坡：占空比按 20ms 一档爬升，起步不窜、松手不点头
#   - 单踏板模式：松手不硬停，回馈减速滑行到停（非单踏板则立即停）
#   - 自动辅助驾驶：前方太近自动减速停车，障碍让开（> 35cm）自动继续，按住 W 即可
#   - 哨兵模式：停车后持续测距，有人/物靠近就闪灯报警
#   - 鸣笛：板子没有蜂鸣器，灯闪 + 状态位，声音由浏览器发出
#   - 车速三档：舒适 / 标准 / 极速（最大占空比和斜坡都不同）
#
# 保留 v2 的两个关键修复：
#   1. 浏览器一次请求头有 500~800 字节，必须读到 \r\n\r\n 为止，否则 close() 触发 RST
#   2. 单线程 accept 循环里任何 sleep 都会卡住 HTTP，长动作必须拆成状态机
import socket
import time
import network
import json
import machine
from machine import Pin, PWM, SoftI2C
from ssd1306 import SSD1306_I2C
from car import CAR
import car as car_mod      # 为了直接读码盘原始计数 count1

# ===== 网络配置 =====
# 真实凭据放在 secrets.py（不进版本库，见 secrets.example.py）。
# 板子上没有 secrets.py 时退化为纯热点模式，不会崩。
try:
    from secrets import WIFI_SSID as SSID, WIFI_PASSWORD as PASSWORD
except ImportError:
    SSID = ''
    PASSWORD = ''

# 车速档位： (最大占空比, 每 20ms 加速步长, 每 20ms 减速步长)
SPEED_MODES = {
    1: (620, 40, 55),      # 舒适
    2: (820, 58, 72),      # 标准
    3: (1023, 85, 105),    # 极速
}
MODE_NAMES = {1: '舒适', 2: '标准', 3: '极速'}
MOVE_MS = 400      # /c/ 一次性脉冲走多久

AP_SSID = 'pyCar'        # 连不上路由器时，板子自建热点（2.4G，电脑/手机可以直接连）
AP_PASSWORD = 'pycar1234'

car = CAR()

# 电机 PWM 从出厂 car.py 的 1kHz 提到 20kHz，两个问题一起解决：
#   1) 1kHz 正好在人耳最敏感的频段，半占空比跑起来电机会持续「嗡——」；
#   2) 1kHz 的开关噪声会串进超声波回波，导致读数乱跳（-1 / 跳远）。
# 实测 20kHz 下电机全速时超声波读数完全干净，所以测距时也不用再给电机断电了。
MOTOR_PWM_HZ = 20000
for _pin_no in (14, 15, 16, 17, 18, 19, 21, 22):
    _p = PWM(Pin(_pin_no), freq=MOTOR_PWM_HZ, duty=0)
    if _pin_no == 14:
        car.M1_P = _p
    elif _pin_no == 15:
        car.M1_N = _p
    elif _pin_no == 16:
        car.M2_P = _p
    elif _pin_no == 17:
        car.M2_N = _p
    elif _pin_no == 18:
        car.M3_P = _p
    elif _pin_no == 19:
        car.M3_N = _p
    elif _pin_no == 21:
        car.M4_P = _p
    else:
        car.M4_N = _p

car.stop()
car.light_off()

# pyCar 没有电量计，只能用「本次上电以来的用电量」估算 + 复位原因判断有没有掉电
BOOT_MS = time.ticks_ms()
BATT_MAH = 2200          # 18650 容量
IDLE_MA = 100            # WiFi + 板载外设的静态电流估算
MOTOR_MA = 800           # 四路电机同时运行的电流估算
motor_ms = 0
ncmd = 0
wlan_sta = network.WLAN(network.STA_IF)

# ===== 测速：码盘每个计数 = 0.188m/20 = 9.4mm =====
COUNT_M = 0.188 / 20.0          # 每个计数对应的米数
SPEED_WIN_MS = 800
speed_cms = 0
speed_hist = []                 # [(ticks_ms, count1), ...]


def update_speed():
    global speed_cms
    now = time.ticks_ms()
    c = car_mod.count1
    if speed_hist and time.ticks_diff(now, speed_hist[-1][0]) < 150:
        return
    speed_hist.append((now, c))
    while len(speed_hist) > 2 and time.ticks_diff(now, speed_hist[0][0]) > SPEED_WIN_MS:
        speed_hist.pop(0)
    if len(speed_hist) < 2:
        return
    dt = time.ticks_diff(now, speed_hist[0][0])
    if dt <= 0:
        return
    dc = c - speed_hist[0][1]
    speed_cms = int(dc * COUNT_M * 1000.0 / dt * 100.0)   # cm/s


try:
    _rc = machine.reset_cause()
    _names = {}
    for _n in ('PWRON_RESET', 'HARD_RESET', 'WDT_RESET', 'DEEPSLEEP_RESET',
               'SOFT_RESET', 'BROWNOUT_RESET'):
        _v = getattr(machine, _n, None)
        if _v is not None:
            _names[_v] = _n
    RESET_CAUSE = _names.get(_rc, str(_rc))
except Exception:
    RESET_CAUSE = 'unknown'

i2c = SoftI2C(sda=Pin(25), scl=Pin(23))
oled = SSD1306_I2C(128, 64, i2c, addr=0x3c)


_oled_ms = 0


def show_line(s, y=0):
    global _oled_ms
    t0 = time.ticks_ms()
    oled.fill_rect(0, y, 128, 8, 0)
    oled.text(s, 0, y)
    oled.show()
    _oled_ms += time.ticks_diff(time.ticks_ms(), t0)


# 这台车的四个电机引线是整体接反的（红黑对调），所以「逻辑方向」和「实际通电方向」要镜像。
# 翻转放在板子端做，避障才能按真正的「向前」判断。
INVERT_MOTORS = True
MIRROR = {'f': 'b', 'b': 'f', 'l': 'r', 'r': 'l', 'fl': 'fr', 'fr': 'fl'}

DIRS = {
    'f':  (1, 0, 1, 0, 1, 0, 1, 0),
    'b':  (0, 1, 0, 1, 0, 1, 0, 1),
    'l':  (0, 1, 1, 0, 1, 0, 0, 1),
    'r':  (1, 0, 0, 1, 0, 1, 1, 0),
    'fl': (0, 0, 1, 0, 1, 0, 0, 0),
    'fr': (1, 0, 0, 0, 0, 0, 1, 0),
}
NAMES = {'f': '前进', 'b': '后退', 'l': '左转', 'r': '右转',
         'fl': '左前', 'fr': '右前', 'none': '停止', 'on': '车灯开', 'off': '车灯关',
         'horn': '鸣笛'}

# ===== 驾驶状态 =====
gear = 'P'              # P / R / N / D
speed_mode = 2          # 1 舒适 / 2 标准 / 3 极速
onepedal = True         # 单踏板（松手回馈滑行）
autopilot = True        # 自动辅助驾驶（自动刹停 + 让开后自动继续）
sentry = False          # 哨兵模式
light_on = False

cur_dir = None          # 当前逻辑方向
moving = False          # 电机是否通电中（含回馈滑行）
coasting = False        # 单踏板松手后的滑行减速
cur_duty = 0            # 当前实际占空比
target_duty = 0         # 油门目标占空比
move_started = 0
last_keepalive = 0
HOLD_TIMEOUT_MS = 1200
FWD = ('f', 'fl', 'fr')

auto_wait_dir = None    # 自动辅助驾驶：被障碍拦下时记住想走的方向
last_alert_dir = None

# 掉头：原地转向，靠码盘里程闭环（轮子走过 π·轮距/2 就是 180°）
UTURN_M = 0.37
uturn_from = None
uturn_t = 0
sentry_hits = 0
sentry_cooldown = 0

# ===== 安全/自主：桌边保护、红外急停、巡线 =====
CLIFF_MS = 1500          # 「刚见过浅色地面」的有效期，防深色地面误判
LINE_DUTY = 520          # 巡线基础占空比（>500 才走堵转保护）
LINE_SIGN = 1            # 纠偏方向反了就改 -1
cliff_on = cliff_lock = line_on = ir_on = False
line_err = -9            # 巡线偏差 -2(左)..2(右)，-9 = 没在巡线
ir_n = 0                 # 红外下降沿计数（中断里只加）
ir_hit_ms = last_light_ms = last_cliff_ms = last_line = last_ir = 0
cliff_cnt = line_lost = 0


def ir_edge(p):
    global ir_n
    ir_n += 1


try:
    car.IR.irq(ir_edge, Pin.IRQ_FALLING)
except Exception:
    pass


def apply_lr(dl, dr):
    # 电机 1/4 在右、2/3 在左（由 l/r/fl/fr 的引脚组合反推）；逻辑前进 = 物理倒
    pins = (car.M1_P, car.M1_N, car.M2_P, car.M2_N,
            car.M3_P, car.M3_N, car.M4_P, car.M4_N)
    for i in range(8):
        pins[i].duty((dl if 1 <= (i >> 1) <= 2 else dr)
                     if (i & 1) == INVERT_MOTORS else 0)

# 反向档位：R 档时「前进键」就是后退，与真车一致
GEAR_MAP_R = {'f': 'b', 'b': 'b'}


def gear_dir(name):
    if gear == 'R':
        return GEAR_MAP_R.get(name, name)
    return name


def apply(duty):
    """按当前逻辑方向把占空比写到电机上（处理接线反相）"""
    if cur_dir is None:
        return
    phys = MIRROR[cur_dir] if INVERT_MOTORS else cur_dir
    pins = (car.M1_P, car.M1_N, car.M2_P, car.M2_N,
            car.M3_P, car.M3_N, car.M4_P, car.M4_N)
    for pin, s in zip(pins, DIRS[phys]):
        pin.duty(duty if s else 0)


def stop_moving():
    global moving, motor_ms, cur_dir, target_duty, cur_duty, coasting, auto_wait_dir
    global last_good, last_good_ms, near_cnt, far_cnt
    near_cnt = 0
    far_cnt = 0
    if moving:
        motor_ms += time.ticks_diff(time.ticks_ms(), move_started)
    moving = False
    coasting = False
    target_duty = 0
    cur_duty = 0
    cur_dir = None
    auto_wait_dir = None
    last_good = -1          # 停车后旧读数作废，下一次起步按新读数来
    last_good_ms = 0
    car.stop()


def start_dir(name):
    global moving, move_started, last_keepalive, cur_dir, target_duty
    now = time.ticks_ms()
    if not moving:
        move_started = now
    moving = True
    coasting = False
    cur_dir = name
    target_duty = SPEED_MODES[speed_mode][0]
    last_keepalive = now


def release():
    """松手：单踏板滑行减速，否则立刻停"""
    global target_duty, coasting, last_keepalive
    if onepedal and moving and cur_duty > 0:
        target_duty = 0
        coasting = True
        last_keepalive = time.ticks_ms()
        return '回馈滑行'
    stop_moving()
    return '停止'


def ramp_tick():
    """每 20ms 调一次：占空比按斜坡逼近目标值，速度才有推背感而不是开关感"""
    global cur_duty, moving, coasting, cur_dir
    if line_on or not moving or cur_dir is None:
        return
    up = SPEED_MODES[speed_mode][1]
    down = SPEED_MODES[speed_mode][2]
    if cur_duty < target_duty:
        cur_duty = min(target_duty, cur_duty + up)
    elif cur_duty > target_duty:
        cur_duty = max(target_duty, cur_duty - down)
    apply(cur_duty)
    if target_duty == 0 and cur_duty == 0:
        car.stop()
        moving = False
        coasting = False
        cur_dir = None


# ===== 超声波避障 =====
# 电机全速时超声波的读数会间歇性出错（跳远、丢回波），直接拿来做刹车会撞墙。
# 这里做三件事：坏读过滤、近距离丢回波按「更近」处理、码盘堵转兜底。
ULTRASONIC_CM = 28
NEAR_LOST_CM = 80        # 上一次有效距离小于这个值，再丢回波就按「障碍更近」处理
blocked = False          # 硬锁（未开自动辅助驾驶时）
last_dist = -1
last_good = -1
last_good_ms = 0
dist_est = -1
alert_until = 0


def distance_cm(timeout_ms=32):
    """带超时保护的超声波测距：量程约 5m，超出量程或无回波返回 -1"""
    car.trig.value(0)
    time.sleep_us(5)
    car.trig.value(1)
    time.sleep_us(20)          # 官方例程就是 20us，10us 在供电波动时会丢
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


def read_distance():
    """直接测。

    20kHz PWM 下电机对超声波没有干扰（实测全速时读数稳定在 ±1cm），
    所以不需要给电机断电——断电反而会在 9Hz 上造成一顿一顿的抖动和异响。
    注意不要连打：HC-SR04 两次测量至少要隔 60ms。
    """
    return distance_cm()


def update_distance():
    """带坏读过滤的距离估计。

    前进中距离只会变小：突然跳远超过「车速×时间 + 20cm」就判定为坏读，沿用上一次。
    近距离（< NEAR_LOST_CM）丢回波时，按车速外推继续逼近 —— 宁可早停也不能当成开阔。
    """
    global last_dist, last_good, last_good_ms, dist_est
    now = time.ticks_ms()
    d = read_distance()
    fwd_moving = moving and cur_dir in FWD
    if d > 0:
        if fwd_moving and last_good > 0 and time.ticks_diff(now, last_good_ms) < 1200:
            dt = time.ticks_diff(now, last_good_ms) / 1000.0
            if dt > 0.6:
                dt = 0.6
            allow = int(speed_cms * dt) + 20
            # 前进中距离只能按车速缩短：突然跳远或跳近都是坏读（实测 57cm 会瞬间读成 8cm）
            if d > last_good + allow or d < last_good - allow:
                d = last_good
        last_good = d
        last_good_ms = now
        dist_est = d
    elif fwd_moving and 0 < last_good < NEAR_LOST_CM:
        age = time.ticks_diff(now, last_good_ms)
        if age < 1500:
            dist_est = last_good - int(speed_cms * age / 1000.0)
            if dist_est < 0:
                dist_est = 0
        else:
            dist_est = -1
    else:
        dist_est = -1
    last_dist = dist_est
    return dist_est


def alarm(times=4):
    """报警：车头灯频闪（板上没有蜂鸣器，声音由控制端发出）"""
    global alert_until
    alert_until = time.ticks_ms() + 4000
    for _ in range(times):
        car.light_on()
        time.sleep_ms(80)
        car.light_off()
        time.sleep_ms(80)


def auto_brake():
    """自动辅助驾驶：遇障立刻断电，记住想走的方向，障碍让开后自动继续。

    不做斜坡滑行 —— 实测从 820 占空比滑到 0 要多走 10~15cm，正好顶到障碍物。
    """
    global target_duty, cur_duty, auto_wait_dir, alert_until, wait_since
    if cur_dir is not None and cur_dir in FWD:
        auto_wait_dir = cur_dir
    target_duty = 0
    cur_duty = 0
    car.stop()
    wait_since = time.ticks_ms()
    alert_until = time.ticks_ms() + 1500


near_cnt = 0    # 连续「太近」的次数
far_cnt = 0     # 连续「让开了」的次数
wait_since = 0


def check_obstacle():
    """运动中（或自动等待中）被调用，返回过滤后的距离。

    运动中的超声偶尔会抽风：实测同一位置能读出 41 / 14 / 37 三个值。
    所以刹停要连续两次确认（<15cm 则一次就够），解锁要连续三次确认。
    """
    global blocked, last_dist, auto_wait_dir, near_cnt, far_cnt
    d = update_distance()
    if d <= 0:
        return 0
    if auto_wait_dir is not None:
        # 等待让行：刹停后 1.2s 内不采信任何读数（贴墙时超声全是乱码），
        # 之后连续 5 次确认让开到 40cm 外才自己继续；松手再按也能接管。
        now = time.ticks_ms()
        if time.ticks_diff(now, wait_since) < 1200:
            far_cnt = 0
        elif d > ULTRASONIC_CM + 15:
            far_cnt += 1
            if far_cnt >= 5:
                auto_wait_dir = None
                far_cnt = 0
        else:
            far_cnt = 0
        return d
    if cur_dir in FWD:
        if d < 20:
            near_cnt = 2
        elif d < ULTRASONIC_CM:
            near_cnt += 1
        else:
            near_cnt = 0
        if near_cnt >= 2:
            near_cnt = 0
            if autopilot:
                auto_brake()
            else:
                stop_moving()
                blocked = True
                alarm()
            return d
    elif blocked:
        if d > ULTRASONIC_CM + 10:
            far_cnt += 1
            if far_cnt >= 3:
                blocked = False
                far_cnt = 0
        else:
            far_cnt = 0
    return d


def sentry_check():
    """哨兵模式：停车后有人靠近就闪灯记录"""
    global sentry_hits, sentry_cooldown
    now = time.ticks_ms()
    if time.ticks_diff(now, sentry_cooldown) < 0:
        return
    d = distance_cm()
    global last_dist
    last_dist = d
    if 0 < d < 30:
        sentry_hits += 1
        sentry_cooldown = now + 6000
        alarm(3)


def hold(name):
    """持续运动指令：按键按下时调用，立刻返回，电机保持转动"""
    global ncmd, blocked, auto_wait_dir, sentry, uturn_from, line_on
    ncmd += 1
    uturn_from = None
    if name in ('on', 'off'):
        if name == 'on':
            car.light_on()
            globals()['light_on'] = True
            return '车灯开'
        car.light_off()
        globals()['light_on'] = False
        return '车灯关'
    if name == 'horn':
        alarm(3)
        return '鸣笛'
    if name == 'hb':
        # 远光灯：按住亮，松手由 hboff 关掉（不影响正在进行的行驶指令）
        car.light_on()
        globals()['light_on'] = True
        return '远光灯'
    if name == 'hboff':
        car.light_off()
        globals()['light_on'] = False
        return '远光关'
    if name == 'stop':
        # 紧急制动：单踏板模式下也是硬停
        blocked = False
        auto_wait_dir = None
        line_on = False
        stop_moving()
        return '紧急制动'
    if name in DIRS:
        name = gear_dir(name)
        line_on = False          # 手动开车 = 接管巡线
        if gear in ('P', 'N'):
            # 和真车一样：没挂行驶档不走，但自动帮你挂上（避免按了没反应）
            globals()['gear'] = 'D'   # P/N 时只自动挂 D：以前按一次后退就锁在 R，前进键也跟着倒车
        if blocked and name in FWD:
            return '障碍物，先停'
        if auto_wait_dir is not None:
            # 只在「还想往前」时等；打方向或后退表示接管，立刻取消等待
            if name in FWD:
                return '自动避障·等待让行'
            auto_wait_dir = None
        start_dir(name)
        return NAMES[name]
    # 停止 / 松手
    blocked = False
    auto_wait_dir = None
    line_on = False
    return release()


def cmd(name):
    """一次性脉冲指令（点按 / 网页上的链接用）"""
    global ncmd, motor_ms, line_on
    ncmd += 1
    if name in DIRS:
        name = gear_dir(name)
        line_on = False
        start_dir(name)
        motor_ms += MOVE_MS
        return NAMES[name]
    if name == 'on':
        car.light_on()
        globals()['light_on'] = True
        return '车灯开'
    if name == 'off':
        car.light_off()
        globals()['light_on'] = False
        return '车灯关'
    if name == 'hb':
        car.light_on()
        globals()['light_on'] = True
        return '远光灯'
    if name == 'hboff':
        car.light_off()
        globals()['light_on'] = False
        return '远光关'
    line_on = False
    stop_moving()
    return '停止'


def set_gear(g):
    global gear, blocked, auto_wait_dir, uturn_from, line_on
    if g not in ('P', 'R', 'N', 'D'):
        return '档位无效'
    uturn_from = None
    line_on = False
    gear = g
    if g in ('P', 'N'):
        stop_moving()
    blocked = False
    auto_wait_dir = None
    show_line('Gear ' + g, 16)
    return '档位 ' + g


def set_toggle(name, val):
    global onepedal, autopilot, sentry, blocked, auto_wait_dir
    global cliff_on, cliff_lock, ir_on, ir_n, line_on, line_err, last_light_ms, moving, cur_dir
    if name == 'cliff':
        cliff_on = bool(val)
        cliff_lock = False
        last_light_ms = time.ticks_ms()
        if not cliff_on:
            blocked = False
        return '桌边保护 ' + ('开' if cliff_on else '关')
    if name == 'ir':
        ir_on = bool(val)
        ir_n = 0
        return '红外急停 ' + ('开' if ir_on else '关')
    if name == 'line':
        line_on = bool(val)
        line_err = -9
        if line_on:
            globals()['gear'] = 'D'
            blocked = False
            auto_wait_dir = None
            moving = True
            cur_dir = 'f'
            last_light_ms = time.ticks_ms()
        else:
            stop_moving()
        return '巡线 ' + ('开' if line_on else '关')
    if name == 'onepedal':
        onepedal = bool(val)
        return '单踏板 ' + ('开' if onepedal else '关')
    if name == 'autopilot':
        autopilot = bool(val)
        if not autopilot:
            auto_wait_dir = None
        return '自动辅助驾驶 ' + ('开' if autopilot else '关')
    if name == 'sentry':
        sentry = bool(val)
        if sentry:
            stop_moving()
            blocked = False
            show_line('Sentry armed', 16)
        return '哨兵模式 ' + ('开' if sentry else '关')
    return '未知开关'


def set_mode(m):
    global speed_mode
    if m not in SPEED_MODES:
        return '档位无效'
    speed_mode = m
    show_line('Mode ' + MODE_NAMES[m], 16)
    return '车速 ' + MODE_NAMES[m]


def board_status():
    """给控制页用的状态：电量是估算的（硬件没有电量计）"""
    up_ms = time.ticks_diff(time.ticks_ms(), BOOT_MS)
    used_mah = (up_ms * IDLE_MA + motor_ms * (MOTOR_MA - IDLE_MA)) / 3600000.0
    pct = 100 - int(used_mah * 100 / BATT_MAH + 0.5)
    if pct < 0:
        pct = 0
    elif pct > 100:
        pct = 100
    try:
        rssi = wlan_sta.status('rssi')
    except Exception:
        rssi = 0
    odo_m = car_mod.count1 * COUNT_M
    # 剩余续航：用实际平均每米耗电推算，里程太短就返回 -1 表示未知
    if odo_m > 2 and used_mah > 0:
        remain_mah = pct * BATT_MAH / 100.0
        rng = int(remain_mah / (used_mah / odo_m))
        if rng > 9999:
            rng = 9999
    else:
        rng = -1
    return {
        'up': up_ms // 1000,
        'cmds': ncmd,
        'motor_s': motor_ms // 1000,
        'used_mah': int(used_mah),
        'batt': pct,
        'rssi': rssi,
        'reset': RESET_CAUSE,
        'ap': 1 if is_ap else 0,
        'ip': ip,
        'odo': car.getJourney(),
        'speed': speed_cms,
        'dist': int(last_dist),
        'blocked': 1 if blocked else 0,
        'alert': 1 if time.ticks_diff(alert_until, time.ticks_ms()) > 0 else 0,
        # 驾驶层
        'gear': gear,
        'mode': speed_mode,
        'duty': cur_duty,
        'target': target_duty,
        'onepedal': 1 if onepedal else 0,
        'au': 1 if autopilot else 0,
        'wait': 1 if auto_wait_dir is not None else 0,
        'uturn': 1 if uturn_from is not None else 0,
        'sentry': 1 if sentry else 0,
        'cliff': 1 if cliff_lock else 0,
        'cliffon': 1 if cliff_on else 0,
        'ir': 1 if ir_on else 0,
        'line': 1 if line_on else 0,
        'lv': line_err,
        'loops': loop_n,
        'oled_ms': _oled_ms,
        'meas_ms': meas_ms,
        'gap': max_gap,
        'hits': sentry_hits,
        'light': 1 if light_on else 0,
        'sens': [car.T1(), car.T2(), car.T3(), car.T4(), car.T5()],
        'range': rng,
    }





def read_request(conn):
    """读到请求头结束（空行）为止，避免留下未读字节导致 close() 发 RST"""
    conn.settimeout(0.6)
    buf = b''
    while b'\r\n\r\n' not in buf and len(buf) < 2048:
        try:
            chunk = conn.recv(512)
        except OSError:
            break
        if not chunk:
            break
        buf += chunk
    # 头部之后如果再有多余字节（极少见），一并读掉。
    # 这里必须用非阻塞：settimeout(0.02) 在这套固件上会实际等 ~200ms，
    # 每个请求白卡一次，主循环直接掉到 50 圈/秒，避障和斜坡全被拖慢。
    try:
        conn.setblocking(False)
        while True:
            try:
                chunk = conn.recv(512)
            except OSError:
                break
            if not chunk:
                break
        conn.settimeout(0.6)
    except Exception:
        pass
    return buf.decode()


def reply(conn, code, ctype, body):
    b = body.encode()
    head = ('HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n'
            'Cache-Control: no-store\r\nConnection: close\r\n\r\n' % (code, ctype, len(b)))
    # 头和内容必须一次 write 出去：分两次写会触发 TCP 延迟 ACK，
    # 板子会在第二次 write 上被卡 ~200ms，整个主循环（斜坡、避障）都跟着停摆。
    try:
        conn.write(head.encode() + b)
    except Exception:
        pass        # 浏览器刷新/关标签会中途断开，写失败不能让主循环挂掉
    try:
        time.sleep_ms(5)
        conn.close()
    except Exception:
        pass


def wifi_connect():
    """先试连路由器；失败就自建热点，返回 (ip, 是否为热点模式)"""
    wlan = network.WLAN(network.STA_IF)
    # 清掉上一次连接残留的状态，否则 scan/connect 会卡在 connecting
    try:
        wlan.disconnect()
    except Exception:
        pass
    wlan.active(False)
    time.sleep_ms(200)
    wlan.active(True)
    if SSID:                      # 没有 secrets.py 就跳过 STA，直接走热点
        oled.fill(0)
        oled.text('WiFi ' + SSID[:10], 0, 0)
        oled.show()
        try:
            wlan.connect(SSID, PASSWORD)
        except Exception:
            pass
        for i in range(30):
            if wlan.isconnected():
                break
            time.sleep_ms(500)
    if wlan.isconnected():
        ip = wlan.ifconfig()[0]
        oled.fill(0)
        oled.text('WiFi OK', 0, 0)
        oled.text(ip, 0, 16)
        oled.text('open in browser', 0, 40)
        oled.show()
        print('wifi ok, ip', ip)
        return ip, False

    # 回退：自建热点
    print('sta connect failed, starting AP')
    ap = network.WLAN(network.AP_IF)
    ap.active(True)
    ap.config(essid=AP_SSID, password=AP_PASSWORD)
    ap_ip = ap.ifconfig()[0]
    oled.fill(0)
    oled.text('AP MODE', 0, 0)
    oled.text(AP_SSID, 0, 16)
    oled.text(ap_ip, 0, 32)
    oled.show()
    print('ap mode, ssid', AP_SSID, 'ip', ap_ip)
    return ap_ip, True


ip, is_ap = wifi_connect()

srv = socket.socket()
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(('', 80))
srv.listen(2)
# 用非阻塞 accept：settimeout(0.02) 在这套固件上实际会等 ~95ms，
# 主循环只有 10 圈/秒，斜坡和避障都会被拖垮。非阻塞 + 2ms 让出 CPU 才是真的快。
srv.setblocking(False)
print('http server on', ip, 'ap' if is_ap else 'sta')

show_line('Gear P', 16)
last = '等待指令'
last_ramp = 0
last_sonar = 0
last_sentry = 0
stall_since = 0
loop_n = 0
meas_ms = 0
max_gap = 0
last_loop = 0

# 看门狗：主循环一旦异常退出，4 秒后硬件复位。没有它的话循环挂了电机会
# 停在最后一档占空比上继续跑 —— 这是最危险的一种失败。
wdt = machine.WDT(timeout=4000)

while True:
    wdt.feed()
    loop_n += 1
    now = time.ticks_ms()
    if last_loop:
        _g = time.ticks_diff(now, last_loop)
        if _g > max_gap:
            max_gap = _g
    last_loop = now
    update_speed()
    if uturn_from is not None:
        last_keepalive = now
        if (abs(car_mod.count1 - uturn_from) * COUNT_M >= UTURN_M
                or time.ticks_diff(now, uturn_t) > 3000):
            uturn_from = None
            stop_moving()

    # 桌边保护：五路同时失去反射（1.5s 内还见过浅色地面）→ 悬空，硬停并锁住
    if cliff_on and not cliff_lock and moving and time.ticks_diff(now, last_cliff_ms) >= 25:
        last_cliff_ms = now
        if 1 in (car.T1(), car.T2(), car.T3(), car.T4(), car.T5()):
            last_light_ms = now
            cliff_cnt = 0
        elif time.ticks_diff(now, last_light_ms) < CLIFF_MS:
            cliff_cnt += 1
            if cliff_cnt > 1:
                cliff_lock = True
                stop_moving()
                alarm(2)
                last = '桌边悬空，已停车'
                show_line(last, 32)
                print('cliff -> stop')

    # 巡线：30ms 一片，按五路加权偏差做左右差速；丢线 600ms 就停
    if line_on:
        if not moving or gear in ('P', 'N'):
            line_on = False
        else:
            last_keepalive = now
            if auto_wait_dir is None and time.ticks_diff(now, last_line) >= 30:
                last_line = now
                s = (car.T1(), car.T2(), car.T3(), car.T4(), car.T5())
                sm = c = 0
                for i in range(5):
                    if not s[i]:
                        sm += i - 2
                        c += 1
                if c:
                    line_err = sm / c
                    line_lost = 0
                    cur_duty = LINE_DUTY
                    d = int(line_err * 130) * LINE_SIGN
                    apply_lr(max(0, min(1023, LINE_DUTY + d)),
                             max(0, min(1023, LINE_DUTY - d)))
                else:
                    line_lost += 1
                    if line_lost > 20:
                        line_on = False
                        stop_moving()
                        last = '巡线丢失，已停车'
                        show_line(last, 32)

    # 红外急停：NEC 一帧 30+ 个下降沿，100ms 里数到 8 个就算按下了遥控器
    if ir_on and time.ticks_diff(now, last_ir) >= 100:
        last_ir = now
        n = ir_n
        ir_n = 0
        if n >= 8 and time.ticks_diff(now, ir_hit_ms) > 700:
            ir_hit_ms = now
            auto_wait_dir = None
            stop_moving()
            blocked = True
            alarm(2)
            last = '红外急停'
            show_line(last, 32)
            print('ir -> stop')

    # 油门斜坡（20ms 一档）
    if time.ticks_diff(now, last_ramp) >= 20:
        last_ramp = now
        ramp_tick()

    # 堵转兜底：占空比不低但码盘不动 = 顶住东西了（超声波漏检时的最后一道保险）
    if moving and cur_dir in FWD and cur_duty > 500 and speed_cms <= 1:
        if not stall_since:
            stall_since = now
        elif time.ticks_diff(now, stall_since) > 1100:
            if autopilot:
                auto_brake()
            else:
                stop_moving()
                blocked = True
                alarm()
            last = '堵转停车'
            show_line(last, 32)
            print('stall -> stop')
            stall_since = 0
    else:
        stall_since = 0

    # 运动中每 110ms 测一次前方
    if (moving or auto_wait_dir is not None) and time.ticks_diff(now, last_sonar) >= 110:
        last_sonar = now
        _mt = time.ticks_ms()
        _d = check_obstacle()
        meas_ms += time.ticks_diff(time.ticks_ms(), _mt)
        if _d and _d < ULTRASONIC_CM:
            last = ('等待让行 %d cm' if auto_wait_dir is not None else '障碍 %d cm') % int(_d)
            show_line(last, 32)

    # 哨兵：停车时每 400ms 扫一次
    if sentry and not moving and time.ticks_diff(now, last_sentry) >= 400:
        last_sentry = now
        sentry_check()

    # 断线保护：客户端不更新心跳就自动停车，避免车失控跑掉
    if moving and time.ticks_diff(now, last_keepalive) > HOLD_TIMEOUT_MS:
        stop_moving()
        last = '超时停车'
        show_line(last, 32)
        print('hold timeout -> stop')

    try:
        conn, addr = srv.accept()
    except OSError:
        time.sleep_ms(2)
        continue
    if conn is None:
        time.sleep_ms(2)
        continue
    try:
        conn.setsockopt(socket.IPPROTO_TCP, 1, 1)   # TCP_NODELAY，小响应立刻发出
    except Exception:
        pass
    try:
        req = read_request(conn)
    except Exception:
        req = ''
    try:
        line = req.split('\r\n')[0]
        path = line.split(' ')[1] if ' ' in line else '/'
        path = path.split('?')[0]
    except Exception:
        path = '/'

    if path == '/favicon.ico':
        reply(conn, '204 No Content', 'text/plain', '')
    elif path == '/status':
        reply(conn, '200 OK', 'application/json', json.dumps(board_status()))
    elif path.startswith('/c/'):
        name = path[3:]
        last = cmd(name)
        show_line(last, 32)
        print('cmd', name, '->', last)
        reply(conn, '200 OK', 'text/plain; charset=utf-8', last)
    elif path.startswith('/m/'):
        # 持续运动：立刻返回，电机一直转到收到 none 或超时
        name = path[3:]
        last = hold(name)
        show_line(last, 32)
        print('hold', name, '->', last)
        reply(conn, '200 OK', 'text/plain; charset=utf-8', last)
    elif path.startswith('/u'):
        line_on = False
        if gear in ('P', 'N'):
            globals()['gear'] = 'D'
        uturn_from = car_mod.count1
        uturn_t = now
        start_dir('r' if path[2:3] == 'r' else 'l')
        reply(conn, '200 OK', 'text/plain; charset=utf-8', '掉头中')
    elif path.startswith('/g/'):
        last = set_gear(path[3:4].upper())
        reply(conn, '200 OK', 'text/plain; charset=utf-8', last)
    elif path.startswith('/v/'):
        try:
            last = set_mode(int(path[3:4]))
        except Exception:
            last = '档位无效'
        reply(conn, '200 OK', 'text/plain; charset=utf-8', last)
    elif path.startswith('/t/'):
        parts = path[3:].split('/')
        try:
            last = set_toggle(parts[0], int(parts[1]) if len(parts) > 1 else 1)
        except Exception:
            last = '参数错误'
        reply(conn, '200 OK', 'text/plain; charset=utf-8', last)
    elif path == '/':
        # 页面放在闪存里的 page.html，不常驻内存（ESP32 的堆很紧）
        try:
            f = open('page.html')
            page = f.read()
            f.close()
        except Exception:
            page = '<h1>pyCar</h1><p>缺少 page.html</p>'
        reply(conn, '200 OK', 'text/html; charset=utf-8', page.replace('__LAST__', last))
    else:
        reply(conn, '404 Not Found', 'text/plain', 'not found')
