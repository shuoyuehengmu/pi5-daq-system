# 树莓派 5 车载多通道数据采集与远程监控系统

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Raspberry%20Pi%205-C51A4A?logo=raspberrypi&logoColor=white)
![ADC](https://img.shields.io/badge/ADC-ADS1263%2010ch%20%2F%2032bit-2E8B57)
![OBD](https://img.shields.io/badge/OBD--II-CAN%20%2F%20PCAN--USB-1F6FEB)

基于 **树莓派 5 + ADS1263 高精度 ADC** 的车载数据采集终端：10 通道模拟量 10 Hz 连续采集、
GPS 定位、OBD-II（CAN）车辆数据读取，本地按天落盘 CSV，并集成 **Web 远程监控界面** 与
**邮件定时报告 / 阈值告警 / 故障码告警**。整机开机自启、崩溃自动重启，适合车载现场无人值守运行。

![Web 实时数据页面](docs/images/web-live.png)

> 截图使用模拟数据演示（通道、GPS、OBD 均为 mock 值）。

---

## 目录

- [功能特性](#功能特性)
- [系统架构](#系统架构)
- [Web 界面](#web-界面)
- [硬件清单](#硬件清单)
- [目录结构](#目录结构)
- [快速部署](#快速部署)
- [配置说明](#配置说明)
- [HTTP API](#http-api)
- [数据与日志](#数据与日志)
- [文档](#文档)
- [安全说明](#安全说明)

---

## 功能特性

| 模块 | 能力 |
|---|---|
| 模拟量采集 | ADS1263 硬件 10 通道，默认 10 Hz，32 位高精度，SPI 接口 |
| 物理量换算 | 每通道独立配置「传感器电压区间 → 物理量区间」线性映射，如 `0–5V ↔ 0–100℃` |
| 传感器配置 | Web 页「智能粘贴」：输入 `0-5V 对应 0-100℃` 自动识别量程与单位 |
| GPS | UART NMEA 解析：经纬度、速度、卫星数、定位状态（未定位不写 0 值） |
| OBD-II | PCAN-USB（CAN）自动探测 ISO 15765-4（11/29 bit × 500k/250k），12 项实时 PID + 发动机状态 + 故障码，支持 ISO-TP 多帧重组 |
| 数据存储 | 按天分文件 `daq_YYYY-MM-DD.csv`，逐点 flush 实时落盘，可按保留天数/容量自动清理 |
| Web 监控 | 单文件 Flask 应用：实时数据、通道配置、邮件设置、系统日志（含运行仪表盘） |
| 告警推送 | 通道阈值、OBD 阈值、故障码三类告警，同一项同日 60 秒冷却；告警邮件自动附带**告警前 10 分钟原始数据 CSV** |
| 定时报告 | 按设定间隔（默认 60 分钟）邮件推送运行摘要与最新数据 |
| 可靠性 | systemd 开机自启、失败 5 秒自动重启；日志 10 MB × 5 轮转；邮件异步发送不阻塞采集 |
| 数据导出 | Web 页单日 CSV 下载，一键打包 ZIP（全部 CSV + 日志 + 脱敏配置） |

## 系统架构

```text
┌──────────────────────────── 树莓派 5（Raspberry Pi OS）─────────────────────────────┐
│                                                                                     │
│  ┌──────────────────┐                                                               │
│  │ ADS1263 10ch ADC │──SPI───┐                                                      │
│  └──────────────────┘        │                                                      │
│  ┌──────────────────┐        │        ┌────────────────────────┐    ┌──────────────┐ │
│  │ GPS 模块 (NMEA)  │──UART──┼───────►│  main.py 采集主循环     │───►│ data_storage │ │
│  └──────────────────┘        │  10Hz  │ 转换 / 告警判定          │    │ 按天 CSV     │ │
│  ┌──────────────────┐        │        └───────────┬────────────┘    └──────────────┘ │
│  │ PCAN-USB (OBD)   │──CAN───┘                    │                                  │
│  └──────────────────┘                             ├──► status_logger ──► logs/daq.log │
│                                                   ├──► email_push ──► SMTP 报告/告警   │
│                                                   └──► web_config ──► Flask :8000    │
│                                                                                     │
│  网络链路：eth0 直连 192.168.12.1 ｜ wlan0 热点 pi5 → 192.168.4.1 ｜ eth1 4G 外网       │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

三条网络链路独立并存、互为兜底：

| 链路 | 接口 | 本机地址 | 用途 |
|---|---|---|---|
| 网线直连 | eth0 | `192.168.12.1/24` | 现场最可靠，不受无线干扰 |
| WiFi 热点 | wlan0 | `192.168.4.1/24` | 手机 / 电脑现场配置（SSID `pi5`，密码 `12345678`） |
| 4G 上网 | eth1 | 运营商内网 IP | 邮件推送与外网访问 |

## Web 界面

Flask 单文件前端（无构建步骤），4 个页签，实时页每 2 秒轮询刷新，手机 / 电脑浏览器直接访问 `http://<设备IP>:8000`。

### 实时数据

10 通道物理量卡片（实时值 + 原始电压 + 趋势曲线）、GPS 经纬度 / 速度、OBD 14 项车辆数据。

![实时数据](docs/images/web-live.png)

### 通道配置

每通道独立设置名称、传感器类型、AD 量程、电压 / 显示区间、单位、采样频率与告警上下限，支持参数「智能粘贴」自动识别；下方为 OBD 各数据项的告警阈值。

![通道配置](docs/images/web-channels.png)

### 邮件设置

SMTP 服务器 / 端口 / 发件邮箱 / 授权码 / 收件人 / 推送间隔，支持「发送测试邮件」即时验证。授权码仅保存在设备本地，接口不回传明文（仅返回 `password_set` 标记）。

![邮件设置](docs/images/web-email.png)

### 系统日志

运行仪表盘（CPU 温度、磁盘、内存、GPS、ADC 10 通道电压条、采集速率、邮件状态）、最近 30 条历史状态、原始 CSV 下载与 ZIP 打包导出、日志文件下载与清空。

![系统日志](docs/images/web-logs.png)

## 硬件清单

| 部件 | 型号 / 规格 | 接口 |
|---|---|---|
| 主控 | Raspberry Pi 5 | — |
| ADC 采集板 | 微雪 High-Precision AD HAT（ADS1263，10 通道，32 位，带隔离） | SPI |
| GPS | 串口 GPS 模块（NMEA 协议） | UART `/dev/ttyS0` @ 9600 |
| 4G 模块 | EC801E-CN（ECM 网卡模式，自动拨号） | USB → `eth1` |
| OBD 适配器 | PEAK PCAN-USB（CAN 物理层） | USB → `can0` |
| 现场配置 | WiFi 热点 | `wlan0` |
| 存储 | TF 卡（系统 + 数据） | — |

## 目录结构

```text
.
├── README.md                     # 本文件
├── DAQ系统介绍与使用说明.md        # 面向现场使用者的说明文档
├── DAQ二次开发文档.md              # 面向开发者的二次开发文档
├── docs/
│   └── images/                   # Web 界面截图
└── daq_project/
    ├── main.py                   # 采集守护进程主循环（整合各模块）
    ├── ads1263_driver.py         # ADS1263 SPI 驱动
    ├── gps_reader.py             # GPS NMEA 解析
    ├── obd_reader.py             # OBD-II CAN 读取（协议探测 + ISO-TP + DTC）
    ├── data_storage.py           # 按天 CSV 落盘 / 清理 / 最近数据切片
    ├── email_push.py             # 邮件报告与告警（异步发送）
    ├── status_logger.py          # 每 30 秒运行状态摘要
    ├── logger.py                 # 日志轮转配置
    ├── config.py                 # 配置模型与读写
    ├── web_config.py             # Flask Web 服务与前端页面
    ├── requirements.txt          # Python 依赖
    └── setup.sh                  # 一键部署脚本（/opt/daq + systemd）
```

## 快速部署

### 一键部署（推荐）

在树莓派上执行：

```bash
git clone git@github.com:shuoyuehengmu/pi5-daq-system.git
cd pi5-daq-system/daq_project
chmod +x setup.sh
sudo ./setup.sh
```

脚本依次完成：启用 SPI / UART → 安装系统依赖 → 复制代码到 `/opt/daq` → 安装 Python 依赖 → 注册并启动 `daq.service`。

### 手动部署

```bash
sudo mkdir -p /opt/daq /opt/daq/data /opt/daq/logs
sudo cp -r daq_project/* /opt/daq/
cd /opt/daq
pip3 install -r requirements.txt --break-system-packages
# OBD 读取额外依赖（未安装时 OBD 自动降级为离线，不影响其他功能）
pip3 install python-can --break-system-packages
sudo python3 main.py          # 前台调试
sudo systemctl enable --now daq   # 或由 setup.sh 注册服务
```

### 服务管理

```bash
sudo systemctl status daq      # 查看运行状态
sudo systemctl restart daq     # 重启采集程序
journalctl -u daq -f           # 查看服务输出
```

## 配置说明

配置文件位于 `/opt/daq/config.json`（首次启动自动生成默认配置），**建议通过 Web 页面修改**，避免手工编辑格式错误。

```jsonc
{
  "channels": {
    "0": {
      "name": "冷却液温度",
      "sensor_type": "voltage",
      "adc_range": "0-5V",          // 0-5V / 0-10V / ±5V
      "sensor_v_min": 0, "sensor_v_max": 5,
      "sensor_display_min": 0, "sensor_display_max": 150,
      "unit": "℃",
      "rate_hz": 10,
      "enabled": true,
      "alarm_low": null, "alarm_high": 105
    }
  },
  "email": {
    "enabled": true,
    "smtp_server": "smtp.qq.com", "smtp_port": 465,
    "sender": "xxx@qq.com", "password": "<SMTP 授权码>",
    "receivers": ["a@qq.com"], "report_interval_minutes": 60
  },
  "obd": { "enabled": true, "channel": "can0", "alarms": { "coolant_temp": { "high": 105 } } },
  "storage": { "data_dir": "/opt/daq/data", "retention_days": 0, "max_storage_gb": 8 }
}
```

- **换算规则**：`显示值 = 显示Min + (电压 − 传感器Vmin) / (Vmax − Vmin) × (显示Max − 显示Min)`；未配置的通道显示原始电压。
- **告警**：阈值留空即不告警；同一通道同一方向 60 秒内只发一封邮件。
- **邮件授权码**：QQ / 163 邮箱需在邮箱后台开启 SMTP 并获取授权码（非登录密码）。

## HTTP API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | Web 监控页面 |
| GET | `/api/live` | 实时数据：通道值、GPS、OBD、在线状态 |
| GET / POST | `/api/channels` | 读取 / 保存 10 通道配置（热生效） |
| GET / POST | `/api/obd_alarms` | 读取 OBD PID 列表与告警阈值 / 保存 |
| GET / POST | `/api/email` | 读取（授权码脱敏）/ 保存邮件配置 |
| POST | `/api/email/test` | 发送测试邮件 |
| GET | `/api/datafiles` | 列出按天 CSV 文件 |
| GET | `/api/download/<date>` | 下载指定日期 CSV |
| GET | `/api/export.zip` | 打包全部 CSV + 日志 + 脱敏配置 |
| GET | `/api/logs` | 列出日志文件 |
| GET | `/api/logs/status?count=30` | 解析最近 N 条状态日志（仪表盘数据） |
| GET | `/api/logs/<filename>` | 下载日志文件 |
| POST | `/api/logs/clear` | 清空日志（走 handler 流，不产生空洞文件） |

## 数据与日志

| 类型 | 路径 | 说明 |
|---|---|---|
| 原始数据 | `/opt/daq/data/daq_YYYY-MM-DD.csv` | 每 0.1 秒一行（10 Hz），10 通道电压 + GPS + OBD 字段，逐行 flush 实时落盘；表头变化时自动滚动 `_2` 后缀文件 |
| 运行日志 | `/opt/daq/logs/daq.log` | 10 MB 轮转 × 5 备份；每 30 秒输出一条 `[STATUS]` 运行摘要（ADC / GPS / OBD / 系统 / 采集速率 / 邮件状态） |
| 配置 | `/opt/daq/config.json` | 通道、邮件、OBD 告警、存储策略 |
| 导出 | Web「系统日志」→ ZIP | 含 `data/`、`logs/`、脱敏后的 `config.json` 与说明 |

## 文档

- [DAQ系统介绍与使用说明.md](DAQ系统介绍与使用说明.md) —— 现场使用、页面说明、告警规则、日常维护
- [DAQ二次开发文档.md](DAQ二次开发文档.md) —— 模块划分、接口定义、扩展与二次开发指引

## 安全说明

- 本仓库 **不包含** 任何凭据：SMTP 授权码仅保存在设备本地 `config.json`，Web 接口不回传明文；
- 设备配置、客户信息、调试脚本、采集数据均已通过 `.gitignore` 排除；
- Web 页面为局域网现场配置用途，默认监听 `0.0.0.0:8000`，请勿直接暴露到公网；热点默认密码建议现场首次使用时修改。
