# -*- coding: utf-8 -*-
"""状态日志模块：每30秒输出系统运行摘要"""

import time
import os
import logging
from datetime import datetime

_log = logging.getLogger("daq")

STATUS_INTERVAL = 30  # 秒


class StatusLogger:
    """累积30秒数据，输出运行摘要"""

    def __init__(self, channel_count=8, storage_dir="/opt/daq/data"):
        self.ch_count = channel_count
        self.storage_dir = storage_dir
        self.reset()

    def reset(self):
        self._samples = [[] for _ in range(self.ch_count)]
        self._loop_count = 0
        self._last_flush = time.time()
        self._adc_errors = 0
        self._gps_snapshot = {}
        self._obd_snapshot = None   # None=未启用; []=已启用但无数据
        self._email_info = ""

    def record_sample(self, voltages, gps_data=None, obd_data=None):
        """主循环每次调用，累积一个采样点"""
        self._loop_count += 1
        for i in range(min(len(voltages), self.ch_count)):
            self._samples[i].append(voltages[i])
        if gps_data:
            self._gps_snapshot = gps_data
        self._obd_snapshot = obd_data

    def record_adc_error(self):
        self._adc_errors += 1

    def set_email_status(self, info):
        self._email_info = info

    def should_flush(self):
        return (time.time() - self._last_flush) >= STATUS_INTERVAL

    def flush_if_needed(self):
        """若到30秒则输出状态行并重置"""
        if not self.should_flush():
            return
        line = self._build_line()
        _log.info(line)
        self.reset()

    def _build_line(self):
        elapsed = time.time() - self._last_flush  # 实际间隔
        parts = []

        # --- ADC ---
        adc_strs = []
        for i in range(self.ch_count):
            vals = self._samples[i]
            if not vals:
                adc_strs.append(f"ch{i}=--")
                continue
            vmin = min(vals)
            vmax = max(vals)
            vavg = sum(vals) / len(vals)
            # 只标出最值在哪个通道
            adc_strs.append(f"ch{i}={vavg:.2f}V")
        # 汇总: 全局min/max
        all_vals = [v for ch in self._samples for v in ch]
        if all_vals:
            gmin = min(all_vals)
            gmax = max(all_vals)
            parts.append(f"ADC: {', '.join(adc_strs)} | 全局 min={gmin:.3f}V max={gmax:.3f}V")
        else:
            parts.append("ADC: 无数据")

        # --- GPS ---
        gps = self._gps_snapshot
        if gps and gps.get("latitude"):
            parts.append(
                f"GPS: {gps['latitude']:.6f},{gps['longitude']:.6f} "
                f"sat={gps.get('satellites',0)} fix={gps.get('fix',0)}"
            )
        else:
            parts.append("GPS: 未定位")

        # --- OBD ---
        if self._obd_snapshot is not None:
            if self._obd_snapshot:
                obd_str = " ".join(
                    f"{it['name']}={it['value']}{it['unit']}" for it in self._obd_snapshot
                )
                parts.append("OBD: " + obd_str)
            else:
                parts.append("OBD: 无数据")

        # --- 系统 ---
        sys_parts = []
        # CPU温度 (树莓派)
        try:
            with open("/sys/class/thermal/thermal_zone0/temp") as f:
                temp_c = int(f.read().strip()) / 1000.0
            sys_parts.append(f"CPU={temp_c:.0f}°C")
        except Exception:
            pass
        # 内存
        try:
            with open("/proc/meminfo") as f:
                mem = f.read()
            total = _parse_kb(mem, "MemTotal:")
            avail = _parse_kb(mem, "MemAvailable:")
            if total > 0:
                pct = (total - avail) / total * 100
                sys_parts.append(f"内存={pct:.0f}%")
        except Exception:
            pass
        # 磁盘
        try:
            stat = os.statvfs(self.storage_dir)
            free_gb = (stat.f_frsize * stat.f_bavail) / (1024 ** 3)
            sys_parts.append(f"磁盘={free_gb:.1f}G可用")
        except Exception:
            pass
        if sys_parts:
            parts.append("系统: " + " ".join(sys_parts))

        # --- 采集速率 ---
        rate = self._loop_count / elapsed if elapsed > 0 else 0
        target = 10.0
        status = "达标" if rate >= target * 0.95 else f"偏低({rate:.1f})"
        parts.append(f"采集: {self._loop_count}点/{elapsed:.0f}s ({rate:.1f}Hz, {status})")
        if self._adc_errors:
            parts.append(f"ADC错误: {self._adc_errors}次")

        # --- 邮件 ---
        if self._email_info:
            parts.append(f"邮件: {self._email_info}")

        return "[STATUS] " + " | ".join(parts)


def _parse_kb(text, key):
    """从 /proc/meminfo 提取数值(kB)"""
    try:
        for line in text.split("\n"):
            if line.startswith(key):
                return int(line.split(":")[1].strip().split()[0])
    except Exception:
        pass
    return 0
