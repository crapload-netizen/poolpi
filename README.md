# GreenLink Pool Pump Controller (Raspberry Pi & Phone Dashboard)

This project is a premium, lightweight, mobile-first pool pump controller built specifically for **Century GreenLink / V-Green variable-speed motors**. 

It runs on a **Raspberry Pi** and connects directly to the pump motor via an **RS232/RS485 serial connection**, providing a beautiful web-based control panel designed to be accessed easily from your smartphone, tablet, or desktop.

---

## 🌟 Key Features

- 📱 **Mobile-First Responsive Web Interface**: A modern, high-end dashboard styled with Tailwind CSS, optimized to act like a native app on your phone.
- ⚡ **Live Telemetry & Gauges**: Circular, animated dials for real-time Speed (RPM) and Power Consumption (Watts).
- 🕒 **Smart Background Scheduler**: Set start and end times with different target speeds. Includes robust handling for **overnight schedules** (e.g., 10:00 PM to 4:00 AM) and overlapping priorities.
- ⚡ **Touch Quick Presets**: Run pre-configured modes (e.g. Eco Low, High Filter, Max Priming) for a selected manual override duration.
- 🔄 **Hot-Reloading Hardware Configs**: Switch between **Simulated (Mock) Mode** and **Physical Serial Mode** right from the web UI; the system dynamically restarts drivers and serial connections without resetting the server.
- 🐍 **Thread-Safe Architecture**: Fully asynchronous controller polling, thread-safe configuration manager, and separate high-accuracy scheduler background thread to prevent lockups.

---

## 🔌 Hardware Wiring & Pi Serial Setup

Century V-Green motors support external controllers (like GreenLink) via RS485/RS232 communication interfaces. To connect your Raspberry Pi to the pump:

### 1. Hardware Connection (Wiring)
Typically, you'll use a **USB-to-RS485 converter** (recommended for robustness and noise isolation) or an **RS485/RS232 Pi Hat**.

* **V-Green Auxiliary Port Wiring**:
  - Locate the GreenLink communication connector terminals on your Century V-Green motor.
  - Connect **RS485 A (or +)** on the V-Green auxiliary block to **A (+)** on your USB-to-RS485 converter.
  - Connect **RS485 B (or -)** on the V-Green auxiliary block to **B (-)** on your USB-to-RS485 converter.
  - Connect the **GND** pin of both devices together to ensure a shared voltage ground baseline (crucial for long cable runs near high-voltage pumps).

### 2. Enable Serial Port on Raspberry Pi
By default, the Raspberry Pi uses its hardware serial port for the system console. To free it up for communication:

1. Open a terminal on your Pi and run:
   ```bash
   sudo raspi-config
   ```
2. Navigate to: **3 Interface Options** -> **I6 Serial Port**.
3. When asked: *Would you like a login shell to be accessible over serial?* -> Select **No**.
4. When asked: *Would you like the serial port hardware to be enabled?* -> Select **Yes**.
5. Save, exit, and reboot your Raspberry Pi:
   ```bash
   sudo reboot
   ```

*(Note: If you use a USB-to-RS485 adapter, it will automatically register as `/dev/ttyUSB0` or `/dev/ttyUSB1` without needing to configure `raspi-config`.)*

---

## 🚀 Quick Start (Installation & Execution)

### 1. Clone & Set Up Virtual Environment
On your Raspberry Pi, run the following commands:

```bash
# Navigate to your user home or projects directory
cd ~

# Install Python 3 venv and dependencies if missing
sudo apt-get update
sudo apt-get install python3-pip python3-venv git -y

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install required dependencies
pip install -r requirements.txt
```

### 2. Start the App
Run the Flask server:
```bash
python app.py
```
*Note: The app is configured to listen on all interfaces (`0.0.0.0`) on port `5000`.*

---

## 📱 Accessing from Your Phone

To control your pool pump right from your mobile phone:

1. Connect your phone to the **same Wi-Fi network** as your Raspberry Pi.
2. Find your Raspberry Pi's local IP address by running `hostname -I` in the Pi terminal (e.g., `192.168.1.15`).
3. Open the web browser on your phone and enter:
   ```text
   http://<YOUR_PI_IP>:5000
   ```
   *(For example: `http://192.168.1.15:5000`)*
4. **Tip**: Save this page to your phone's home screen ("Add to Home Screen" option in Safari/Chrome) to launch it like a native pool app!

---

## ⚙️ Running as a Headless Background Service (Systemd)

To make sure the pump controller starts automatically when the Raspberry Pi boots and runs reliably in the background, set it up as a systemd service:

1. Create a service file:
   ```bash
   sudo nano /etc/systemd/system/poolpump.service
   ```

2. Paste the following configuration (replace `/home/pi` with your actual directory path if different):
   ```ini
   [Unit]
   Description=Century GreenLink Pool Pump Controller
   After=network.target

   [Service]
   Type=simple
   User=pi
   WorkingDirectory=/home/pi
   ExecStart=/home/pi/venv/bin/python /home/pi/app.py
   Restart=on-failure
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```

3. Enable and start the service:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable poolpump.service
   sudo systemctl start poolpump.service
   ```

4. Check the logs/status to ensure it's running successfully:
   ```bash
   sudo systemctl status poolpump.service
   ```

---

## 🛠️ Software Protocol Configuration
Under **Hardware Settings** in the dashboard, you can hot-swap the serial connection variables or switch back to **Simulated (Mock) Mode** to test schedule changes, power draw estimations, and custom overrides locally without any wiring attached.
The serial controller implements a standard Modbus RTU telemetry-ready framing driver, sending writes to Register `0x0100` (Run/Stop) and `0x0101` (Speed RPM command), and polling telemetry from registers `0x0200` & `0x0201` for actual RPM/Watts.
