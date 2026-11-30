# car-agent

**把一辆玩具车变成 agent 在物理世界里的触点。**

> 目标不是做一辆遥控车，而是做一个 **car agent**：人和 agent 用自然语言交流，由 agent 决定去哪、怎么开，车是它在物理世界里的手和眼。这个仓库是它的 demo —— 先把"能被可靠控制、能被感知、撞不上东西"这件事做扎实，再把方向盘交给 agent。

目前是一辆 **01Studio pyCar**（ESP32 + MicroPython）：板子端跑一个 20ms 级的实时控制环和一个迷你 HTTP 服务，电脑端是一个 Tesla 风格的座舱界面，支持键盘驾驶、抬头显示、单踏板、自动避障和哨兵模式。

*English: a demo for a car agent — a teleop + safety platform for a MicroPython ESP32 car, with a deliberately small HTTP API designed to become an LLM tool interface.*

![座舱界面](docs/assets/cockpit.jpg)

---

## 演示里已经有的

**座舱（电脑端）**
- Tesla 风格仪表：档位 P/R/N/D、车速三档（舒适 / 标准 / 极速）、加速与回馈功率条、电池环与续航、实时距离与雷达弧
- 抬头显示（HUD）：投影到"风挡"上的大号车速、档位、电量、距障，带扫描线和镜像反光
- 单踏板（保持模式）：松手滑行回馈减速，空格才是硬制动
- 自动辅助驾驶：前方过近自动刹停，障碍让开后自动继续；等待中按方向键即为接管
- 哨兵模式：停车后持续测距，有人或物靠近就闪灯报警
- 远光灯按住亮、松手灭；鸣笛由浏览器发声（板子没有蜂鸣器）
- 键盘驾驶：按住持续走，500ms 心跳保活，断线 1.2 秒自动刹停

**车载固件（板子端）**
- 20ms 一片的电机斜坡，起步不窜、松手不点头
- 100Hz 控制环 + 看门狗 + 碰撞状态机，全部在单线程里跑，不阻塞 HTTP
- 超声波的跳变过滤、近距离丢回波外推、卡死检测
- 20kHz 电机 PWM：消除人耳可闻的啸叫，同时消除对超声波回波的干扰

## 系统架构

```mermaid
flowchart LR
    subgraph Host["电脑 / Agent 运行时"]
        UI["座舱界面<br/>control/local_ui.py<br/>键盘 · HUD · 状态轮询"]
        AG["（规划中）LLM Agent<br/>观察 → 决策 → 调用工具"]
    end

    subgraph Car["pyCar / ESP32"]
        HTTP["迷你 HTTP 服务 :80<br/>/status · /m/* · /c/*"]
        LOOP["实时控制环<br/>20ms 斜坡 · 看门狗<br/>避障状态机"]
        HW["电机 ×4 · 车头灯<br/>超声波 · 五路光电<br/>码盘 · OLED"]
    end

    UI -- "GET /status（380ms）" --> HTTP
    UI -- "GET /m/&lt;dir&gt;（500ms 心跳）" --> HTTP
    AG -. "同一套 HTTP 工具接口" .-> HTTP
    HTTP --> LOOP --> HW
    HW -. "距离 / 速度 / 里程" .-> LOOP
```

三层职责分得很开：

| 层 | 在哪 | 负责 | 不负责 |
|---|---|---|---|
| 固件 | 板子 | 电机斜坡、避障、看门狗、状态上报 | 界面、策略、规划 |
| 座舱 | 电脑 | 把驾驶意图翻译成 HTTP、可视化、声音 | 安全兜底（断线也能刹住） |
| Agent | 电脑（未来） | 目的地、路线、任务、与人对话 | 直接写 PWM |

安全兜底永远留在车端：即使电脑崩溃、WiFi 掉线、agent 发出错误指令，车也不会失控。

## 硬件

| | |
|---|---|
| 主控 | ESP32（Xtensa LX6 双核 240MHz，4MB Flash，520KB SRAM） |
| 固件 | MicroPython v1.15，出厂自带 `car.py` / `ssd1306.py` |
| 电机 | 四路直流减速电机，8 个 GPIO 做正反转，PWM 由 LEDC 输出 |
| 感知 | HC-SR04 超声波、五路光电（循迹）、单路码盘、红外接收 |
| 交互 | 128×64 OLED、车头灯、WiFi、CP2102 串口 |
| 电源 | 18650 锂电（**没有电量计**，面板电量是按用电量估算的） |

完整的引脚表、电气约束和那些"代码里看不出来"的坑见 [docs/hardware.md](docs/hardware.md)。

## 快速开始

### 1. 硬件

01Studio pyCar 套件，USB-C 数据线连电脑（Mac 免驱，串口是 `/dev/cu.usbserial-0001`），打开板上电源开关。超声波模块是 4 针直插，插到底即可。

### 2. 配置并烧录固件

```bash
cd firmware
cp secrets.example.py secrets.py   # 填 2.4G WiFi 名称和密码
cd ..
./tools/flash.sh                   # 烧 secrets.py + main.py
```

烧完复位或重新上电，OLED 会显示 IP。连不上路由器时板子会自建热点 `pyCar`（密码 `pycar1234`，地址 `192.168.4.1`）。

### 3. 启动座舱

```bash
CAR_URL=http://<板子 IP> python3 control/local_ui.py
# 打开 http://localhost:8765
```

默认端口 8765，可加参数改：`python3 control/local_ui.py 9000`。系统代理会拦断内网请求，脚本里已经强制绕过。

### 4. 开

| 键 | 功能 |
|---|---|
| `W` `S` `A` `D` / 方向键 | 前进 / 后退 / 左转 / 右转（按住持续） |
| `Q` `E` | 左前 / 右前 |
| `空格` / `X` | 紧急制动 |
| `F`（按住） | 远光灯，松手熄灭 |
| `J` | 鸣笛 |
| `L` `K` | 开 / 关车头灯 |
| `P` `O` `G` | 辅助驾驶 / 单踏板 / 哨兵模式 |
| `1` `2` `3` | 舒适 / 标准 / 极速 |
| `H` | 抬头显示（再按或点风挡关闭） |

## HTTP 接口

板子端是一个极小的 REST 风格接口，所有指令都是 `GET`，返回一行文本。完整定义见 [docs/protocol.md](docs/protocol.md)。

| 接口 | 作用 |
|---|---|
| `GET /status` | 全部状态（距离、速度、档位、占空比、传感器…） |
| `GET /m/<dir>` | 持续运动，直到 `/m/none` 或 1.2s 无心跳 |
| `GET /c/<cmd>` | 400ms 定长脉冲 |
| `GET /g/<P\|R\|N\|D>` | 档位 |
| `GET /v/<1\|2\|3>` | 车速档 |
| `GET /t/<autopilot\|onepedal\|sentry>/<0\|1>` | 开关 |

`dir` 取值：`f` `b` `l` `r` `fl` `fr` `stop` `none` `horn` `hb` `hboff`。

## 设计上的几个关键决定

- **安全在车端，不在客户端**。1.2s 心跳超时、避障刹停、卡死检测、看门狗全部跑在板子上；上位机只负责表达意图。
- **一条线程，绝不阻塞**。MicroPython 的单线程 accept 循环里任何 `sleep` 都会卡住整条 HTTP 服务，所以长动作全部拆成状态机，由主循环按时间片推进。
- **20kHz PWM**。出厂 `car.py` 用 1kHz 驱动电机：既在人耳敏感频段（持续"嗡——"），开关噪声又会串进 40kHz 超声波回波，让测距乱跳。提到 20kHz 后两个问题一起消失。
- **测距宁可早停**。前进中距离只允许按车速缩短，跳远跳近都判为坏读；近距离丢回波时按车速外推继续逼近，绝不把 `-1`（无回波）当成"前方开阔"。
- **指令幂等、状态可观测**。`/status` 暴露控制环内部量（占空比、目标、等待标志、循环耗时），既方便调试，也是将来 agent 的观察通道。

更多关于分层、控制环状态机和"怎么从遥控走向 agent"的讨论，见 [docs/architecture.md](docs/architecture.md)。

## 目录结构

```
firmware/    板载固件（烧成板子的 main.py）
control/     本地座舱界面 + 反向代理
docs/        架构、硬件、协议文档
scripts/     上板调试脚本（电机、超声波、综合演示）
tools/       烧录与启动脚本
backup/      出厂文件本地备份（不随仓库发布）
```

## 通往 car agent 的路线

1. **遥控 + 安全兜底** ✅ — 现在这里
2. **驾驶原语** — 定速、定距、走直线、转向角度闭环（码盘已在用）
3. **感知** — 超声波 + 五路光电 + 码盘融合成局部地图与位姿估计
4. **工具接口** — 把 `/m/*` 包成 LLM 的 function calling：`drive(direction, duration)`、`observe()`、`stop()`
5. **Agent 环** — 人给目标（"去客厅"、"在桌边停下"），agent 规划、执行、失败重试
6. **安全监督** — agent 提建议，车端仲裁；任何越界动作在毫秒级被拦截

## 已知限制

- 没有电量计，电量与续航都是按电流模型估算的，不是测量值。
- 没有蜂鸣器，鸣笛与报警声由浏览器发出。
- 超声波只有一个探头、时间复用测距（≥60ms 一次），对细杆和斜面不可靠。
- 转向是坦克转向，没有舵机，无法精确控制转角。
- 板子单线程、520KB 内存，跑不了复杂的视觉或规划，重活必须放在电脑侧。

## 致谢

硬件与底层库来自 [01Studio pyCar](https://wiki.01studio.cc/docs/pycar/intro/)。`car.py`、`ssd1306.py` 等出厂代码由 01Studio 提供，不在本仓库内分发。
