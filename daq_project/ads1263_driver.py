# -*- coding: utf-8 -*-
"""
ADS1263 10通道ADC SPI驱动 (微雪 High-Precision AD HAT)
基于 TI ADS1263 32位高精度ADC + 微雪采集板 (直插40pin)
接口兼容原 ADS8688: open/close/init/set_channel_range/read_all_voltages

通道映射 (10路单端, 均以 AINCOM 为参考):
  CH0-CH7 : AIN0-AIN7
  CH8     : AIN8
  CH9     : AIN9

量程说明: ADS1263 为高精度ADC (PGA bypass, 参考 = AVDD-AVSS ≈ 5.08V),
          无逐通道量程寄存器, set_channel_range 为空操作(保持接口兼容)。
"""

import time

import RPi.GPIO as GPIO
import spidev

# ---- 引脚 (BCM) ----
RST_PIN = 18
CS_PIN = 22
DRDY_PIN = 17

# ---- 命令 ----
CMD_RESET = 0x06
CMD_START1 = 0x08
CMD_STOP1 = 0x0A
CMD_RDATA1 = 0x12

# ---- 寄存器 ----
REG_ID = 0x00
REG_MODE0 = 0x03
REG_MODE1 = 0x04
REG_MODE2 = 0x05
REG_INPMUX = 0x06
REG_REFMUX = 0x0F

# ---- 配置常量 (已在树莓派实测验证) ----
MODE2_400SPS = 0x88  # PGA bypass + GAIN1 + 400SPS
MODE1_FIR = 0x84     # FIR 数字滤波器
MODE0_35US = 0x03    # 转换延时 35us
REFMUX_VDD = 0x24    # 参考电压 = AVDD-AVSS

FULL_SCALE = 0x7FFFFFFF          # 32位ADC满量程码
DEFAULT_REF_VOLTAGE = 5.12       # 参考电压 = AVDD-AVSS, 实测 5V轨=5.12V
CHANNEL_COUNT = 10               # 10路单端


class ADS1263:
    """ADS1263 SPI 驱动 (user-space spidev + 软件CS)"""

    def __init__(self, bus=0, device=0, speed=2000000, ref_voltage=None):
        self._bus = bus
        self._device = device
        self._speed = speed
        self.ref_voltage = ref_voltage or DEFAULT_REF_VOLTAGE
        self.spi = None

    def open(self):
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        GPIO.setup(RST_PIN, GPIO.OUT)
        GPIO.setup(CS_PIN, GPIO.OUT)
        GPIO.setup(DRDY_PIN, GPIO.IN, pull_up_down=GPIO.PUD_UP)
        GPIO.output(CS_PIN, GPIO.HIGH)

        self.spi = spidev.SpiDev()
        self.spi.open(self._bus, self._device)
        self.spi.max_speed_hz = self._speed
        self.spi.mode = 0b01  # CPOL=0, CPHA=1
        self.spi.bits_per_word = 8

    def close(self):
        if self.spi:
            self.spi.close()
            self.spi = None
        GPIO.cleanup()

    # ---------- 底层 SPI 操作 ----------
    def _write_cmd(self, cmd):
        GPIO.output(CS_PIN, GPIO.LOW)
        self.spi.writebytes([cmd])
        GPIO.output(CS_PIN, GPIO.HIGH)

    def _write_reg(self, reg, data):
        GPIO.output(CS_PIN, GPIO.LOW)
        self.spi.writebytes([0x40 | reg, 0x00, data])
        GPIO.output(CS_PIN, GPIO.HIGH)

    def _read_reg(self, reg):
        GPIO.output(CS_PIN, GPIO.LOW)
        self.spi.writebytes([0x20 | reg, 0x00])
        val = self.spi.readbytes(1)[0]
        GPIO.output(CS_PIN, GPIO.HIGH)
        return val

    def _wait_drdy(self, timeout=400000):
        for _ in range(timeout):
            if GPIO.input(DRDY_PIN) == 0:
                return True
        return False

    def _read_adc1(self):
        """RDATA1: 返回32位有符号ADC码 (含状态字节与CRC帧)"""
        GPIO.output(CS_PIN, GPIO.LOW)
        while True:
            self.spi.writebytes([CMD_RDATA1])
            status = self.spi.readbytes(1)[0]
            if status & 0x40:  # bit6: 新数据可用
                break
        buf = self.spi.readbytes(5)  # 4字节数据 + 1字节CRC
        GPIO.output(CS_PIN, GPIO.HIGH)
        val = (buf[0] << 24) | (buf[1] << 16) | (buf[2] << 8) | buf[3]
        if val & 0x80000000:
            val -= 0x100000000
        return val

    # ---------- 初始化 ----------
    def _reset(self):
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.2)
        GPIO.output(RST_PIN, GPIO.LOW)
        time.sleep(0.2)
        GPIO.output(RST_PIN, GPIO.HIGH)
        time.sleep(0.2)

    def init(self):
        self._reset()
        chip_id = self._read_reg(REG_ID) >> 5
        if chip_id != 1:
            raise RuntimeError(f"ADS1263 ChipID 校验失败: {chip_id} (期望1)")

        self._write_cmd(CMD_STOP1)
        self._write_reg(REG_MODE2, MODE2_400SPS)
        self._write_reg(REG_REFMUX, REFMUX_VDD)
        self._write_reg(REG_MODE0, MODE0_35US)
        self._write_reg(REG_MODE1, MODE1_FIR)
        self._write_cmd(CMD_START1)
        time.sleep(0.5)

    def set_channel_range(self, ch, range_code):
        """ADS1263 无逐通道量程寄存器, 空操作(保持接口兼容)"""
        pass

    # ---------- 采集 ----------
    def read_channel(self, ch):
        """读取指定通道ADC码 (0-9, 单端 AINx vs AINCOM)"""
        if not 0 <= ch <= 9:
            raise ValueError(f"通道超出范围: {ch}")
        self._write_reg(REG_INPMUX, (ch << 4) | 0x0a)
        # 丢弃切换前旧通道的残留数据(若DRDY已为低), 再等新通道转换完成
        if self._wait_drdy():
            self._read_adc1()
        if not self._wait_drdy():
            raise TimeoutError(f"CH{ch} DRDY 超时")
        return self._read_adc1()

    def read_voltage(self, ch):
        """读取指定通道电压值"""
        code = self.read_channel(ch)
        return code * self.ref_voltage / FULL_SCALE

    def read_all_voltages(self, range_map=None):
        """一次读取全部 10 通道电压值 [CH0..CH9]"""
        return [self.read_voltage(ch) for ch in range(CHANNEL_COUNT)]
