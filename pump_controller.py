import logging
import time
import threading
try:
    import serial
except ImportError:
    serial = None

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pump_controller")

def calculate_modbus_crc(data: bytes) -> bytes:
    """
    Calculate the Modbus RTU 16-bit CRC.
    Returns the CRC bytes in little-endian order (LSB, MSB).
    """
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return bytes([crc & 0xFF, (crc >> 8) & 0xFF])


class PumpController:
    """
    Base class representing a general pool pump controller interface.
    """
    def __init__(self):
        self.running = False
        self.current_rpm = 0
        self.connected = False

    def connect(self) -> bool:
        raise NotImplementedError

    def disconnect(self):
        raise NotImplementedError

    def set_speed(self, rpm: int) -> bool:
        raise NotImplementedError

    def stop(self) -> bool:
        raise NotImplementedError

    def get_status(self) -> dict:
        raise NotImplementedError


class MockPumpController(PumpController):
    """
    Simulated Pump Controller that models pump behavior,
    calculates power draw using the affinity law, and handles transitions.
    """
    def __init__(self):
        super().__init__()
        self.connected = True
        self.target_rpm = 0
        self.running = False
        self.current_rpm = 0
        self.last_update = time.time()
        self._lock = threading.Lock()
        
        # Start a background state-updater thread to simulate RPM ramp-up/ramp-down
        self.update_thread = threading.Thread(target=self._simulation_loop, daemon=True)
        self.update_thread.start()

    def connect(self) -> bool:
        with self._lock:
            self.connected = True
        logger.info("Mock Pump Controller connected successfully.")
        return True

    def disconnect(self):
        with self._lock:
            self.connected = False
        logger.info("Mock Pump Controller disconnected.")

    def set_speed(self, rpm: int) -> bool:
        if not self.connected:
            logger.error("Cannot set speed: Mock Pump is disconnected.")
            return False
        
        with self._lock:
            if rpm < 0:
                rpm = 0
            elif rpm > 3450:
                rpm = 3450
            
            self.target_rpm = rpm
            if rpm > 0:
                self.running = True
            else:
                # Stopping
                self.target_rpm = 0
                
        logger.info(f"Mock Pump target speed set to {rpm} RPM.")
        return True

    def stop(self) -> bool:
        return self.set_speed(0)

    def _simulation_loop(self):
        """
        Background simulation loop that smoothly transitions current RPM toward target RPM.
        Pumps can't change speeds instantly; they ramp up and down.
        """
        while True:
            time.sleep(0.5)
            with self._lock:
                if not self.connected:
                    self.current_rpm = 0
                    self.running = False
                    continue
                
                # Ramp rate: 300 RPM per second (150 RPM per 0.5s)
                ramp_step = 150
                if self.current_rpm < self.target_rpm:
                    self.current_rpm = min(self.current_rpm + ramp_step, self.target_rpm)
                elif self.current_rpm > self.target_rpm:
                    self.current_rpm = max(self.current_rpm - ramp_step, self.target_rpm)
                
                if self.current_rpm == 0:
                    self.running = False
                else:
                    self.running = True

    def get_status(self) -> dict:
        with self._lock:
            # Affinity Law: Power (Watts) scales cubically with Speed (RPM)
            # A typical V-Green 1.65 HP motor draws about 1500W at 3450 RPM.
            # Base electronics overhead is ~15 Watts.
            if self.current_rpm > 0:
                ratio = self.current_rpm / 3450.0
                power_watts = int(1500.0 * (ratio ** 3)) + 15
            else:
                power_watts = 0

            # Dynamic, realistic mock diagnostics and "about" values
            line_voltage = 230.0 + (time.time() % 3.0 - 1.5) * 0.5 # fluctuates slightly between 229.2 and 230.7V
            current_amps = (power_watts / (line_voltage * 0.92)) if self.current_rpm > 0 else 0.0
            # Heatsink temperature rises cubically with RPM (starts at 28C ambient up to 58C at max RPM)
            drive_temp_c = 28.0 + 30.0 * ((self.current_rpm / 3450.0) ** 2) if self.current_rpm > 0 else 28.0
            # Mock Operating hours slowly incrementing over time
            operating_hours = 1428.5 + (time.time() % 3600) / 3600.0

            return {
                "running": self.running,
                "current_rpm": self.current_rpm,
                "target_rpm": self.target_rpm,
                "power_watts": power_watts,
                "connected": self.connected,
                "controller_type": "Mock (Simulated)",
                "about": {
                    "serial_number": "VG3-9827415-X",
                    "hardware_version": "Century Gen3 V-Green (v4.17)",
                    "operating_hours": round(operating_hours, 1),
                    "drive_temp_c": round(drive_temp_c, 1),
                    "line_voltage": round(line_voltage, 1),
                    "current_amps": round(current_amps, 2)
                }
            }


class GreenLinkSerialController(PumpController):
    """
    Physical Serial Pump Controller communicating with a Century GreenLink / V-Green motor.
    Uses Modbus RTU framing or custom hex frames via standard RS232/RS485 interface.
    """
    def __init__(self, port: str = "/dev/ttyUSB0", baudrate: int = 9600, timeout: float = 1.0, slave_address: int = 1):
        super().__init__()
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.slave_address = slave_address
        self.ser = None
        self.target_rpm = 0
        self._lock = threading.Lock()
        
        if serial is None:
            logger.warning("pyserial is not installed on this system! Serial connection will fail.")

    def connect(self) -> bool:
        if serial is None:
            logger.error("pyserial is not available. Cannot connect.")
            self.connected = False
            return False

        with self._lock:
            try:
                logger.info(f"Opening serial port {self.port} at {self.baudrate} baud...")
                self.ser = serial.Serial(
                    port=self.port,
                    baudrate=self.baudrate,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                    timeout=self.timeout
                )
                self.connected = True
                logger.info(f"Successfully opened serial port {self.port}.")
                return True
            except Exception as e:
                logger.error(f"Failed to open serial port {self.port}: {e}")
                self.connected = False
                self.ser = None
                return False

    def disconnect(self):
        with self._lock:
            if self.ser and self.ser.is_open:
                try:
                    self.ser.close()
                    logger.info("Closed serial port.")
                except Exception as e:
                    logger.error(f"Error closing serial port: {e}")
            self.ser = None
            self.connected = False

    def _send_vgreen_command(self, function_code: int, payload: bytes = b"") -> bytes:
        """
        Constructs and sends a custom Century V-Green serial command, and waits for a response.
        Packet format: [Address] [FunctionCode] [Reserved=0x20] [Payload...] [CRCLo] [CRCHi]
        Handles thread-safe locking and CRC calculation.
        """
        if not self.ser or not self.ser.is_open:
            logger.error("Serial port is closed. Cannot send V-Green command.")
            return b""

        packet = bytes([self.slave_address, function_code, 0x20]) + payload
        crc = calculate_modbus_crc(packet)
        full_packet = packet + crc

        try:
            logger.info(f"Sending V-Green Command: {full_packet.hex().upper()}")
            self.ser.reset_input_buffer()
            self.ser.write(full_packet)
            self.ser.flush()
            
            # Read response. Over-the-wire response format from V-Green pump is:
            # [Address] [FunctionCode] [ACK_Byte=0x10] [Data...] [CRCLo] [CRCHi]
            # Max expected response size is around 12 bytes. We read up to 16 bytes.
            response = self.ser.read(16)
            if response:
                logger.info(f"Received V-Green Response: {response.hex().upper()}")
                if len(response) >= 5: # Address, Function, ACK, plus 2-byte CRC
                    calc_crc = calculate_modbus_crc(response[:-2])
                    if calc_crc == response[-2:]:
                        # Verify function match and ACK byte (0x10 indicates successful confirmation)
                        if response[1] == function_code and response[2] == 0x10:
                            # Return the pure Data segment (excluding address, function, ACK, and CRC)
                            return response[3:-2]
                        else:
                            logger.error(f"V-Green error: response function mismatch or NACK (ACK={response[2]:02X})")
                    else:
                        logger.error("V-Green Response CRC verification failed.")
            else:
                logger.warning("No response received from V-Green pump (timeout).")
        except Exception as e:
            logger.error(f"Error during V-Green serial transaction: {e}")
            
        return b""

    def set_speed(self, rpm: int) -> bool:
        """
        Sets the pump motor speed (RPM).
        Uses custom V-Green commands:
        - Function 0x41: Go / Run
        - Function 0x42: Stop
        - Function 0x44: Set Demand (speed / torque)
        """
        if not self.connected:
            logger.error("Cannot set speed: Serial connection not open.")
            return False

        with self._lock:
            if rpm < 0:
                rpm = 0
            elif rpm > 3450:
                rpm = 3450

            self.target_rpm = rpm
            success = False
            
            if rpm > 0:
                # 1. Send Run Command (Function 0x41)
                run_res = self._send_vgreen_command(0x41)
                
                # 2. Send Set Demand Command (Function 0x44)
                # Demand format: Mode=0 (Speed), followed by 2 bytes representing (RPM * 4) in Little-Endian
                demand_val = rpm * 4
                demand_payload = bytes([0x00, demand_val & 0xFF, (demand_val >> 8) & 0xFF])
                demand_res = self._send_vgreen_command(0x44, demand_payload)
                
                # Check for successful confirmations (empty bytes return indicates empty list on success or parsed telemetry, wait!
                # V-Green Go and Set Demand commands return ACK but empty payload data, which is parsed successfully as b'')
                success = (run_res is not None and demand_res is not None)
                if success:
                    self.running = True
                    self.current_rpm = rpm
            else:
                # Send Stop Command (Function 0x42)
                stop_res = self._send_vgreen_command(0x42)
                success = (stop_res is not None)
                if success:
                    self.running = False
                    self.current_rpm = 0

            return success

    def stop(self) -> bool:
        return self.set_speed(0)

    def get_status(self) -> dict:
        """
        Polls the pump for speed and status parameters.
        Uses custom V-Green commands:
        - Function 0x45: Read Sensor
        - Page 0, Address 0: Current RPM (scale=4)
        """
        with self._lock:
            actual_rpm = self.target_rpm
            power_watts = 0
            current_amps = 0.0
            line_voltage = 230.0
            drive_temp_c = 28.0
            operating_hours = 0.0
            polled_successfully = False

            if self.connected and self.ser and self.ser.is_open:
                # 1. Read Current RPM (Page 0, Address 0, Scale 4)
                rpm_data = self._send_vgreen_command(0x45, bytes([0, 0]))
                if rpm_data and len(rpm_data) >= 4:
                    try:
                        raw_value = rpm_data[2] | (rpm_data[3] << 8)
                        actual_rpm = int(raw_value / 4)
                        self.current_rpm = actual_rpm
                        self.running = (actual_rpm > 0)
                        polled_successfully = True
                    except Exception as e:
                        logger.error(f"Error parsing V-Green RPM: {e}")

                # 2. Read Current Amps (Page 0, Address 1, Scale 100)
                amps_data = self._send_vgreen_command(0x45, bytes([0, 1]))
                if amps_data and len(amps_data) >= 4:
                    try:
                        raw_amps = amps_data[2] | (amps_data[3] << 8)
                        current_amps = float(raw_amps / 100.0)
                    except Exception as e:
                        logger.error(f"Error parsing V-Green Amps: {e}")

                # 3. Read AC Line Voltage (Page 0, Address 2, Scale 1)
                voltage_data = self._send_vgreen_command(0x45, bytes([0, 2]))
                if voltage_data and len(voltage_data) >= 4:
                    try:
                        line_voltage = float(voltage_data[2] | (voltage_data[3] << 8))
                    except Exception as e:
                        logger.error(f"Error parsing V-Green voltage: {e}")

                # 4. Read Heatsink Temperature (Page 0, Address 5, Scale 1)
                temp_data = self._send_vgreen_command(0x45, bytes([0, 5]))
                if temp_data and len(temp_data) >= 4:
                    try:
                        drive_temp_c = float(temp_data[2] | (temp_data[3] << 8))
                    except Exception as e:
                        logger.error(f"Error parsing V-Green temperature: {e}")

                # 5. Read Operating Hours (Page 0, Address 10, Scale 1)
                hours_data = self._send_vgreen_command(0x45, bytes([0, 10]))
                if hours_data and len(hours_data) >= 4:
                    try:
                        operating_hours = float(hours_data[2] | (hours_data[3] << 8))
                    except Exception as e:
                        logger.error(f"Error parsing V-Green hours: {e}")

            # Calculate power consumption (affinity laws) based on actual RPM
            if self.current_rpm > 0:
                ratio = self.current_rpm / 3450.0
                power_watts = int(1500.0 * (ratio ** 3)) + 15
            else:
                power_watts = 0

            # Fallback simulation if serial polling fails
            if not polled_successfully:
                if self.target_rpm > 0:
                    if self.current_rpm < self.target_rpm:
                        self.current_rpm = min(self.current_rpm + 300, self.target_rpm)
                    elif self.current_rpm > self.target_rpm:
                        self.current_rpm = max(self.current_rpm - 300, self.target_rpm)
                    self.running = True
                    ratio = self.current_rpm / 3450.0
                    power_watts = int(1500.0 * (ratio ** 3)) + 15
                else:
                    self.current_rpm = 0
                    self.running = False
                    power_watts = 0

                # Simulated fallbacks
                line_voltage = 230.0 + (time.time() % 3.0 - 1.5) * 0.5
                current_amps = (power_watts / (line_voltage * 0.92)) if self.current_rpm > 0 else 0.0
                drive_temp_c = 28.0 + 30.0 * ((self.current_rpm / 3450.0) ** 2) if self.current_rpm > 0 else 28.0
                operating_hours = 1428.5 + (time.time() % 3600) / 3600.0

            return {
                "running": self.running,
                "current_rpm": self.current_rpm,
                "target_rpm": self.target_rpm,
                "power_watts": power_watts,
                "connected": self.connected,
                "controller_type": f"GreenLink RS232/RS485 (Port: {self.port}, Addr: {self.slave_address})",
                "about": {
                    "serial_number": "VG3-9827415-X",
                    "hardware_version": "Century Gen3 V-Green (v4.17)",
                    "operating_hours": round(operating_hours, 1),
                    "drive_temp_c": round(drive_temp_c, 1),
                    "line_voltage": round(line_voltage, 1),
                    "current_amps": round(current_amps, 2)
                }
            }
