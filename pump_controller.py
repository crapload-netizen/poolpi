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

            return {
                "running": self.running,
                "current_rpm": self.current_rpm,
                "target_rpm": self.target_rpm,
                "power_watts": power_watts,
                "connected": self.connected,
                "controller_type": "Mock (Simulated)"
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

    def _send_modbus_command(self, function_code: int, start_register: int, value: int) -> bytes:
        """
        Constructs and sends a standard Modbus RTU command, and waits for a response.
        Handles thread-safe locking and CRC calculation.
        """
        if not self.ser or not self.ser.is_open:
            logger.error("Serial port is closed. Cannot send Modbus command.")
            return b""

        # Modbus Write Single Register (0x06) frame:
        # [SlaveAddr] [FuncCode] [RegHi] [RegLo] [ValHi] [ValLo] [CRCLo] [CRCHi]
        payload = bytes([
            self.slave_address,
            function_code,
            (start_register >> 8) & 0xFF,
            start_register & 0xFF,
            (value >> 8) & 0xFF,
            value & 0xFF
        ])
        
        crc = calculate_modbus_crc(payload)
        full_packet = payload + crc

        try:
            logger.info(f"Sending Modbus Command: {full_packet.hex().upper()}")
            self.ser.reset_input_buffer()
            self.ser.write(full_packet)
            self.ser.flush()
            
            # Wait for response (standard Modbus RTU response size for 0x06 is 8 bytes)
            response = self.ser.read(8)
            if response:
                logger.info(f"Received Modbus Response: {response.hex().upper()}")
                # Validate response CRC
                if len(response) >= 3:
                    calc_crc = calculate_modbus_crc(response[:-2])
                    if calc_crc == response[-2:]:
                        return response
                    else:
                        logger.error("Response CRC verification failed.")
            else:
                logger.warning("No response received from pump (timeout).")
        except Exception as e:
            logger.error(f"Error during Modbus transaction: {e}")
            
        return b""

    def set_speed(self, rpm: int) -> bool:
        """
        Sets the pump motor speed (RPM).
        For Century V-Green / GreenLink systems, this is typically done by writing
        the speed to Modbus Register 0x0101 (or custom register based on documentation).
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
            
            # Register 0x0101: Speed RPM command
            # Register 0x0100: Run Command (1 = Start, 0 = Stop)
            # Let's write the Run command first if speed > 0, then the speed.
            # If speed is 0, we send a Stop command or write 0.
            
            success = True
            if rpm > 0:
                # 1. Send Run/Start Command to Register 0x0100 (value = 1)
                run_res = self._send_modbus_command(0x06, 0x0100, 1)
                # 2. Write Target Speed to Register 0x0101 (value = rpm)
                speed_res = self._send_modbus_command(0x06, 0x0101, rpm)
                
                success = bool(run_res and speed_res)
                if success:
                    self.running = True
                    self.current_rpm = rpm # Immediately sync state, assuming command succeeded
            else:
                # Send Stop Command to Register 0x0100 (value = 0)
                # And write speed = 0 to Register 0x0101
                stop_res = self._send_modbus_command(0x06, 0x0100, 0)
                speed_res = self._send_modbus_command(0x06, 0x0101, 0)
                
                success = bool(stop_res)
                if success:
                    self.running = False
                    self.current_rpm = 0

            return success

    def stop(self) -> bool:
        return self.set_speed(0)

    def get_status(self) -> dict:
        """
        Polls the pump for speed and status parameters.
        If polling fails or is not fully supported by the wiring/motor model,
        it falls back to simulated metrics based on target_rpm.
        """
        with self._lock:
            # Century GreenLink / V-Green standard telemetry registers:
            # 0x0200: Actual Speed (RPM)
            # 0x0201: Power Consumption (Watts)
            # Let's attempt to read 2 registers starting at 0x0200 (Function Code 03)
            actual_rpm = self.target_rpm
            power_watts = 0
            polled_successfully = False

            if self.connected and self.ser and self.ser.is_open:
                # Read holding registers 0x0200 - 0x0201
                # Modbus Read Registers (0x03) frame:
                # [SlaveAddr] [03] [02] [00] [00] [02] [CRCLo] [CRCHi]
                payload = bytes([self.slave_address, 0x03, 0x02, 0x00, 0x00, 0x02])
                crc = calculate_modbus_crc(payload)
                full_packet = payload + crc
                
                try:
                    self.ser.reset_input_buffer()
                    self.ser.write(full_packet)
                    self.ser.flush()
                    # Modbus 0x03 read 2 registers response length:
                    # [SlaveAddr] [03] [ByteCount=4] [Reg1Hi] [Reg1Lo] [Reg2Hi] [Reg2Lo] [CRCLo] [CRCHi] = 9 bytes
                    response = self.ser.read(9)
                    if response and len(response) == 9:
                        calc_crc = calculate_modbus_crc(response[:-2])
                        if calc_crc == response[-2:]:
                            # Extract register values
                            actual_rpm = (response[3] << 8) | response[4]
                            power_watts = (response[5] << 8) | response[6]
                            polled_successfully = True
                            self.current_rpm = actual_rpm
                            self.running = (actual_rpm > 0)
                            logger.info(f"Polled telemetry: {actual_rpm} RPM, {power_watts} W")
                except Exception as e:
                    logger.debug(f"Telemetry polling error: {e}. Falling back to estimated values.")

            # Fallback calculations if serial polling fails
            if not polled_successfully:
                if self.target_rpm > 0:
                    # Soft ramp-up simulation for UI consistency if we aren't getting sensor feedback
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

            return {
                "running": self.running,
                "current_rpm": self.current_rpm,
                "target_rpm": self.target_rpm,
                "power_watts": power_watts,
                "connected": self.connected,
                "controller_type": f"GreenLink RS232/RS485 (Port: {self.port}, Addr: {self.slave_address})"
            }
