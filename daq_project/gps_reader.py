# -*- coding: utf-8 -*-
"""GPS NMEA 解析模块"""

import serial
import threading
import time


class GPSReader:
    """GPS 串口读取 + NMEA 解析"""

    def __init__(self, port="/dev/ttyS0", baudrate=9600):
        self.port = port
        self.baudrate = baudrate
        self._ser = None
        self._running = False
        self._thread = None

        # 最新定位数据
        self.lock = threading.Lock()
        self.latitude = 0.0
        self.longitude = 0.0
        self.speed_kmh = 0.0
        self.utc_time = ""
        self.fix_quality = 0
        self.satellites = 0

    def open(self):
        self._ser = serial.Serial(
            self.port, self.baudrate,
            timeout=0.5, bytesize=8, parity='N', stopbits=1
        )

    def close(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=2)
        if self._ser:
            self._ser.close()
            self._ser = None

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, daemon=True)
        self._thread.start()

    def _parse_rmc(self, fields):
        """$GPRMC 解析"""
        try:
            if len(fields) < 10 or fields[2] != 'A':
                return
            self.utc_time = fields[1]
            lat = float(fields[3]) / 100.0
            lat_deg = int(lat)
            lat_min = (lat - lat_deg) * 100.0 / 60.0
            lat_val = lat_deg + lat_min
            if fields[4] == 'S':
                lat_val = -lat_val

            lon = float(fields[5]) / 100.0
            lon_deg = int(lon)
            lon_min = (lon - lon_deg) * 100.0 / 60.0
            lon_val = lon_deg + lon_min
            if fields[6] == 'W':
                lon_val = -lon_val

            speed_knots = float(fields[7]) if fields[7] else 0.0
            speed_kmh = speed_knots * 1.852

            with self.lock:
                self.latitude = round(lat_val, 6)
                self.longitude = round(lon_val, 6)
                self.speed_kmh = round(speed_kmh, 2)
        except (ValueError, IndexError):
            pass

    def _parse_gga(self, fields):
        """$GPGGA 解析"""
        try:
            if len(fields) < 10:
                return
            with self.lock:
                self.fix_quality = int(fields[6]) if fields[6] else 0
                self.satellites = int(fields[7]) if fields[7] else 0
        except (ValueError, IndexError):
            pass

    def _read_loop(self):
        buffer = ""
        while self._running:
            try:
                data = self._ser.read(self._ser.in_waiting or 1)
                if data:
                    buffer += data.decode("ascii", errors="ignore")
                    while "\n" in buffer:
                        line, buffer = buffer.split("\n", 1)
                        line = line.strip()
                        if line.startswith("$GPRMC"):
                            self._parse_rmc(line.split(","))
                        elif line.startswith("$GPGGA"):
                            self._parse_gga(line.split(","))
            except Exception:
                time.sleep(0.1)

    def get_position(self):
        """获取当前位置数据"""
        with self.lock:
            return {
                "latitude": self.latitude,
                "longitude": self.longitude,
                "speed_kmh": self.speed_kmh,
                "satellites": self.satellites,
                "fix": self.fix_quality,
                "time": self.utc_time,
            }
