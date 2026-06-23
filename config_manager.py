import json
import os
import threading
import logging

logger = logging.getLogger("config_manager")

class ConfigManager:
    """
    Thread-safe Configuration Manager for the pool pump application.
    Handles reading and writing config.json safely across multiple threads.
    """
    def __init__(self, config_path: str = "config.json"):
        self.config_path = config_path
        self._lock = threading.Lock()
        self.config = {}
        self.load()

    def load(self) -> dict:
        with self._lock:
            if not os.path.exists(self.config_path):
                logger.error(f"Config file not found at {self.config_path}. Creating a default one.")
                self.config = self._get_default_config()
                self._save_no_lock()
            else:
                try:
                    with open(self.config_path, "r") as f:
                        self.config = json.load(f)
                except Exception as e:
                    logger.error(f"Error reading config.json: {e}. Falling back to defaults.")
                    self.config = self._get_default_config()
            return self.config

    def get(self, key: str, default=None):
        with self._lock:
            return self.config.get(key, default)

    def get_all(self) -> dict:
        with self._lock:
            # Return a copy to prevent external mutation issues
            return json.loads(json.dumps(self.config))

    def update(self, key: str, value) -> dict:
        with self._lock:
            self.config[key] = value
            self._save_no_lock()
            return self.config

    def update_multiple(self, updates: dict) -> dict:
        with self._lock:
            for k, v in updates.items():
                self.config[k] = v
            self._save_no_lock()
            return self.config

    def save(self):
        with self._lock:
            self._save_no_lock()

    def _save_no_lock(self):
        try:
            with open(self.config_path, "w") as f:
                json.dump(self.config, f, indent=2)
        except Exception as e:
            logger.error(f"Error writing to config.json: {e}")

    def _get_default_config(self) -> dict:
        return {
            "mode": "mock",
            "web": {
                "http_port": 80,
                "https_port": 443,
                "ssl_enabled": True,
                "ssl_cert_path": None,
                "ssl_key_path": None
            },
            "serial": {
                "port": "/dev/ttyUSB0",
                "baudrate": 9600,
                "timeout": 1.0,
                "slave_address": 21
            },
            "presets": [
                {"id": 1, "name": "Eco Low", "rpm": 1200, "estimated_watts": 110},
                {"id": 2, "name": "Medium Clean", "rpm": 2200, "estimated_watts": 450},
                {"id": 3, "name": "High Filter", "rpm": 2800, "estimated_watts": 850},
                {"id": 4, "name": "Max Priming", "rpm": 3450, "estimated_watts": 1500}
            ],
            "schedules": [
                {"id": "sched_1", "name": "Morning Run", "start_time": "08:00", "end_time": "12:00", "rpm": 2200, "enabled": True},
                {"id": "sched_2", "name": "Afternoon Circulation", "start_time": "13:00", "end_time": "17:00", "rpm": 1200, "enabled": True}
            ],
            "override": {
                "active": False,
                "rpm": 0,
                "duration_minutes": 0,
                "start_time": None
            },
            "normal_polling_interval_ms": 1500, # Default normal polling rate (1.5 seconds)
            "fast_polling_interval_ms": 500,    # Default fast polling rate (0.5 seconds) after user interaction
            "pump_state": {
                "running": False,
                "current_rpm": 0,
                "mode": "Schedule"
            }
        }
