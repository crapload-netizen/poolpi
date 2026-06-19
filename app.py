import time
import uuid
import logging
from flask import Flask, jsonify, request, render_template
from config_manager import ConfigManager
from pump_controller import MockPumpController, GreenLinkSerialController
from scheduler import PumpScheduler

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("app")

app = Flask(__name__)

# Global instances
config_manager = ConfigManager()
controller = None
scheduler = None

def initialize_system():
    """
    Initializes (or re-initializes) the Pump Controller and Scheduler background threads
    based on the current settings in config.json.
    """
    global controller, scheduler
    
    logger.info("Initializing system components...")
    
    # 1. Stop scheduler if running
    if scheduler:
        logger.info("Stopping active scheduler service...")
        scheduler.stop()
        
    # 2. Disconnect existing controller
    if controller:
        logger.info("Disconnecting current pump controller...")
        controller.disconnect()
        
    # 3. Load configuration
    config = config_manager.load()
    mode = config.get("mode", "mock")
    
    # 4. Instantiate appropriate controller
    if mode == "serial":
        serial_cfg = config.get("serial", {})
        logger.info("Setting up GreenLink SERIAL pump controller...")
        controller = GreenLinkSerialController(
            port=serial_cfg.get("port", "/dev/ttyUSB0"),
            baudrate=serial_cfg.get("baudrate", 9600),
            timeout=serial_cfg.get("timeout", 1.0),
            slave_address=serial_cfg.get("slave_address", 1)
        )
    else:
        logger.info("Setting up simulated MOCK pump controller...")
        controller = MockPumpController()
        
    # 5. Connect controller
    controller.connect()
    
    # 6. Instantiate and start background scheduler
    scheduler = PumpScheduler(config_manager, controller)
    scheduler.start()
    logger.info("System component initialization complete.")


@app.route("/")
def index():
    """Render the dashboard page."""
    return render_template("index.html")


@app.route("/api/status", methods=["GET"])
def get_status():
    """Returns the full runtime status and configurations."""
    config = config_manager.get_all()
    return jsonify(config)


@app.route("/api/override", methods=["POST"])
def set_override():
    """
    Sets or clears the manual speed override.
    Expects JSON:
    {
       "active": true/false,
       "rpm": 1500 (optional),
       "duration_minutes": 60 (optional, 0 for infinite)
    }
    """
    data = request.json or {}
    active = data.get("active", False)
    rpm = data.get("rpm", 0)
    duration = data.get("duration_minutes", 0)
    
    override_config = {
        "active": active,
        "rpm": int(rpm) if active else 0,
        "duration_minutes": int(duration) if active else 0,
        "start_time": time.time() if active else None
    }
    
    config_manager.update("override", override_config)
    logger.info(f"Manual Override updated: {override_config}")
    
    return jsonify({"success": True, "override": override_config})


@app.route("/api/schedules", methods=["POST"])
def save_schedule():
    """
    Creates or updates a schedule.
    Expects JSON:
    {
       "id": "sched_1" (optional, auto-generated if missing),
       "name": "Midday Filter",
       "start_time": "11:00",
       "end_time": "15:00",
       "rpm": 2400,
       "enabled": true
    }
    """
    data = request.json or {}
    sched_id = data.get("id")
    name = data.get("name", "Unnamed Schedule")
    start_time = data.get("start_time", "12:00")
    end_time = data.get("end_time", "13:00")
    rpm = int(data.get("rpm", 1000))
    enabled = data.get("enabled", True)
    
    schedules = config_manager.get("schedules", [])
    
    # Check if we are updating or creating
    found = False
    if sched_id:
        for sched in schedules:
            if sched.get("id") == sched_id:
                sched["name"] = name
                sched["start_time"] = start_time
                sched["end_time"] = end_time
                sched["rpm"] = rpm
                sched["enabled"] = enabled
                found = True
                break
                
    if not found:
        # Create a new schedule entry
        sched_id = sched_id or f"sched_{uuid.uuid4().hex[:8]}"
        schedules.append({
            "id": sched_id,
            "name": name,
            "start_time": start_time,
            "end_time": end_time,
            "rpm": rpm,
            "enabled": enabled
        })
        
    config_manager.update("schedules", schedules)
    logger.info(f"Schedule ID '{sched_id}' updated/created.")
    return jsonify({"success": True, "schedules": schedules})


@app.route("/api/schedules/<sched_id>", methods=["DELETE"])
def delete_schedule(sched_id):
    """Deletes a schedule by its unique ID."""
    schedules = config_manager.get("schedules", [])
    filtered_schedules = [s for s in schedules if s.get("id") != sched_id]
    
    if len(schedules) == len(filtered_schedules):
        return jsonify({"success": False, "error": "Schedule not found"}), 404
        
    config_manager.update("schedules", filtered_schedules)
    logger.info(f"Schedule ID '{sched_id}' deleted.")
    return jsonify({"success": True, "schedules": filtered_schedules})


@app.route("/api/settings", methods=["POST"])
def update_settings():
    """
    Updates system settings (controller mode, serial configs, presets).
    Hot-reloads the system if controller/serial config changes.
    Expects JSON:
    {
       "mode": "mock" or "serial",
       "serial": {
           "port": "/dev/ttyUSB0",
           "baudrate": 9600,
           "slave_address": 1
       }
    }
    """
    data = request.json or {}
    
    mode = data.get("mode")
    serial_cfg = data.get("serial")
    presets = data.get("presets")
    
    updates = {}
    reload_needed = False
    
    if mode in ["mock", "serial"]:
        if mode != config_manager.get("mode"):
            updates["mode"] = mode
            reload_needed = True
            
    if serial_cfg:
        current_serial = config_manager.get("serial", {})
        # Compare key serial parameters to see if dynamic reload is required
        for param in ["port", "baudrate", "slave_address"]:
            if serial_cfg.get(param) != current_serial.get(param):
                reload_needed = True
                break
        updates["serial"] = {
            "port": serial_cfg.get("port", "/dev/ttyUSB0"),
            "baudrate": int(serial_cfg.get("baudrate", 9600)),
            "timeout": float(serial_cfg.get("timeout", 1.0)),
            "slave_address": int(serial_cfg.get("slave_address", 1))
        }
        
    if presets:
        # Update user custom presets
        updates["presets"] = presets
        
    if updates:
        config_manager.update_multiple(updates)
        logger.info(f"Settings updated: {updates}")
        
    if reload_needed:
        logger.info("Hot-reloading pump controller due to hardware/mode configuration change...")
        initialize_system()
        
    return jsonify({"success": True, "config": config_manager.get_all(), "reloaded": reload_needed})


if __name__ == "__main__":
    # Perform initial start of background systems
    initialize_system()
    
    # Host on 0.0.0.0 to make it accessible to phones/other devices on the same Wi-Fi network
    app.run(host="0.0.0.0", port=5000, debug=False)
