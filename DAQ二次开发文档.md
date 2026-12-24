# 车载多通道数据采集系统 · 二次开发文档

版本 v1.0 ｜ 2026-10
适用对象：在本机桌面上直接修改/扩展系统的开发者

---

## 一、开发环境

| 项目 | 说明 |
|---|---|
| 操作系统 | Raspberry Pi OS（带桌面，接 HDMI 显示器 + 键鼠直接操作） |
| Python | 3.11（系统自带 `/usr/bin/python3`） |
| 工程目录 | `/opt/daq`（服务的工作目录，**属主 root**） |
| 运行方式 | systemd 服务 `daq`，`User=root`，`Restart=always` |
| Web 端口 | 8000 |
| 时区 | Asia/Shanghai |

**依赖**（`/opt/daq/requirements.txt`）：

```text
spidev>=3.6
pyserial>=3.5
pynmea2>=1.18
flask>=3.0
apscheduler>=3.10
```

> OBD 采集另需系统包 **python3-can**（`import can`）。系统包 `python3-spidev` 提供 SPI 支持。

## 二、目录与模块

```
/opt/daq/
├── main.py              # 主程序：整合各模块 + 10Hz 采集主循环 + 告警判定
├── config.py            # 配置读写 + 默认配置 + 量程表
├── config.json          # 实际生效的配置（Web 保存后写入）
├── ads1263_driver.py    # ADS1263 10 通道 SPI 驱动
├── gps_reader.py        # GPS 串口 NMEA 解析（GPRMC/GPGGA）
├── obd_reader.py        # OBD：CAN 协议自适应 + ISO-TP + PID + 故障码
├── data_storage.py      # CSV 按天存储 + 清理 + 告警附件环形缓冲
├── email_push.py        # 邮件：定时报告 + 阈值/故障码告警（异步发送）
├── status_logger.py     # 每 30 秒系统摘要日志
├── web_config.py        # Flask Web：页面 + 全部 REST 接口
├── logger.py            # 日志轮转（10MB × 5）
├── data/                # 采集数据 CSV
└── logs/                # 运行日志
```

**模块依赖关系**

```
main.py
 ├─ config.py ────────────► config.json
 ├─ ads1263_driver.py ───► ADS1263 (SPI)
 ├─ gps_reader.py ───────► GPS (UART /dev/ttyS0)
 ├─ obd_reader.py ───────► PCAN-USB (can0)
 ├─ data_storage.py ─────► data/daq_*.csv
 ├─ email_push.py ───────► SMTP
 ├─ status_logger.py ────► logs/daq.log
 └─ web_config.py ───────► 8000 端口（读 config.json / 写 shared_state）
```

> `web_config.py` 里的全局变量 `shared_state` 是 **Web 与采集主循环之间的桥梁**：主循环每轮把最新值写进去供页面读取；页面保存配置后写回 `shared_state["config"]` 实现**热更新**。

## 三、启动 / 停止 / 调试（本机桌面操作）

桌面按 `Ctrl+Alt+T` 打开终端。

```bash
# 查看服务状态
sudo systemctl status daq

# 重启 / 停止 / 启动
sudo systemctl restart daq
sudo systemctl stop daq
sudo systemctl start daq

# 实时看日志（Ctrl+C 退出）
journalctl -u daq -f

# 直接看日志文件
tail -f /opt/daq/logs/daq.log
```

**开发调试推荐流程**（避免与自启服务抢硬件）：

```bash
# 1) 先停掉服务，释放 SPI/串口/CAN
sudo systemctl stop daq

# 2) 前台直接跑，实时看输出（Ctrl+C 退出）
cd /opt/daq
sudo python3 main.py

# 3) 改代码、验证

# 4) 调试完恢复服务运行
sudo systemctl start daq
```

**编辑文件**：`/opt/daq` 属主是 root，图形编辑器需 sudo 打开，例如
`sudo geany /opt/daq/main.py` 或 `sudo mousepad /opt/daq/main.py`（也可先 `sudo -i` 切到 root 再操作）。

**改动前的备份**：

```bash
sudo cp -a /opt/daq /opt/daq.bak_$(date +%Y%m%d)
```

**开机自启**：服务已 `enable`。如需改动服务定义：

```bash
sudo systemctl edit --full daq     # 编辑 /etc/systemd/system/daq.service
sudo systemctl daemon-reload && sudo systemctl restart daq
```

服务定义（`/etc/systemd/system/daq.service`）：

```ini
[Unit]
Description=DAQ Data Acquisition System
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/daq
ExecStart=/usr/bin/python3 /opt/daq/main.py
Restart=always
RestartSec=5
User=root

[Install]
WantedBy=multi-user.target
```

## 四、配置文件 `config.json` 详解

```jsonc
{
  "channels": {                 // 通道配置, key 为通道号字符串 "0".."9"
    "0": {
      "name": "温度",            // 显示名
      "sensor_type": "voltage", // 预留字段
      "adc_range": "0-5V",      // 量程: "0-5V" / "0-10V" / "±5V"
      "sensor_v_min": 0.0,      // 电压区间下限
      "sensor_v_max": 5.0,      // 电压区间上限
      "sensor_display_min": 0.0,// 物理量区间下限
      "sensor_display_max": 100.0,
      "unit": "℃",
      "rate_hz": 10,
      "enabled": true,
      "alarm_low": null,        // 低限, null=不告警
      "alarm_high": null        // 高限, null=不告警
    }
  },
  "email": {
    "enabled": false,
    "smtp_server": "smtp.qq.com",
    "smtp_port": 465,
    "sender": "",              // 发件邮箱
    "password": "",            // SMTP 授权码
    "receivers": [],           // 收件人列表
    "report_interval_minutes": 60
  },
  "sampling": { "default_rate_hz": 10, "max_rate_hz": 100 },  // 目前未参与运算
  "storage": {
    "data_dir": "/opt/daq/data",
    "retention_days": 0,       // >0 按天数删除; 0=不按天数删
    "max_storage_gb": 8        // >0 超容量删最旧日文件; 0=不限制
  },
  "gps": { "port": "/dev/ttyS0", "baudrate": 9600 },
  "obd": {
    "enabled": true,
    "channel": "can0",
    "poll_interval": 0.3,      // CAN 轮询间隔(秒)
    "alarms": {                // {pid_key: {"low": x, "high": y}}
      "rpm": { "high": 4000 }
    }
  }
}
```

> **生效方式**：
> - `channels` / `obd.alarms` / `email`：Web 保存即**热更新**，不用重启。
> - `storage` / `gps` / `obd`（除 alarms 外）：**仅启动时读取一次**，改了要 `sudo systemctl restart daq`。
> - `sampling` 目前**未被使用**，采集频率在 `main.py` 主循环里硬编码（见 8.2）。

## 五、数据文件格式

`/opt/daq/data/daq_YYYY-MM-DD.csv`，10 Hz，每行一帧：

| 列 | 说明 |
|---|---|
| `timestamp` | `YYYY-MM-DD HH:MM:SS.mmm` |
| `ch0_v` … `ch9_v` | 各通道原始电压（V，6 位小数） |
| `gps_lat` / `gps_lon` | 经纬度（未定位留空） |
| `gps_speed_kmh` / `gps_satellites` | 速度 / 卫星数 |
| `obd_<key>` | OBD 各字段（`obd_rpm`、`obd_speed`、`obd_engine_status`、`obd_dtc_codes` 等） |

- 表头变化（如新开 OBD 列）时自动滚动到 `daq_<日期>_2.csv`，避免错行。
- 每日一个文件；容量/天数清理在内存中每小时执行一次。
- 告警邮件附件（最近 10 分钟）由内存环形缓冲生成，不读磁盘。

## 六、Web API 一览（端口 8000）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 配置页面（HTML） |
| GET | `/api/live` | 实时数据：通道换算值、GPS、OBD、在线状态 |
| GET / POST | `/api/channels` | 读取 / 保存全部通道配置（**POST 为整体覆盖**） |
| GET / POST | `/api/obd_alarms` | 读取 OBD 项列表 + 告警；POST 保存（**整体覆盖**） |
| GET / POST | `/api/email` | 读取邮件配置（**不返回明文授权码**）/ 保存 |
| POST | `/api/email/test` | 用当前参数发测试邮件（授权码留空则用已存） |
| GET | `/api/datafiles` | 列出数据 CSV |
| GET | `/api/download/<date>` | 下载指定日期 CSV |
| GET | `/api/export.zip` | 打包全部数据 + 日志 + 配置（**已剥离授权码**） |
| GET | `/api/logs` | 日志文件列表 |
| GET | `/api/logs/status` | 运行仪表盘数据（CPU/内存/磁盘/速率等） |
| GET | `/api/logs/<filename>` | 下载日志文件 |
| POST | `/api/logs/clear` | 清空日志 |

`/api/live` 返回示例：

```json
{
  "channels": [{"ch":0,"name":"温度","unit":"℃","value":25.3,"voltage":1.265,"configured":true}],
  "gps": {"latitude":0,"longitude":0,"speed_kmh":0,"satellites":0},
  "obd": [{"key":"rpm","name":"发动机转速","value":0.0,"unit":"rpm"}],
  "obd_online": true, "obd_enabled": true,
  "obd_protocol": "D3 ISO15765-4 11bit 500k",
  "adc_online": true
}
```

## 七、采集主循环时序（`main.py` → `main()`）

启动一次：加载配置 → 初始化存储 → 初始化邮件 → 初始化 ADC → GPS → OBD → 设置通道量程 → 启动 Web 线程 → 启动状态日志。

之后每轮（目标 10 Hz）：

1. `adc.read_all_voltages()` 读 10 通道电压（失败则标记离线、清缓存、跳过本轮）
2. 读 GPS `gps.get_position()`、读 OBD `obd.get_data()`
3. `status_logger.record_sample()` 累积 30 秒摘要
4. 写 `shared_state`（供 Web 读取），刷新 `ch_configs`（热更新）
5. `storage.write_row()` 写 CSV + 入内存环形缓冲
6. `email_pusher.record_summary()` + `check_report()` 定时报告
7. `check_alarms()` / `check_obd_alarms()` / `check_dtc_alarm()` 三类告警
8. 每小时 `storage.cleanup()`
9. `status_logger.flush_if_needed()` 每 30 秒打一行摘要
10. `time.sleep()` 控制节拍

## 八、常见二次开发场景

### 8.1 新增/修改一个传感器通道（**无需改代码**）
Web「通道配置」页填写并保存即可；或直接改 `config.json` 的 `channels`（改完重启）。多个通道接在同一 ADC 上，各自独立换算。

### 8.2 修改采集频率
`main.py` 主循环末尾（约 291 行）：

```python
elapsed = time.time() - loop_start
sleep_time = max(0, 0.095 - elapsed)   # 0.095s ≈ 10Hz
time.sleep(sleep_time)
```

把 `0.095` 改成 `1/目标频率`（如 20Hz → `0.05`）。注意 ADC 为 400SPS，10 通道轮询的理论上限约 40Hz。

### 8.3 增加一个 OBD 数据项
在 `obd_reader.py` 的 `PID_SPECS` 列表追加一项：

```python
# (pid, key, 名称, 单位, 解码函数 d=数据字节list)
(0x33, "barometric", "大气压力", "kPa", lambda d: d[0]),
```

新增项会自动出现在实时页、CSV 列、状态日志中（`column_keys()` 会带上）。若要在 CSV 生效，首次运行会滚动新文件。

### 8.4 增加一种告警类型（例：GPS 长时间未定位）
在 `main.py` 仿照 `check_dtc_alarm()` 写一个函数，用模块级字典做冷却（参考 `_dtc_last_alarm`），在主循环 9.7 处调用：

```python
def check_gps_alarm(gps_data, storage=None):
    global _gps_lost_since
    # ... 判定 + email_pusher.send_alarm(...) ...
```

```python
# 9.7 告警检查
check_alarms(voltages, ch_configs, storage)
check_obd_alarms(obd_data, (...).get("obd", {}).get("alarms", {}), storage)
check_dtc_alarm(obd_data, storage)
check_gps_alarm(gps_data, storage)      # 新增
```

### 8.5 修改 CSV 列 / 状态日志
- CSV 列定义在 `data_storage.py` 的 `_header()`；写入值在 `write_row()`。
- 30 秒摘要行在 `status_logger.py` 的 `_build_line()`。

### 8.6 更换 ADC / 采集板
保持以下接口不变，`main.py` 无需改动：
`open()`、`init()`、`set_channel_range(ch, code)`、`read_all_voltages(range_map)`、`close()`。

### 8.7 增加 Web 接口 / 页面
在 `web_config.py` 里加 Flask 路由；页面 HTML 是文件顶部的 `INDEX_HTML` 字符串（单文件内联 HTML/CSS/JS）。新增后台数据通过 `shared_state` 传递。

### 8.8 修改邮件内容
- 告警正文：`email_push.py` 的 `send_alarm()` / `send_dtc_alarm()`
- 定时报告正文：`send_report()`
- 附件 = 告警前 N 分钟 CSV，由 `storage.get_recent_csv(分钟数)` 生成。

## 九、注意事项与坑

1. **改 `config.json` 请用 Web 页**（`/api/channels`、`/api/obd_alarms` 是**整体覆盖**语义，直接构造 POST 容易误清空）。手工编辑务必保证 JSON 合法。
2. **权限**：`/opt/daq` 属主 root；服务亦以 root 运行（访问 SPI/串口/CAN 需要）。编辑文件记得 sudo。
3. **参考电压**：ADS1263 满量程参考按实测 `5.12V` 校准（`ads1263_driver.DEFAULT_REF_VOLTAGE`），换板/换电源后如读数整体偏差，重新标定此值。
4. **ADS1263 无逐通道量程寄存器**，`set_channel_range()` 是空操作（保持接口兼容）；量程换算由 `config.py` 的 `ADC_RANGE_OPTIONS` 决定显示区间。
5. **日志清空**：`/api/logs/clear` 走运行中 handler 的 `seek(0)+truncate(0)`，不要在程序外直接 `> daq.log` 截断，否则会产生 NUL 空洞。
6. **`sampling` 配置项当前无效**，改频率见 8.2。
7. **停止/启动服务的正确姿势**：用 `systemctl`，不要 `kill -9` 直接杀进程（可能残留 SPI/串口/CAN 占用）。
8. **OBD 协议**：仅支持 CAN 物理层（D3–D6 自适应）；K 线协议需换硬件。
9. **改动后务必**：前台 `sudo python3 main.py` 跑通，再 `sudo systemctl start daq` 恢复服务。
10. **交付出厂前**建议整卡备份（见使用说明），确保可回滚。
