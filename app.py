import os
import time
import uuid
import logging
import threading
from flask import Flask, jsonify, request, render_template, redirect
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

# Default polling intervals
DEFAULT_NORMAL_POLLING_MS = 1500
DEFAULT_FAST_POLLING_MS = 500

def start_http_redirect_server(http_port: int, https_port: int):
    """
    Starts a minimal background Flask application on the HTTP port
    that immediately redirects all traffic to the secure HTTPS port.
    """
    redirect_app = Flask("http_redirect")
    
    @redirect_app.route("/", defaults={"path": ""})
    @redirect_app.route("/<path:path>")
    def redirect_to_https(path):
        # Extract host (IP or domain name) and strip the port number if present
        host = request.host.split(":")[0]
        # Only append port if it's non-standard (not 443)
        port_suffix = f":{https_port}" if https_port != 443 else ""
        new_url = f"https://{host}{port_suffix}/{path}"
        if request.query_string:
            new_url += f"?{request.query_string.decode('utf-8')}"
        return redirect(new_url, code=302)
        
    def run_server():
        try:
            logger.info(f"Starting HTTP redirect server on port {http_port} (redirecting to HTTPS port {https_port})...")
            # Set use_reloader=False to prevent launching multiple server instances in threads
            redirect_app.run(host="0.0.0.0", port=http_port, debug=False, use_reloader=False)
        except Exception as e:
            logger.error(f"Failed to start HTTP redirect server on port {http_port}: {e}")
            
    t = threading.Thread(target=run_server, name="RedirectServerThread", daemon=True)
    t.start()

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
    
    # Update pump_state with current polling intervals
    config_manager.update_multiple({
        "normal_polling_interval_ms": config.get("normal_polling_interval_ms", DEFAULT_NORMAL_POLLING_MS),
        "fast_polling_interval_ms": config.get("fast_polling_interval_ms", DEFAULT_FAST_POLLING_MS)
    })
    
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
    return render_template("index.html", config=config_manager.get_all())


@app.route("/api/status", methods=["GET"])
def get_status():
    """Returns the full runtime status and configurations."""
    config = config_manager.get_all()
    
    # Add polling intervals to the status response for frontend to use
    config["normal_polling_interval_ms"] = config_manager.get("normal_polling_interval_ms", DEFAULT_NORMAL_POLLING_MS)
    config["fast_polling_interval_ms"] = config_manager.get("fast_polling_interval_ms", DEFAULT_FAST_POLLING_MS)
    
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

    # Update polling intervals if provided
    if "normal_polling_interval_ms" in data:
        updates["normal_polling_interval_ms"] = int(data.get("normal_polling_interval_ms"))
    if "fast_polling_interval_ms" in data:
        updates["fast_polling_interval_ms"] = int(data.get("fast_polling_interval_ms"))
         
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
    
    # Load web configuration
    web_cfg = config_manager.get("web", {})
    http_port = int(web_cfg.get("http_port", 80))
    https_port = int(web_cfg.get("https_port", 443))
    ssl_enabled = bool(web_cfg.get("ssl_enabled", True))
    
    if ssl_enabled:
        ssl_context = None
        cert_path = web_cfg.get("ssl_cert_path")
        key_path = web_cfg.get("ssl_key_path")
        if cert_path and key_path and os.path.exists(cert_path) and os.path.exists(key_path):
            logger.info(f"Enabling HTTPS with certificate {cert_path} and key {key_path}...")
            ssl_context = (cert_path, key_path)
        else:
            logger.info("Enabling HTTPS with auto-generated adhoc self-signed certificate...")
            ssl_context = "adhoc"
            
        try:
            # Start HTTP (port 80) -> HTTPS (port 443) redirect server in background thread
            start_http_redirect_server(http_port, https_port)
            
            # Start secure HTTPS server on the main thread
            logger.info(f"Starting secure HTTPS web server on port {https_port}...")
            app.run(host="0.0.0.0", port=https_port, ssl_context=ssl_context, debug=False, use_reloader=False)
        except Exception as e:
            # Catch PermissionError or Socket access error (e.g. Windows 10013) on low ports
            err_str = str(e).lower()
            if "permission" in err_str or "10013" in err_str or "access" in err_str:
                fallback_http = 8080
                fallback_https = 8443
                logger.warning(
                    f"Binding to ports {http_port}/{https_port} failed (access denied). "
                    f"Falling back to non-privileged ports {fallback_http}/{fallback_https}... Error: {e}"
                )
                start_http_redirect_server(fallback_http, fallback_https)
                app.run(host="0.0.0.0", port=fallback_https, ssl_context=ssl_context, debug=False, use_reloader=False)
            else:
                raise e
    else:
        try:
            # If SSL is disabled, run the main dashboard directly on the HTTP port (no redirection)
            logger.info(f"Starting standard HTTP web server on port {http_port} (HTTPS is disabled)...")
            app.run(host="0.0.0.0", port=http_port, debug=False, use_reloader=False)
        except Exception as e:
            err_str = str(e).lower()
            if "permission" in err_str or "10013" in err_str or "access" in err_str:
                fallback_http = 8080
                logger.warning(
                    f"Binding to port {http_port} failed (access denied). "
                    f"Falling back to non-privileged port {fallback_http}... Error: {e}"
                )
                app.run(host="0.0.0.0", port=fallback_http, debug=False, use_reloader=False)
            else:
                raise e
