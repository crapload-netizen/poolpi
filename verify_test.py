import time
import logging
from config_manager import ConfigManager
from pump_controller import MockPumpController
from scheduler import PumpScheduler

logging.basicConfig(level=logging.INFO)

def run_verification():
    print("--- Starting Integration Verification Test ---")
    
    # 1. Initialize Config
    print("1. Initializing ConfigManager...")
    config_manager = ConfigManager("config.json")
    
    # Clear any previous override active state for clean test
    config_manager.update("override", {"active": False, "rpm": 0, "duration_minutes": 0, "start_time": None})
    
    # 2. Initialize Mock Controller
    print("2. Initializing MockPumpController...")
    controller = MockPumpController()
    controller.connect()
    
    # 3. Initialize and Start Scheduler
    print("3. Initializing and Starting PumpScheduler...")
    scheduler = PumpScheduler(config_manager, controller)
    scheduler.start()
    
    # Let scheduler start loop
    time.sleep(1)
    
    # 4. Set Manual Speed Override to 2200 RPM for 5 minutes
    print("4. Applying manual override of 2200 RPM...")
    override_config = {
        "active": True,
        "rpm": 2200,
        "duration_minutes": 5,
        "start_time": time.time()
    }
    config_manager.update("override", override_config)
    
    # Wait for scheduler to run cycle and mock pump to ramp up speed
    print("5. Waiting 4.5 seconds for mock pump speed ramp and scheduler polling...")
    time.sleep(4.5)
    
    # 5. Fetch and verify status
    state = config_manager.get("pump_state")
    print(f"   --> Current Pump State in Config: {state}")
    
    assert state is not None, "Pump state is missing from configuration!"
    assert state["running"] is True, "Pump should be running!"
    assert state["current_rpm"] > 0, f"Pump RPM should be greater than 0, got {state['current_rpm']}!"
    assert state["power_watts"] > 0, f"Pump power draw should be greater than 0, got {state['power_watts']}!"
    assert "Manual Override" in state["mode"], f"Pump mode should indicate manual override, got {state['mode']}!"
    
    print("\nSUCCESS: All integration checks passed!")
    
    # 6. Tear down components
    print("6. Cleaning up background services...")
    scheduler.stop()
    controller.disconnect()
    print("--- Integration Verification Test Complete ---")

if __name__ == "__main__":
    run_verification()
