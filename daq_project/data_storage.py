# -*- coding: utf-8 -*-
"""数据存储模块：CSV按日分文件，支持按天数/容量上限自动清理"""

import csv
import io
import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from collections import deque
from logger import get_logger


class DataStorage:
    def __init__(self, data_dir, retention_days=7, max_storage_gb=0, channel_count=10,
                 obd_keys=None):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.retention_days = retention_days
        self.max_storage_gb = max_storage_gb
        self.channel_count = channel_count
        self.obd_keys = list(obd_keys or [])   # OBD 列 (按固定顺序)
        self._today = ""
        self._writer = None
        self._file = None
        self._header_written = False
        self._recent_minutes = 12   # 内存环形缓冲保留时长(分钟), 需 >= 附件导出时长
        self._recent = deque()      # 最近约12分钟原始行 [(epoch, [字段...])], 供告警邮件附件

    def _header(self):
        return (["timestamp"]
                + [f"ch{i}_v" for i in range(self.channel_count)]
                + ["gps_lat", "gps_lon", "gps_speed_kmh", "gps_satellites"]
                + [f"obd_{k}" for k in self.obd_keys])

    def _get_filename(self):
        today = datetime.now().strftime("%Y-%m-%d")
        return self.data_dir / f"daq_{today}.csv"

    def _open_file(self):
        today = datetime.now().strftime("%Y-%m-%d")
        if today == self._today and self._file:
            return
        self.close()
        header = self._header()
        # 表头变化(如新增 OBD 列)时, 滚动到 daq_<date>_2.csv, 避免与旧文件行错位
        fname = self._get_filename()
        seq = 1
        while fname.exists() and fname.stat().st_size > 0:
            with open(fname, "r", encoding="utf-8") as fh:
                existing = fh.readline().strip()
            if existing == ",".join(header):
                break
            seq += 1
            fname = self.data_dir / f"daq_{today}_{seq}.csv"
        need_header = (not fname.exists()) or fname.stat().st_size == 0
        self._file = open(fname, "a", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        if need_header:
            self._writer.writerow(header)
        self._today = today

    def write_row(self, voltages, gps_data=None, obd_data=None):
        """写入一行采集数据"""
        self._open_file()
        row = [datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]]
        for v in voltages:
            row.append(f"{v:.6f}" if v is not None else "")
        if gps_data and gps_data.get("latitude"):
            row.extend([
                f"{gps_data.get('latitude',0):.6f}",
                f"{gps_data.get('longitude',0):.6f}",
                f"{gps_data.get('speed_kmh',0):.2f}",
                str(gps_data.get('satellites', 0)),
            ])
        else:
            # 未定位时不写 0 经纬度 (避免被当成真实位置), 留空
            row.extend(["", "", "", ""])
        obd_map = {it["key"]: it["value"] for it in obd_data} if obd_data else {}
        for k in self.obd_keys:
            row.append(obd_map.get(k, ""))
        self._writer.writerow(row)
        self._file.flush()
        # 同时缓存到内存环形缓冲(供告警邮件附件), 按时间裁剪
        now_epoch = time.time()
        self._recent.append((now_epoch, row))
        cutoff = now_epoch - self._recent_minutes * 60
        while self._recent and self._recent[0][0] < cutoff:
            self._recent.popleft()

    def get_recent_csv(self, minutes=10):
        """导出最近 N 分钟的原始数据为 CSV 字节串。
        返回 (filename, bytes); 无数据时返回 None。
        """
        if not self._recent:
            return None
        cutoff = time.time() - minutes * 60
        rows = [row for ts, row in self._recent if ts >= cutoff]
        if not rows:
            return None
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(self._header())
        w.writerows(rows)
        fname = "daq_alarm_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".csv"
        return fname, buf.getvalue().encode("utf-8-sig")

    def close(self):
        if self._file:
            self._file.close()
            self._file = None
            self._writer = None
            self._today = ""

    def cleanup(self):
        """自动清理旧数据文件:
        1. retention_days>0: 删除超过 N 天的文件
        2. max_storage_gb>0: 数据总量超过上限时, 按日期删除最旧的日文件 (保留缓冲 0.5GB, 避免频繁触发; 至少保留最近一个文件)
        """
        log = get_logger()

        # --- 按天数清理 ---
        if self.retention_days > 0:
            cutoff = datetime.now() - timedelta(days=self.retention_days)
            for f in sorted(self.data_dir.glob("daq_*.csv")):
                try:
                    date_str = f.stem.replace("daq_", "").split("_")[0]
                    fdate = datetime.strptime(date_str, "%Y-%m-%d")
                    if fdate < cutoff.replace(hour=0, minute=0, second=0, microsecond=0):
                        f.unlink()
                        log.warning(f"[清理] 超保留期删除: {f.name}")
                except (ValueError, OSError):
                    pass

        # --- 按容量上限清理 ---
        if self.max_storage_gb and self.max_storage_gb > 0:
            files = sorted(self.data_dir.glob("daq_*.csv"))  # 按名称排序=按日期升序
            total = sum(f.stat().st_size for f in files)
            limit = self.max_storage_gb * 1024 ** 3
            target = limit - int(0.5 * 1024 ** 3)  # 预留 0.5GB 缓冲
            removed = 0
            while total > target and len(files) > 1:  # 至少保留最近一个日文件
                f = files.pop(0)  # 最旧的一天
                try:
                    sz = f.stat().st_size
                    f.unlink()
                    total -= sz
                    removed += 1
                    log.warning(f"[清理] 超出容量上限 {self.max_storage_gb}GB, 删除最旧: {f.name} ({sz/1024/1024:.1f}MB)")
                except OSError as e:
                    log.warning(f"[清理] 删除失败 {f.name}: {e}")
            if removed:
                now_total = sum(f2.stat().st_size for f2 in self.data_dir.glob("daq_*.csv")) / 1024 / 1024
                log.warning(f"[清理] 容量清理完成, 当前数据总量: {now_total:.1f}MB")
