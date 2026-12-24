# -*- coding: utf-8 -*-
"""日志模块：文件轮转（10MB×5个=50MB）+ 控制台输出"""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_DIR = Path("/opt/daq/logs")
LOG_FILE = LOG_DIR / "daq.log"
MAX_BYTES = 10 * 1024 * 1024  # 10MB 单文件
BACKUP_COUNT = 5               # 保留5个历史文件 (总空间 ~60MB)

_logger = None


def setup_logging(name="daq", level=logging.INFO):
    """初始化日志系统，全局只调用一次"""
    global _logger

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    _logger = logging.getLogger(name)
    _logger.setLevel(level)

    # 避免重复添加 handler
    if _logger.handlers:
        return _logger

    # 文件 handler（轮转）
    fh = RotatingFileHandler(
        str(LOG_FILE),
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
    )
    fh.setLevel(level)
    fh.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))

    # 控制台 handler
    ch = logging.StreamHandler()
    ch.setLevel(level)
    ch.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    ))

    _logger.addHandler(fh)
    _logger.addHandler(ch)

    return _logger


def get_logger(name="daq"):
    """获取 logger 实例"""
    global _logger
    if _logger is None:
        return setup_logging(name)
    return _logger
