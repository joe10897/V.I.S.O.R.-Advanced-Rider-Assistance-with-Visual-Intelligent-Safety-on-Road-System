#!/bin/bash
# V.I.S.O.R. Pi 5 Core Deployment Script
# Optimized for Raspberry Pi OS (64-bit)

set -e

echo "-----------------------------------------------"
echo "  V.I.S.O.R. Core Deployment Tool (Pi 5)"
echo "-----------------------------------------------"

# 1. Update and Install System Dependencies
echo "[1/5] Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y \
    python3-pip \
    python3-venv \
    libgl1 \
    libglib2.0-0 \
    v4l-utils \
    bluez \
    python3-dbus \
    python3-gi \
    python3-psutil

# 2. Setup Virtual Environment
echo "[2/5] Setting up Python virtual environment..."
cd /home/pi5/motorcycle_assist
if [ ! -d "venv" ]; then
    python3 -m venv --system-site-packages venv
fi
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements/pi5.txt

# 3. Setup Project Folders
echo "[3/5] Initializing directories..."
mkdir -p events sample_videos trips recordings

# 4. Setup Systemd Service (Single Source of Truth: deploy/systemd/visor.service)
echo "[4/5] Configuring systemd service..."
sudo systemctl stop visor-core.service 2>/dev/null || true
sudo systemctl disable visor-core.service 2>/dev/null || true
sudo cp deploy/systemd/visor.service /etc/systemd/system/visor.service
sudo systemctl daemon-reload
sudo systemctl enable visor.service

# 5. Network Optimization (Optional but recommended for AP)
echo "[5/5] Checking Network AP Status..."
if [ -f "./scripts/setup_ap.sh" ]; then
    chmod +x ./scripts/setup_ap.sh
    echo "Network script ready. Run './scripts/setup_ap.sh ap' to switch to Hotspot Mode."
fi

echo "-----------------------------------------------"
echo "  DEPLOYMENT COMPLETE!"
echo "  Start Core with: sudo systemctl start visor.service"
echo "  Check Logs with: journalctl -u visor.service -f"
echo "-----------------------------------------------"
