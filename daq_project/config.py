# -*- coding: utf-8 -*-
"""
系统配置文件
通道配置、邮件配置、采集参数等全部在此管理
"""

import json
import os
import copy
from pathlib import Path

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"

# 传感器可识别电压阈值 — 有电压偏移即认为通道已接传感器
CHANNEL_ACTIVE_THRESHOLD_V = 0.05

# ADC 输入量程
ADC_RANGE_OPTIONS = {
    "0-5V":    {"code": 0x05, "v_min": 0.0,  "v_max": 5.0,  "description": "0-5V 输入 (R6: 0-5.12V)"},
    "0-10V":   {"code": 0x0B, "v_min": 0.0,  "v_max": 10.0, "description": "0-10V 输入 (R5: 0-10.24V)"},
    "±5V":     {"code": 0x00, "v_min": -5.0, "v_max": 5.0,  "description": "±5V (R0: ±10.24V 量程，缩放到 ±5V)"},
}

DEFAULT_CONFIG = {
    "channels": {},
    "email": {
        "enabled": False,
        "smtp_server": "smtp.qq.com",
        "smtp_port": 465,
        "sender": "",
        "password": "",
        "receivers": [],
        "report_interval_minutes": 60,
    },
    "sampling": {
        "default_rate_hz": 10,
        "max_rate_hz": 100,
    },
    "storage": {
        "data_dir": str(BASE_DIR / "data"),
        # 保留天数; 0 = 不按天数删
        "retention_days": 0,
        # 容量上限(GB): 数据总量超过后自动删除最旧的日文件; 0 = 不限制
        "max_storage_gb": 8,
    },
    "gps": {
        "port": "/dev/ttyS0",
        "baudrate": 9600,
    },
    "obd": {
        # 启用 OBD(CAN) 采集; 未接 PCAN-USB 时可置 False
        # 协议自动探测 D3/D4/D5/D6 (11/29bit × 500k/250k), 无需手工指定
        "enabled": True,
        "channel": "can0",
        "poll_interval": 0.3,
        # 各 OBD 数据项的告警上下限: {pid_key: {"low": x, "high": y}}, 留空/缺省=不告警
        "alarms": {},
    },
    "alarms": {},
}


def default_channel_config():
    """新建通道的默认配置"""
    return {
        "name": "",
        "sensor_type": "voltage",
        "adc_range": "0-5V",
        "sensor_v_min": 0.0,
        "sensor_v_max": 5.0,
        "sensor_display_min": 0.0,
        "sensor_display_max": 100.0,
        "unit": "V",
        "rate_hz": 10,
        "enabled": True,
        "alarm_low": None,
        "alarm_high": None,
    }


def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        # 合并默认值 (深拷贝, 避免与默认常量共享嵌套对象)
        for key in DEFAULT_CONFIG:
            if key not in cfg:
                cfg[key] = copy.deepcopy(DEFAULT_CONFIG[key])
        return cfg
    return copy.deepcopy(DEFAULT_CONFIG)


def save_config(cfg):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
