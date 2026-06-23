import time
import logging
from datetime import datetime
import threading
from config_manager import ConfigManager
from pump_controller import PumpController

logger = logging.getLogger("scheduler")

class PumpScheduler:
    """
    Background worker that runs a periodic loop to evaluate schedule
    rules and manual speed overrides, updating the pump speed accordingly.
    """
    def __init__(self, config_manager: ConfigManager, controller: PumpController):
        self.config_manager = config_manager
        self.controller = controller
        self.running = False
        self._thread = None
        self._stop_event = threading.Event()

    def start(self):
        """Start the background scheduler thread."""
        if self.running:
            logger.warning("Scheduler is already running.")
            return
        
        self.running = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="SchedulerThread", daemon=True)
        self._thread.start()
        logger.info("Pump Scheduler background service started.")

    def stop(self):
        """Stop the background scheduler thread."""
        if not self.running:
            return
        
        self.running = False
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("Pump Scheduler background service stopped.")

    def _is_time_in_range(self, start_str: str, end_str: str, current_time: datetime) -> bool:
        """
        Helper to check if the current time is between start_time and end_time.
        Handles overnight schedules (e.g., 22:00 to 04:00) robustly.
        """
        try:
            # Parse times once to datetime.time objects for robust comparison
            current_t = current_time.time()
            start_t = datetime.strptime(start_str, "%H:%M").time()
            end_t = datetime.strptime(end_str, "%H:%M").time()
            
            if start_t <= end_t:
                # Normal daytime schedule: e.g. 08:00 to 12:00
                return start_t <= current_t < end_t
            else:
                # Overnight schedule: e.g. 22:00 to 04:00 (crosses midnight)
                # Active if current time is after start OR before end
                return current_t >= start_t or current_t < end_t
        except Exception as e:
            logger.error(f"Error parsing time range ({start_str} - {end_str}): {e}")
            return False

    def _loop(self):
        """Main loop that evaluates state and updates pump controllers."""
        while not self._stop_event.is_set():
            try:
                # Reload config from manager (thread-safe)
                config = self.config_manager.get_all()
                now = datetime.now()
                
                override = config.get("override", {})
                schedules = config.get("schedules", [])
                
                target_rpm = 0
                active_mode = "Off (No Schedule)"
                
                # 1. Evaluate Manual Override
                if override.get("active"):
                    start_time = override.get("start_time")
                    duration = override.get("duration_minutes", 0)
                    
                    if start_time is None:
                        # Initialize start_time if it somehow wasn't set
                        start_time = time.time()
                        override["start_time"] = start_time
                        self.config_manager.update("override", override)
                    
                    elapsed_minutes = (time.time() - start_time) / 60.0
                    
                    if duration == 0 or elapsed_minutes < duration:
                        # Override is active (duration 0 means indefinite until cancelled)
                        target_rpm = override.get("rpm", 0)
                        active_mode = "Manual Override"
                        if duration > 0:
                            rem_min = int(duration - elapsed_minutes)
                            active_mode += f" ({rem_min}m remaining)"
                    else:
                        # Override expired!
                        logger.info("Manual speed override expired. Returning to schedule.")
                        override["active"] = False
                        override["start_time"] = None
                        self.config_manager.update("override", override)
                        
                        # Fall through to schedule check
                        target_rpm, active_mode = self._evaluate_schedules(schedules, now)
                else:
                    # 2. Evaluate Normal Schedules
                    target_rpm, active_mode = self._evaluate_schedules(schedules, now)
                
                # 3. Apply target speed to controller
                # (The controller will ramp speed internally if it's the Mock controller)
                status = self.controller.get_status()
                
                # Check if we need to set speed
                # Note: self.controller.target_rpm represents what was requested.
                # If it differs from target_rpm, we update it.
                if status.get("target_rpm") != target_rpm:
                    logger.info(f"Transitioning pump target speed to {target_rpm} RPM (Mode: {active_mode})")
                    self.controller.set_speed(target_rpm)
                
                # 4. Read actual metrics and update the shared state
                # This fetches actual telemetry (from serial) or simulated state (from mock)
                live_status = self.controller.get_status()
                
                pump_state = {
                    "running": live_status.get("running", False),
                    "current_rpm": live_status.get("current_rpm", 0),
                    "target_rpm": live_status.get("target_rpm", 0),
                    "power_watts": live_status.get("power_watts", 0),
                    "mode": active_mode,
                    "connected": live_status.get("connected", False),
                    "controller_type": live_status.get("controller_type", "Unknown"),
                    "serial_connection_active": live_status.get("serial_connection_active", False),
                    "serial_connection_error": live_status.get("serial_connection_error", None),
                    "pump_responded_recently": live_status.get("pump_responded_recently", False),
                    "about": live_status.get("about", {})
                }
                
                # Update the state metadata in config_manager
                self.config_manager.update("pump_state", pump_state)
                
            except Exception as e:
                logger.error(f"Error in scheduler loop: {e}", exc_info=True)
                
            # Run evaluation every 2 seconds for responsive state management
            time.sleep(2.0)

    def _evaluate_schedules(self, schedules: list, now: datetime) -> tuple:
        """
        Evaluate all schedules and return the target RPM and mode name of the matching one.
        If multiple schedules are active, we prioritize the one with the highest RPM.
        """
        active_schedules = []
        for sched in schedules:
            if sched.get("enabled", False):
                if self._is_time_in_range(sched.get("start_time"), sched.get("end_time"), now):
                    active_schedules.append(sched)
                    
        if active_schedules:
            # Sort by RPM descending so highest speed takes priority (prevents under-filtering)
            active_schedules.sort(key=lambda x: x.get("rpm", 0), reverse=True)
            chosen = active_schedules[0]
            return chosen.get("rpm", 0), f"Schedule: {chosen.get('name')}"
            
        return 0, "Off (No Active Schedule)"
