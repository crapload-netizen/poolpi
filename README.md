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
*Note: The app is configured to listen on all interfaces (`0.0.0.0`) on the port configured in `config.json`.*

---

## 🔒 Port and HTTPS/SSL Configuration

By default, the server is configured to run securely on standard web ports: **HTTP (Port `80`) automatically redirecting to HTTPS (Port `443`)**.

You can fully customize your ports, protocols, and certificates in `config.json` inside the `"web"` section:

```json
  "web": {
    "http_port": 80,
    "https_port": 443,
    "ssl_enabled": true,
    "ssl_cert_path": null,
    "ssl_key_path": null
  }
```

### 1. HTTP-to-HTTPS Dual Port Redirection
When `"ssl_enabled"` is set to `true`:
- The main secure dashboard runs on your `"https_port"` (default `443`).
- A background **redirect server** automatically runs on your `"http_port"` (default `80`). 
- If any device tries to connect via standard HTTP (e.g. typing `http://poolpi.local` or just `poolpi.local` on a phone browser), the server will immediately redirect them to the secure HTTPS port!

### 2. Changing Ports (e.g. Non-Sudo Ports)
If you don't want to run the web server as administrator, you can change the ports to values above `1024` (e.g., HTTP `8080` and HTTPS `8443`):
```json
  "web": {
    "http_port": 8080,
    "https_port": 8443,
    "ssl_enabled": true
  }
```

*⚠️ **Linux Privilege Note (Sudo / Root)**: On Linux and Raspberry Pi, binding to ports below `1024` (like standard web ports `80` and `443`) is restricted to the root user. If you use ports `80` and `443`, you must run your script with `sudo` (e.g., `sudo venv/bin/python app.py`) or configure your systemd service to run as `User=root` instead of `User=scott`.*

### 3. SSL/HTTPS Certificate Options
- **Option A: Auto-generated Adhoc Certificates (Zero Config)**
  - Keep `"ssl_cert_path"` and `"ssl_key_path"` as `null` (or `None` in python default config).
  - The server will automatically generate a self-signed SSL certificate on the fly using `pyopenssl` when starting! *(Note: Since it is self-signed, your browser will show a standard certificate warning when you first connect; you can safely click "Advanced -> Proceed" or bypass it).*
  
- **Option B: Using Your Own Custom Certificates (No Warnings)**
  - Set `"ssl_enabled"` to `true`.
  - Enter the absolute paths to your custom certificate and private key files:
    ```json
    "ssl_cert_path": "/home/scott/poolpi/cert.pem",
    "ssl_key_path": "/home/scott/poolpi/key.pem"
    ```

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

2. Paste the following configuration (tailored here for your username `scott` and directory `/home/scott/poolpi`):
   ```ini
   [Unit]
   Description=Century GreenLink Pool Pump Controller
   After=network.target

   [Service]
   Type=simple
   # Note: Running on ports below 1024 (like 80 & 443) requires root privileges
   User=root
   WorkingDirectory=/home/scott/poolpi
   ExecStart=/home/scott/poolpi/venv/bin/python /home/scott/poolpi/app.py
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

The serial controller implements the **native, custom Century V-Green serial protocol** (as outlined in the official `'Gen3 EPC Modbus Communication Protocol _Rev4.17'` documentation):
- **Slave Address**: The official protocol lists the default slave address as **`0x15` (decimal 21)** (which we have pre-configured in `config.json` so it works out-of-the-box).
- **Run (Go) Command**: Function code `0x41`
- **Stop Command**: Function code `0x42`
- **Set Demand (RPM)**: Function code `0x44` (scaled internally by the motor as `RPM * 4`)
- **Read Sensor Telemetry (Actual RPM)**: Function code `0x45`, Page 0, Address 0 (scaled as `Value / 4`)
- **Diagnostic Polling (Amps, Volts, Temp, Hours)**: Handled seamlessly via sensor Page 0 reads!
