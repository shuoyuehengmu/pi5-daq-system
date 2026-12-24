# -*- coding: utf-8 -*-
"""
OBD-II 数据读取模块 (CAN 协议自适应 + ISO-TP 多帧 + 故障码)

硬件: PEAK-System PCAN-USB (Linux peak_usb 驱动 → can0), 仅支持 CAN 物理层
覆盖协议 (自动探测):
    D3  ISO15765-4  11bit 500k
    D4  ISO15765-4  11bit 250k
    D5  ISO15765-4  29bit 500k
    D6  ISO15765-4  29bit 250k
    (D7/D8/D9 为 K 线 ISO9141/KWP2000, PCAN 硬件不支持, 需换多协议适配器)

功能:
    - 自动探测 11/29bit × 500k/250k 并锁定
    - 实时数据: 转速/车速/水温/节气门/点火提前角 等
    - 点火/熄火状态 (按转速判定) + 启停事件日志
    - 故障码读取 (模式 03, 含 ISO-TP 多帧重组)

用法:
    obd = OBDReader(channel="can0")
    obd.start()
    items = obd.get_data()      # [{"key","name","value","unit"}, ...]
    dtcs  = obd.get_dtc()       # ["P0123", ...]
    obd.close()
"""

import time
import threading
import subprocess

try:
    import can
except Exception:  # python-can 未安装时降级为离线
    can = None

from logger import get_logger


# 模式 01 PID 定义: (pid, key, 名称, 单位, 解码函数 d=数据字节list)
PID_SPECS = [
    (0x04, "engine_load",       "发动机负荷", "%",    lambda d: d[0] * 100.0 / 255),
    (0x05, "coolant_temp",      "冷却液温度", "℃",    lambda d: d[0] - 40),
    (0x0B, "map_kpa",           "进气压力",   "kPa",  lambda d: d[0]),
    (0x0C, "rpm",               "发动机转速", "rpm",  lambda d: (d[0] * 256 + d[1]) / 4.0),
    (0x0D, "speed",             "车速",       "km/h", lambda d: d[0]),
    (0x0E, "ignition_advance",  "点火提前角", "°",    lambda d: d[0] / 2.0 - 64),
    (0x0F, "intake_temp",       "进气温度",   "℃",    lambda d: d[0] - 40),
    (0x10, "maf",               "空气流量",   "g/s",  lambda d: (d[0] * 256 + d[1]) / 100.0),
    (0x11, "throttle",          "节气门位置", "%",    lambda d: d[0] * 100.0 / 255),
    (0x1F, "runtime",           "运行时间",   "s",    lambda d: d[0] * 256 + d[1]),
    (0x2F, "fuel_level",        "燃油液位",   "%",    lambda d: d[0] * 100.0 / 255),
    (0x42, "battery",           "模块电压",   "V",    lambda d: (d[0] * 256 + d[1]) / 1000.0),
]

# 计算项 (无独立 PID, 由实时数据推导) — 也作为 CSV 列/日志/邮件字段
EXTRA_KEYS = ["engine_status", "dtc_codes"]

# CAN 协议候选: (扩展帧?, 波特率, 名称) — 按波特率分组, 减少接口重配次数
CAN_CANDIDATES = [
    (False, 500000, "D3 ISO15765-4 11bit 500k"),
    (True,  500000, "D5 ISO15765-4 29bit 500k"),
    (False, 250000, "D4 ISO15765-4 11bit 250k"),
    (True,  250000, "D6 ISO15765-4 29bit 250k"),
]
REQ_ID_11 = 0x7DF        # 11bit 功能寻址
REQ_ID_29 = 0x18DB33F1   # 29bit 功能寻址


def column_keys():
    """CSV/日志中的 OBD 字段顺序 (实时 PID + 计算项)"""
    return [s[1] for s in PID_SPECS] + list(EXTRA_KEYS)


def _decode_dtc(hi, lo):
    """两个字节 → DTC 字符串, 如 'P0123'"""
    letters = ["P", "C", "B", "U"]
    system = (hi >> 6) & 0x03
    return letters[system] + "%04X" % (((hi & 0x3F) << 8) | lo)


class OBDReader:
    def __init__(self, channel="can0", bitrate=500000, poll_interval=0.3):
        self.channel = channel
        self.requested_bitrate = int(bitrate)
        self.poll_interval = poll_interval
        self._bitrate = int(bitrate)
        self._ext = False
        self._req_id = REQ_ID_11
        self.protocol = "未检测"
        self._iface_bitrate = None   # can0 当前实际波特率 (避免重复 down/up)
        self._bus = None
        self._items = []            # 实时 PID 结果
        self._engine_status = "未知"
        self._dtc = []              # 当前故障码列表
        self._last_dtc_check = 0.0
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._online = False
        self._log = get_logger()

    # ---- 对外接口 ----
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def get_data(self):
        """实时 PID + 计算项 (点火状态/故障码)"""
        with self._lock:
            items = [dict(it) for it in self._items]
            items.append({"key": "engine_status", "name": "发动机状态",
                          "value": self._engine_status, "unit": ""})
            items.append({"key": "dtc_codes", "name": "故障码",
                          "value": (",".join(self._dtc) if self._dtc else "无"), "unit": ""})
            return items

    def get_dtc(self):
        with self._lock:
            return list(self._dtc)

    def get_protocol(self):
        return self.protocol

    def is_online(self):
        return self._online

    def close(self):
        self._running = False
        if self._thread:
            self._thread.join(timeout=3)
        self._close_bus()

    # ---- 内部: 总线 ----
    def _close_bus(self):
        if self._bus:
            try:
                self._bus.shutdown()
            except Exception:
                pass
            self._bus = None

    def _bring_up(self, bitrate):
        """按指定波特率配置 can 接口 (需要 root); 已是目标波特率则跳过, 避免反复 down/up"""
        if self._iface_bitrate == bitrate:
            return
        cmds = [
            ["ip", "link", "set", self.channel, "down"],
            ["ip", "link", "set", self.channel, "up", "type", "can", "bitrate", str(bitrate)],
        ]
        for cmd in cmds:
            try:
                subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5)
            except Exception as e:
                self._log.warning(f"[OBD] {' '.join(cmd)} 失败: {e}")
        self._iface_bitrate = bitrate
        time.sleep(0.2)   # 等接口稳定后再发帧

    # ---- 内部: ISO-TP ----
    def _send_frame(self, arb_id, data, ext):
        self._bus.send(can.Message(arbitration_id=arb_id, data=data, is_extended_id=ext))

    def _iso_tp(self, req_data, timeout=0.2):
        """发送 ISO-TP 请求, 返回重组后的数据字节 (含 模式响应字节+PID), 失败返回 None"""
        # 清空接收缓冲, 避免上一次请求的迟到应答串扰本次解码
        try:
            while self._bus.recv(timeout=0) is not None:
                pass
        except Exception:
            pass
        try:
            self._send_frame(self._req_id, req_data, self._ext)
        except Exception:
            return None
        deadline = time.time() + timeout
        resp_id = None
        buf = b""
        total = None
        while time.time() < deadline:
            try:
                msg = self._bus.recv(timeout=0.05)
            except Exception:
                return None
            if msg is None:
                continue
            d = bytes(msg.data)
            if not d:
                continue
            pci = d[0]
            t = pci >> 4
            if t == 0x0:                      # 单帧
                if resp_id is None:
                    resp_id = msg.arbitration_id
                elif msg.arbitration_id != resp_id:
                    continue
                n = pci & 0x0F
                return d[1:1 + n]
            elif t == 0x1:                    # 首帧
                if resp_id is None:
                    resp_id = msg.arbitration_id
                elif msg.arbitration_id != resp_id:
                    continue
                total = ((pci & 0x0F) << 8) | d[1]
                buf = d[2:]
                try:                          # 回送流控, 请求后续帧
                    self._send_frame(resp_id,
                                     [0x30, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00],
                                     self._ext)
                except Exception:
                    pass
            elif t == 0x2:                    # 连续帧
                if resp_id is None or msg.arbitration_id != resp_id or total is None:
                    continue
                buf += d[1:]
            else:
                continue
            if total is not None and len(buf) >= total:
                return buf[:total]
        return None

    # ---- 内部: 探测 / PID ----
    def _detect(self):
        """依次尝试 4 种 CAN 组合, 命中返回 True"""
        if can is None:
            self._log.warning("[OBD] python-can 未安装, OBD 功能不可用")
            return False
        for ext, br, name in CAN_CANDIDATES:
            self._close_bus()
            self._bring_up(br)
            try:
                self._bus = can.Bus(interface="socketcan", channel=self.channel)
            except Exception:
                self._bus = None
                continue
            self._ext = ext
            self._req_id = REQ_ID_29 if ext else REQ_ID_11
            payload = self._iso_tp([0x02, 0x01, 0x00, 0, 0, 0, 0, 0], timeout=0.4)
            if payload:
                self._bitrate = br
                self.protocol = name
                self._log.info(f"[OBD] 检测到协议: {name}")
                return True
        self._close_bus()
        return False

    def _poll_once(self):
        result = []
        for pid, key, name, unit, dec in PID_SPECS:
            payload = self._iso_tp([0x02, 0x01, pid, 0, 0, 0, 0, 0], timeout=0.12)
            # 应答格式: 41 <PID> <data...>; 校验后只取数据字节解码
            if not payload or len(payload) < 2 or payload[0] != 0x41 or payload[1] != pid:
                continue
            data = payload[2:]
            if not data:
                continue
            try:
                val = dec(data)
            except Exception:
                continue
            if isinstance(val, float):
                val = round(val, 1) if abs(val) >= 100 else round(val, 2)
            result.append({"key": key, "name": name, "value": val, "unit": unit})
        return result

    def _read_dtc(self):
        """读取故障码 (模式 03)
        注意: 模式 03 无 PID 参数, ISO-TP 单帧长度必须为 1 (即 [0x01, 0x03]);
        若误发成长度 2 ([0x02, 0x03, 0x00]), 部分 ECU/模拟器会返回错误应答。
        """
        payload = self._iso_tp([0x01, 0x03, 0, 0, 0, 0, 0, 0], timeout=0.5)
        if not payload or payload[0] != 0x43:
            return None
        count = payload[1] if len(payload) > 1 else 0
        codes = []
        for i in range(count):
            idx = 2 + i * 2
            if idx + 1 < len(payload):
                codes.append(_decode_dtc(payload[idx], payload[idx + 1]))
        return codes

    # ---- 内部: 主线程 ----
    def _update_engine_status(self, items):
        """有实时数据时按转速判定运行/熄火"""
        rpm = next((it["value"] for it in items if it["key"] == "rpm"), None)
        if rpm is None:
            return
        new = "运行" if rpm > 0 else "熄火"
        if new != self._engine_status:
            self._log.info("[OBD] 发动机" + ("点火启动" if new == "运行" else "熄火"))
        self._engine_status = new

    def _run(self):
        self._log.info("[OBD] 启动, 接口=" + self.channel)
        fail_count = 0
        while self._running:
            if self._bus is None:
                if not self._detect():
                    self._online = False
                    time.sleep(3)
                    continue
            try:
                items = self._poll_once()
            except Exception as e:
                self._log.warning(f"[OBD] 读取异常: {e}")
                items = []

            with self._lock:
                if items:
                    self._items = items
                    fail_count = 0
                    self._online = True
                    self._update_engine_status(items)
                else:
                    fail_count += 1
                    self._online = False
                    # 连续 3 次无应答: 清空实时值避免陈旧, 并将"运行"判为熄火
                    if fail_count == 3:
                        self._items = []
                        if self._engine_status == "运行":
                            self._log.info("[OBD] 发动机熄火 (ECU 停止应答)")
                            self._engine_status = "熄火"

            # 连续失败过多 → 重新探测 (可能换车/换协议)
            if fail_count >= 15:
                self._log.warning("[OBD] 连续无应答, 重新探测协议...")
                self._close_bus()
                fail_count = 0

            # 故障码: 每 5 秒读一次 (变化不快, 无需高频)
            now = time.time()
            if self._online and now - self._last_dtc_check >= 5:
                self._last_dtc_check = now
                codes = self._read_dtc()
                if codes is not None:
                    with self._lock:
                        if codes != self._dtc:
                            self._log.info("[OBD] 故障码: " +
                                           (",".join(codes) if codes else "无"))
                            self._dtc = codes

            time.sleep(self.poll_interval)
        self._close_bus()
        self._log.info("[OBD] 已停止")
