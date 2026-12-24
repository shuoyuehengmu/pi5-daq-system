# -*- coding: utf-8 -*-
"""邮件推送模块：定时汇总报告 + 阈值告警"""

import smtplib
import threading
import time
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime

_log = logging.getLogger("daq")


class EmailPusher:
    def __init__(self, config):
        self.enabled = config.get("enabled", False)
        self.smtp_server = config.get("smtp_server", "smtp.qq.com")
        self.smtp_port = config.get("smtp_port", 465)
        self.sender = config.get("sender", "")
        self.password = config.get("password", "")
        self.receivers = config.get("receivers", [])
        self.report_interval = config.get("report_interval_minutes", 60) * 60
        self._last_report = time.time()  # 进程启动即计时, 避免每次重启都立即发一封报告
        self._latest = None  # 最新一帧数据快照 (定时报告只发最新, 不累积历史)

    def configure(self, cfg):
        self.enabled = cfg.get("enabled", False)
        self.smtp_server = cfg.get("smtp_server", self.smtp_server)
        self.smtp_port = cfg.get("smtp_port", self.smtp_port)
        self.sender = cfg.get("sender", self.sender)
        self.password = cfg.get("password", self.password)
        self.receivers = cfg.get("receivers", self.receivers)
        self.report_interval = cfg.get("report_interval_minutes", 60) * 60

    def _send(self, subject, body, attach=None):
        """异步发送: 立即返回, 真正的 SMTP 收发在后台线程执行, 避免阻塞采集主循环。
        attach: (filename, bytes) 元组, 作为 CSV 附件; None 表示无附件
        """
        if not self.enabled or not self.sender or not self.receivers:
            _log.debug("[Email] 未配置或已禁用")
            return False
        threading.Thread(target=self._send_sync, args=(subject, body, attach),
                         daemon=True).start()
        return True

    def _send_sync(self, subject, body, attach=None):
        try:
            msg = MIMEMultipart()
            msg["From"] = self.sender
            msg["To"] = ",".join(self.receivers)
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "plain", "utf-8"))
            if attach:
                fname, data = attach
                part = MIMEBase("application", "octet-stream")
                part.set_payload(data)
                encoders.encode_base64(part)
                part.add_header("Content-Disposition", "attachment", filename=fname)
                msg.attach(part)
            with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port, timeout=10) as s:
                s.login(self.sender, self.password)
                s.sendmail(self.sender, self.receivers, msg.as_string())
            _log.info(f"[Email] 发送成功: {subject}" + (f" (附件 {attach[0]})" if attach else ""))
            return True
        except Exception as e:
            _log.error(f"[Email] 发送失败: {e}")
            return False

    def send_alarm(self, channel_name, value, threshold, unit="V", attach=None):
        """即时告警; attach=(filename, bytes) 可附带告警前若干分钟 CSV"""
        body = (
            f"告警触发时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"通道: {channel_name}\n"
            f"当前值: {value:.3f} {unit}\n"
            f"阈值: {threshold:.3f} {unit}\n"
        )
        if attach:
            body += f"\n附件: {attach[0]} (告警前数据)\n"
        self._send(f"[告警] {channel_name} 超限", body, attach=attach)

    def send_dtc_alarm(self, codes, attach=None):
        """故障码告警: 出现新故障码时发送; codes 为逗号分隔的故障码字符串"""
        body = (
            f"告警触发时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"类型: OBD 故障码\n"
            f"故障码: {codes}\n"
        )
        if attach:
            body += f"\n附件: {attach[0]} (告警前数据)\n"
        self._send(f"[告警] OBD 故障码 {codes}", body, attach=attach)

    def record_summary(self, voltages, ch_configs, gps_data, obd_data=None):
        """保存最新一帧数据快照 (只保留最新, 不累积历史)"""
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{ts}]"
        for i, v in enumerate(voltages):
            ch = ch_configs.get(str(i))
            if ch and ch.get("name"):
                name = ch["name"]
                unit = ch.get("unit", "V")
                v_min = ch.get("sensor_v_min", 0)
                v_max = ch.get("sensor_v_max", 5)
                d_min = ch.get("sensor_display_min", 0)
                d_max = ch.get("sensor_display_max", 100)
                if v_max != v_min:
                    display = d_min + (v - v_min) / (v_max - v_min) * (d_max - d_min)
                else:
                    display = v
                line += f" {name}={display:.3f}{unit}"
            else:
                line += f" CH{i}={v:.3f}V"
        if gps_data and gps_data.get("latitude"):
            line += f" | GPS: {gps_data['latitude']},{gps_data['longitude']}"
        if obd_data:
            line += " | OBD: " + " ".join(
                f"{it['name']}={it['value']}{it['unit']}" for it in obd_data
            )
        self._latest = line

    def check_report(self):
        """检查是否需要发送定时报告，返回是否发送"""
        if self.report_interval <= 0:   # 间隔<=0 视为关闭定时报告, 防止每轮狂发
            return False
        now = time.time()
        if now - self._last_report >= self.report_interval and self._latest:
            self.send_report()
            self._last_report = now
            return True
        return False

    def send_report(self):
        """定时报告: 发送最新一帧数据快照 (不累积历史)"""
        if not self._latest:
            return
        body = (
            f"采集数据报告\n"
            f"发送时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"最新数据: {self._latest}\n"
        )
        self._send(f"[数据报告] {datetime.now().strftime('%Y-%m-%d %H:%M')}", body)
        self._latest = None

    def send_test(self):
        """发送测试邮件，用于验证配置（不受 enabled 开关限制），返回 (是否成功, 信息)"""
        if not self.sender or not self.receivers:
            return False, "发件邮箱或收件邮箱为空"
        msg = MIMEText(
            "DAQ 邮件配置测试成功！\n\n如果收到这封邮件，说明 SMTP 配置正确。",
            "plain", "utf-8",
        )
        msg["From"] = self.sender
        msg["To"] = ",".join(self.receivers)
        msg["Subject"] = "[DAQ测试] 邮件配置验证"
        try:
            with smtplib.SMTP_SSL(self.smtp_server, self.smtp_port, timeout=10) as s:
                s.login(self.sender, self.password)
                s.sendmail(self.sender, self.receivers, msg.as_string())
            _log.info("[Email] 测试邮件发送成功")
            return True, "测试邮件已发送，请查收邮箱"
        except smtplib.SMTPAuthenticationError as e:
            return False, f"账号认证失败({e.smtp_code})：请确认授权码正确、SMTP服务已开启"
        except Exception as e:
            return False, f"发送失败：{e}"
