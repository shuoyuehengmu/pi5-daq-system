#!/bin/bash
# ==========================================
# 树莓派 DAQ 系统一键部署脚本
# 在树莓派上以 root 或 sudo 执行:
#   chmod +x setup.sh && sudo ./setup.sh
# ==========================================

set -e
PROJECT_DIR="/opt/daq"

echo "=== DAQ 系统部署 ==="

# 1. 启用 SPI 和 UART
echo "[1/5] 启用 SPI 和串口..."
raspi-config nonint do_spi 0
raspi-config nonint do_serial 2

# 2. 安装系统依赖
echo "[2/5] 安装依赖..."
apt update -qq
apt install -y python3-pip python3-spidev i2c-tools

# 3. 复制项目文件
echo "[3/5] 部署项目文件..."
mkdir -p "$PROJECT_DIR"
cp -r ./* "$PROJECT_DIR/"
mkdir -p "$PROJECT_DIR/data"
chmod -R 755 "$PROJECT_DIR"

# 4. 安装 Python 依赖
echo "[4/5] 安装 Python 包..."
cd "$PROJECT_DIR"
pip3 install -r requirements.txt --break-system-packages 2>/dev/null || pip3 install -r requirements.txt

# 5. 注册 systemd 服务
echo "[5/5] 注册自启动服务..."
cat > /etc/systemd/system/daq.service << 'EOF'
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
EOF

systemctl daemon-reload
systemctl enable daq
systemctl start daq

echo ""
echo "=== 部署完成 ==="
echo "Web 配置页面: http://$(hostname -I | awk '{print $1}'):8000"
echo ""
echo "管理命令:"
echo "  sudo systemctl start|stop|restart daq"
echo "  sudo systemctl status daq"
echo "  journalctl -u daq -f     # 查看日志"
