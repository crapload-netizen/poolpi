# PoolPi Hardware Installation, Deployment & Wiring Manual

This document serves as the official, factual deployment and hardware installation manual for the PoolPi Century V-Green variable-speed motor controller.

---

## 1. Operating System Installation (Raspberry Pi)

### Recommended OS Image
- **Raspberry Pi OS Lite (64-bit)**: Minimal Debian-based distribution. It contains no Graphical User Interface (desktop), optimizing system RAM, CPU cycles, and reducing SD card writes.

### Headless Configuration (via Raspberry Pi Imager)
1. Download and open **Raspberry Pi Imager** on your PC.
2. Choose your Raspberry Pi Device and select **Raspberry Pi OS Lite (64-bit)** under OS options.
3. Click the **OS Customization (Gear Icon)** before writing:
   - **General Tab**:
     - Set hostname to `poolpi.local`.
     - Configure your local Wi-Fi SSID and Password.
     - Set your Time Zone and Keyboard Layout.
   - **Services Tab**:
     - Check **Enable SSH** and select **Use password authentication**.
4. Burn the image to your SD card.

---

## 2. Directory Setup & Environment Initialization on the Pi

Once the Pi is booted and connected to your network, SSH into the device and execute the following commands to initialize the project folder and dependencies:

```bash
# 1. Navigate to your user home directory
cd /home/scott

# 2. Create the project folder (if not already copied)
mkdir -p poolpi

# 3. Enter the project folder
cd poolpi

# 4. Create the Python 3 virtual environment
python3 -m venv venv

# 5. Activate the virtual environment
source venv/bin/activate

# 6. Install the project requirements (Flask, pyserial, pyopenssl)
pip install -r requirements.txt
```

*Note: If `python3 -m venv` fails, install the required system package first: `sudo apt install python3-venv -y`.*

---

## 3. PC-to-Pi Deployment Methods

### Method A: Secure Copy (SCP) via PowerShell (Command Line)
Execute this command on your Windows PC to copy the entire project directory over the local network:
```powershell
scp -r c:\Users\scott\poolpi scott@poolpi.local:/home/scott/
```

### Method B: Graphical Drag-and-Drop (SFTP)
- **Tool**: Use WinSCP or FileZilla.
- **Protocol**: SFTP (Port 22)
- **Hostname**: `poolpi.local` or the Pi's local IP address.
- **Credentials**: Use the SSH username (`scott`) and password configured during OS imaging.

---

## 4. Background Daemon Configuration (Systemd)

To ensure the PoolPi web server starts automatically on system boot and auto-recovers from failures:

1. Create the systemd service unit file:
   ```bash
   sudo nano /etc/systemd/system/poolpump.service
   ```
2. Paste the exact configuration below:
   ```ini
   [Unit]
   Description=Century GreenLink Pool Pump Controller
   After=network.target

   [Service]
   Type=simple
   User=root
   WorkingDirectory=/home/scott/poolpi
   ExecStart=/home/scott/poolpi/venv/bin/python /home/scott/poolpi/app.py
   Restart=on-failure
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```
3. Save and close (`Ctrl+O`, `Enter`, `Ctrl+X`).
4. Register, enable, and launch the service:
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable poolpump.service
   sudo systemctl start poolpump.service
   ```
5. Check status:
   ```bash
   sudo systemctl status poolpump.service
   ```

*Note: `User=root` is required in the service file to allow the Flask server to bind to standard restricted ports 80 and 443.*

---

## 5. Physical Wiring & Serial Specifications

The Century V-Green motor utilizes a custom serial communication protocol over a differential RS485 half-duplex bus.

### Required Hardware
- **Industrial Isolated USB-to-RS485 Converter**: Models utilizing the **FT232RL (FTDI)** or **CP2102** chips (such as the *Waveshare Industrial USB to RS485 Converter*) are highly recommended. These provide optical isolation to protect the Raspberry Pi from high-voltage surges, ground loops, and lightning transients.
- **Wire**: Shielded twisted-pair (STP) wire (e.g., 22AWG 2-conductor cable or a twisted pair from a Cat5/6 ethernet cable).

### Pin Mapping & Color Matching
Under the pump motor's terminal wiring cover, locate the custom communication block (V-Link/Automation terminals). Map those terminals to your USB-to-RS485 adapter as follows:

| Century V-Green Terminal | RS485 Adapter Terminal | Purpose |
|:---|:---|:---|
| **A** (or **+** / **D+**) | ➡️ **A+** | Non-Inverting Data Line |
| **B** (or **-** / **D-**) | ➡️ **B-** | Inverting Data Line |
| **GND** (or **COM**) | ➡️ **GND** | Signal Ground Reference (Required to prevent data corruption) |

---

## 6. Software Protocol Specifications (Factual Data)

The communication protocol implements standard Modbus RTU framing but utilizes custom function ranges rather than basic Modbus registers:

- **Baud Rate**: `9600` bps
- **Byte Format**: `8N1` (8 data bits, no parity, 1 stop bit)
- **Slave Address**: Default is **`21` (hex `0x15`)**. Addresses below `21` (except `0` for broadcast) are ignored by the motor's firmware.
- **Run (Go) Command**: Function `0x41` (payload is empty, Ack response byte is `0x10`).
- **Stop Command**: Function `0x42` (payload is empty, Ack response byte is `0x10`).
- **Set Demand (RPM)**: Function `0x44`. The motor scales speed as `RPM * 4`. Payload is a 3-byte structure: `[0x00, Demand_Low, Demand_High]`.
- **Read Sensor Telemetry**: Function `0x45`.
  - **RPM**: Polling Page 0, Address 0. Returns `[Page=0] [Address=0] [ValLo] [ValHi]`. The raw decoded value is divided by 4 to get actual RPM.
  - **Diagnostics**: Polling Page 0, Address 1 (Current Amps, scale 100), Address 2 (AC Line Voltage), Address 5 (Heatsink Temp C), and Address 10 (Total Operating Hours).

---

## 7. Weatherproofing & Physical Protection

1. **Enclosure**: Mount the Raspberry Pi and USB adapter inside an **IP65 or IP66 NEMA-rated plastic junction box** with a rubber sealing gasket and waterproof cable glands.
2. **Cable Entry**: Drill entry holes and mount cable glands **exclusively on the bottom** of the enclosure.
3. **Drip Loop**: Form a downward loop in all entering cables below the enclosure entry point. Rainwater will drip off the bottom of the loop instead of entering the glands.
4. **Corrosion Barrier**: Apply a light coating of **Dielectric Silicone Grease** to all exposed copper wire ends and screw terminals inside the pump's wiring cover to prevent oxidation caused by chlorine and acid fumes.
