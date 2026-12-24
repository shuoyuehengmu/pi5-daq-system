# -*- coding: utf-8 -*-
"""
主程序 — 数据采集守护进程
整合: ADS1263采集(10通道) + GPS解析 + 数据存储 + Web服务 + 邮件推送

启动: python main.py
开机自启: sudo systemctl enable --now daq
"""

import time
import signal
import sys
import threading
from datetime import datetime
from pathlib import Path

from logger import setup_logging, get_logger
from config import load_config, save_config, ADC_RANGE_OPTIONS, CHANNEL_ACTIVE_THRESHOLD_V
from ads1263_driver import ADS1263
from gps_reader import GPSReader
from obd_reader import OBDReader, column_keys
from data_storage import DataStorage
from email_push import EmailPusher
from status_logger import StatusLogger
from web_config import app, shared_state

# 全局运行标志
running = True
adc = None
gps = None
obd = None
storage = None
email_pusher = None


def signal_handler(sig, frame):
    global running
    log = get_logger()
    log.info("收到停止信号...")
    running = False


def convert_display(voltage, ch_cfg):
    """电压值 → 物理量 (线性映射)"""
    v_min = ch_cfg.get("sensor_v_min", 0)
    v_max = ch_cfg.get("sensor_v_max", 5)
    d_min = ch_cfg.get("sensor_display_min", 0)
    d_max = ch_cfg.get("sensor_display_max", 100)
    if v_max == v_min:
        return voltage
    return d_min + (voltage - v_min) / (v_max - v_min) * (d_max - d_min)


_last_alarm = {}  # {(通道, 方向): 上次告警时间戳}, 用于告警冷却
_obd_last_alarm = {}  # {(OBD项key, 方向): 上次告警时间戳}
_dtc_last_alarm = {}  # {故障码文本: 上次告警时间戳}, 用于故障码告警冷却


def check_alarms(voltages, ch_configs, storage=None):
    """检查告警阈值 (同一通道同一方向 60 秒内只告警一次, 避免邮件轰炸)"""
    now = time.time()
    for ch_str, v in enumerate(voltages):
        ch = ch_configs.get(str(ch_str))
        if not ch:
            continue
        display_val = convert_display(v, ch)
        unit = ch.get("unit", "V")
        name = ch.get("name", f"CH{ch_str}")
        al_high = ch.get("alarm_high")
        al_low = ch.get("alarm_low")
        if al_high is not None and display_val > al_high:
            key = (str(ch_str), "high")
            if now - _last_alarm.get(key, 0) >= 60:
                attach = storage.get_recent_csv(10) if storage else None
                email_pusher.send_alarm(f"{name}(高)", display_val, al_high, unit, attach=attach)
                _last_alarm[key] = now
        if al_low is not None and display_val < al_low:
            key = (str(ch_str), "low")
            if now - _last_alarm.get(key, 0) >= 60:
                attach = storage.get_recent_csv(10) if storage else None
                email_pusher.send_alarm(f"{name}(低)", display_val, al_low, unit, attach=attach)
                _last_alarm[key] = now


def check_obd_alarms(obd_data, obd_alarms, storage=None):
    """检查 OBD 各项告警阈值 (同一项同一方向 60 秒内只告警一次)"""
    if not obd_data or not obd_alarms:
        return
    now = time.time()
    for it in obd_data:
        a = obd_alarms.get(it.get("key"))
        if not a:
            continue
        v = it.get("value")
        if not isinstance(v, (int, float)):
            continue
        name = it.get("name", it.get("key"))
        unit = it.get("unit", "")
        hi = a.get("high")
        lo = a.get("low")
        if hi is not None and v > hi:
            key = (it["key"], "high")
            if now - _obd_last_alarm.get(key, 0) >= 60:
                attach = storage.get_recent_csv(10) if storage else None
                email_pusher.send_alarm(f"OBD {name}(高)", v, hi, unit, attach=attach)
                _obd_last_alarm[key] = now
        if lo is not None and v < lo:
            key = (it["key"], "low")
            if now - _obd_last_alarm.get(key, 0) >= 60:
                attach = storage.get_recent_csv(10) if storage else None
                email_pusher.send_alarm(f"OBD {name}(低)", v, lo, unit, attach=attach)
                _obd_last_alarm[key] = now


def check_dtc_alarm(obd_data, storage=None):
    """故障码告警: 同一故障码 60 秒内只发一次 (持续存在则按冷却重复提醒, 与其它告警一致)"""
    if not obd_data:
        return
    dtc = next((it.get("value") for it in obd_data if it.get("key") == "dtc_codes"), None)
    if not dtc or dtc == "无":
        return
    now = time.time()
    if now - _dtc_last_alarm.get(dtc, 0) >= 60:
        attach = storage.get_recent_csv(10) if storage else None
        email_pusher.send_dtc_alarm(dtc, attach=attach)
        _dtc_last_alarm[dtc] = now


def get_range_code(adc_range_str):
    info = ADC_RANGE_OPTIONS.get(adc_range_str, ADC_RANGE_OPTIONS["0-5V"])
    return info["code"]


def main():
    global adc, gps, obd, storage, email_pusher, running

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    log = setup_logging()
    log.info("DAQ 数据采集系统 v1.0 启动")
    log.info("-" * 40)

    # 1. 加载配置
    cfg = load_config()
    storage_cfg = cfg["storage"]
    email_cfg = cfg["email"]
    ch_configs = cfg.get("channels", {})
    shared_state["config"] = cfg  # 初始化共享配置, 供 Web 与实时显示读取

    # 2. 初始化存储
    obd_enabled = bool(cfg.get("obd", {}).get("enabled", False))
    obd_keys = column_keys() if obd_enabled else []
    storage = DataStorage(storage_cfg["data_dir"], storage_cfg.get("retention_days", 0),
                          storage_cfg.get("max_storage_gb", 0), obd_keys=obd_keys)
    shared_state["storage_dir"] = storage_cfg["data_dir"]
    max_gb = storage_cfg.get("max_storage_gb", 0)
    log.info(f"[存储] 数据目录: {storage_cfg['data_dir']}, 保留 {'永久(不自动删除)' if storage_cfg.get('retention_days', 0) <= 0 else str(storage_cfg['retention_days']) + ' 天'}"
             f", 容量上限: {max_gb if max_gb > 0 else '不限制'}GB (超出自动删最旧)")

    # 3. 初始化邮件
    email_pusher = EmailPusher(email_cfg)
    shared_state["email_pusher"] = email_pusher  # 注入引用, 供 Web 保存时热更新

    # 4. 初始化 ADC
    adc = ADS1263()
    try:
        adc.open()
        adc.init()
        shared_state["adc_online"] = True
        log.info("[ADC] ADS1263 初始化成功 (10通道)")
    except Exception as e:
        shared_state["adc_online"] = False
        log.error(f"[ADC] 初始化失败 (将以离线模式运行, Web 仍可访问): {e}")

    # 5. 初始化 GPS
    gps_cfg = cfg["gps"]
    try:
        gps = GPSReader(gps_cfg["port"], gps_cfg["baudrate"])
        gps.open()
        gps.start()
        log.info(f"[GPS] {gps_cfg['port']} 已启动")
    except Exception as e:
        log.warning(f"[GPS] 启动失败 (继续无GPS运行): {e}")
        gps = None

    # 5.1 初始化 OBD (CAN 车辆数据)
    obd_cfg = cfg.get("obd", {})
    if obd_cfg.get("enabled", False):
        try:
            obd = OBDReader(
                channel=obd_cfg.get("channel", "can0"),
                poll_interval=obd_cfg.get("poll_interval", 0.3),
            )
            obd.start()
            shared_state["obd_enabled"] = True
            log.info(f"[OBD] {obd_cfg.get('channel', 'can0')} 已启动 (CAN 协议自适应 D3-D6)")
        except Exception as e:
            log.warning(f"[OBD] 启动失败 (继续无OBD运行): {e}")
            obd = None
            shared_state["obd_enabled"] = False
    else:
        log.info("[OBD] 未启用")

    # 6. 根据配置设置各通道量程
    range_map = {}
    for ch_str, ch_cfg in ch_configs.items():
        ch = int(ch_str)
        rc = get_range_code(ch_cfg.get("adc_range", "0-5V"))
        range_map[ch] = rc
        adc.set_channel_range(ch, rc)
    log.info(f"[ADC] 已配置 {len(range_map)} 个通道量程")

    # 7. 启动 Web 服务 (后台线程)
    web_thread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=8000, debug=False, use_reloader=False),
        daemon=True
    )
    web_thread.start()
    log.info("[Web] 配置页面: http://<IP>:8000")

    # 8. 初始化状态日志 (每30秒)
    status_logger = StatusLogger(
        channel_count=10,
        storage_dir=storage_cfg["data_dir"],
    )
    log.info("[状态] 每30秒输出系统摘要")

    log.info("-" * 40)
    log.info("采集运行中... 按 Ctrl+C 停止")

    # 9. 主循环
    last_cleanup = 0
    while running:
        loop_start = time.time()

        # 9.1 读取全部通道电压
        try:
            voltages = adc.read_all_voltages(range_map)
            shared_state["adc_online"] = True
        except Exception as e:
            log.warning(f"[ADC] 读取异常: {e}")
            shared_state["adc_online"] = False
            shared_state["latest_voltages"] = []   # 读取失败时清空缓存, 避免 Web 显示陈旧数据
            status_logger.record_adc_error()
            time.sleep(0.5)
            continue

        # 9.2 读取 GPS / OBD
        gps_data = gps.get_position() if gps else {}
        obd_data = obd.get_data() if obd else None

        # 9.3 记录到状态日志缓冲
        status_logger.record_sample(voltages, gps_data if gps else None, obd_data)

        # 9.4 更新共享状态 (供 Web 展示)
        shared_state["latest_voltages"] = voltages
        shared_state["latest_gps"] = gps_data
        if obd:
            shared_state["latest_obd"] = obd_data
            shared_state["obd_online"] = obd.is_online()
            shared_state["obd_protocol"] = obd.get_protocol()
        # 动态读取最新通道配置 (Web 保存后热更新, 不覆盖)
        ch_configs = (shared_state.get("config") or {}).get("channels", {})

        # 9.5 存储
        storage.write_row(voltages, gps_data, obd_data)

        # 9.6 邮件摘要
        email_pusher.record_summary(voltages, ch_configs, gps_data, obd_data)
        email_sent = email_pusher.check_report()
        if email_sent:
            status_logger.set_email_status("已发送")
        else:
            status_logger.set_email_status("待发送" if email_pusher.enabled else "未启用")

        # 9.7 告警检查
        check_alarms(voltages, ch_configs, storage)
        check_obd_alarms(obd_data, (shared_state.get("config") or {}).get("obd", {}).get("alarms", {}), storage)
        check_dtc_alarm(obd_data, storage)

        # 9.8 定期清理旧数据
        now = time.time()
        if now - last_cleanup > 3600:
            storage.cleanup()
            last_cleanup = now

        # 9.9 30秒状态日志
        status_logger.flush_if_needed()

        # 9.10 控制采集频率 (取默认 10Hz)
        elapsed = time.time() - loop_start
        sleep_time = max(0, 0.095 - elapsed)
        time.sleep(sleep_time)

    # 9. 清理
    log.info("正在关闭...")
    if gps:
        gps.close()
    if obd:
        obd.close()
    if adc:
        adc.close()
    storage.close()
    log.info("已停止")


if __name__ == "__main__":
    main()
