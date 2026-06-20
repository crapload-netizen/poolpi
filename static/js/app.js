// Global State Cache
let currentConfig = null;
let selectedSettingsMode = "mock"; // default

document.addEventListener("DOMContentLoaded", () => {
    // Initial fetch of pump status and config
    fetchStatus();
    
    // Poll status every 1.5 seconds for live telemetry
    setInterval(fetchStatus, 1500);

    // Setup manual control slider
    const customRpmSlider = document.getElementById("custom-rpm");
    const customRpmVal = document.getElementById("custom-rpm-val");
    customRpmSlider.addEventListener("input", (e) => {
        customRpmVal.textContent = `${e.target.value} RPM`;
    });

    // Control Buttons
    document.getElementById("btn-apply").addEventListener("click", applyManualSpeed);
    document.getElementById("btn-stop").addEventListener("click", stopPump);

    // Modal Control
    const schedModal = document.getElementById("schedule-modal");
    document.getElementById("btn-add-sched-modal").addEventListener("click", () => {
        document.getElementById("schedule-form").reset();
        document.getElementById("sched-form-id").value = "";
        schedModal.classList.remove("hidden");
    });
    document.getElementById("btn-close-modal").addEventListener("click", () => {
        schedModal.classList.add("hidden");
    });
    document.getElementById("schedule-form").addEventListener("submit", saveSchedule);

    // Settings Toggle
    const btnToggleSettings = document.getElementById("btn-toggle-settings");
    const settingsContent = document.getElementById("settings-content");
    const settingsChevron = document.getElementById("settings-chevron");
    btnToggleSettings.addEventListener("click", () => {
        const isHidden = settingsContent.classList.contains("hidden");
        if (isHidden) {
            settingsContent.classList.remove("hidden");
            settingsChevron.classList.add("rotate-180");
        } else {
            settingsContent.classList.add("hidden");
            settingsChevron.classList.remove("rotate-180");
        }
    });

    document.getElementById("btn-save-settings").addEventListener("click", saveHardwareSettings);

    // Diagnostics Toggle
    const btnToggleDiagnostics = document.getElementById("btn-toggle-diagnostics");
    const diagnosticsContent = document.getElementById("diagnostics-content");
    const diagnosticsChevron = document.getElementById("diagnostics-chevron");
    btnToggleDiagnostics.addEventListener("click", () => {
        const isHidden = diagnosticsContent.classList.contains("hidden");
        if (isHidden) {
            diagnosticsContent.classList.remove("hidden");
            diagnosticsChevron.classList.add("rotate-180");
        } else {
            diagnosticsContent.classList.add("hidden");
            diagnosticsChevron.classList.remove("rotate-180");
        }
    });
});

// Fetch current telemetry and configurations from the Flask server
async function fetchStatus() {
    try {
        const response = await fetch("/api/status");
        if (!response.ok) throw new Error("Network status response error");
        const data = await response.json();
        currentConfig = data;
        updateUI(data);
    } catch (err) {
        console.error("Error fetching system status:", err);
        showConnectionError();
    }
}

// Update the responsive UI with fresh telemetry
function updateUI(data) {
    const state = data.pump_state || {};
    const override = data.override || {};
    
    // 1. Connection & Controller Badge
    const connBadge = document.getElementById("connection-badge");
    const connDot = connBadge.querySelector("span");
    const connLabel = connBadge.querySelector("span:last-child");
    
    if (state.connected) {
        connDot.className = "h-2.5 w-2.5 rounded-full bg-green-500 animate-pulse";
        connBadge.className = "flex items-center space-x-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-green-500/10 border border-green-500/20 text-green-400";
        connLabel.textContent = data.mode === "serial" ? "Serial Port OK" : "Simulating";
    } else {
        connDot.className = "h-2.5 w-2.5 rounded-full bg-red-500";
        connBadge.className = "flex items-center space-x-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-500/10 border border-red-500/20 text-red-400";
        connLabel.textContent = "Hardware Offline";
    }

    // 2. Status Badge & Run State
    const stateBadge = document.getElementById("state-badge");
    const stateMode = document.getElementById("state-mode");
    
    stateMode.textContent = state.mode || "Idle";

    if (state.running) {
        stateBadge.textContent = "Running";
        stateBadge.className = "px-3 py-1 rounded-full text-xs font-black uppercase tracking-wider bg-green-500 text-white pulse-green";
    } else {
        stateBadge.textContent = "Stopped";
        stateBadge.className = "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-slate-700 text-slate-300";
    }

    // 3. Telemetry values & SVG Gauges
    const rpmText = document.getElementById("telemetry-rpm");
    const wattsText = document.getElementById("telemetry-watts");
    
    rpmText.textContent = state.current_rpm || 0;
    wattsText.textContent = state.power_watts || 0;

    // Arcs calculations: Circumference of R=40 circle is 2 * PI * R = 251.2
    // Speed gauge (max 3450 RPM)
    const speedPct = Math.min((state.current_rpm || 0) / 3450.0, 1.0);
    const speedOffset = 251.2 - (251.2 * speedPct);
    document.getElementById("speed-gauge").style.strokeDashoffset = speedOffset;

    // Power gauge (max 1500 Watts for Century 1.65HP motor)
    const powerPct = Math.min((state.power_watts || 0) / 1500.0, 1.0);
    const powerOffset = 251.2 - (251.2 * powerPct);
    document.getElementById("power-gauge").style.strokeDashoffset = powerOffset;

    // 4. Update Quick Preset buttons
    renderPresets(data.presets, state);

    // 5. Update Schedules List
    renderSchedules(data.schedules, state);

    // 6. Prepopulate Settings Inputs if not already opened/focused
    prepopulateSettings(data);

    // 7. Update System Diagnostics Details
    if (state.about) {
        document.getElementById("diag-version").textContent = state.about.hardware_version || "N/A";
        document.getElementById("diag-serial").textContent = state.about.serial_number || "N/A";
        document.getElementById("diag-hours").textContent = `${state.about.operating_hours || 0} Hrs`;
        
        // Drive Temp (convert C to F)
        const tempC = state.about.drive_temp_c || 0;
        const tempF = Math.round(tempC * 9.0 / 5.0 + 32.0);
        document.getElementById("diag-temp").textContent = `${tempC}°C / ${tempF}°F`;
        
        document.getElementById("diag-voltage").textContent = `${state.about.line_voltage || 0} V`;
        document.getElementById("diag-current").textContent = `${state.about.current_amps || 0} Amps`;
    }
}

// Show offline UI when connection to backend Flask server is lost
function showConnectionError() {
    const connBadge = document.getElementById("connection-badge");
    const connDot = connBadge.querySelector("span");
    const connLabel = connBadge.querySelector("span:last-child");
    connDot.className = "h-2.5 w-2.5 rounded-full bg-red-500";
    connBadge.className = "flex items-center space-x-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-red-500/10 border border-red-500/20 text-red-400";
    connLabel.textContent = "API Server Offline";

    const stateBadge = document.getElementById("state-badge");
    stateBadge.textContent = "Offline";
    stateBadge.className = "px-3 py-1 rounded-full text-xs font-bold uppercase tracking-wider bg-slate-800 text-slate-500";
    
    document.getElementById("state-mode").textContent = "Reconnecting...";
}

// Render Speed Presets dynamically
function renderPresets(presets, state) {
    const container = document.getElementById("presets-container");
    container.innerHTML = "";

    if (!presets || presets.length === 0) {
        container.innerHTML = `<p class="col-span-2 text-center text-xs text-slate-500">No presets defined</p>`;
        return;
    }

    presets.forEach(preset => {
        // Highlight active preset if current mode is Manual Override and target matches preset RPM
        const isCurrentlyActive = state.mode.startsWith("Manual Override") && state.target_rpm === preset.rpm;
        
        const btn = document.createElement("button");
        btn.className = `p-3 rounded-2xl border text-left transition flex justify-between items-center ${
            isCurrentlyActive 
            ? "bg-sky-500/10 border-sky-500 text-sky-400 shadow-lg shadow-sky-500/10" 
            : "bg-slate-900/50 border-slate-700/60 hover:bg-slate-800 text-slate-200"
        }`;
        
        btn.innerHTML = `
            <div>
                <div class="text-xs font-black tracking-wide">${preset.name}</div>
                <div class="text-[10px] ${isCurrentlyActive ? "text-sky-300" : "text-slate-400"} font-medium mt-0.5">${preset.rpm} RPM (${preset.estimated_watts}W)</div>
            </div>
            <i class="fa-solid fa-bolt text-sm ${isCurrentlyActive ? "text-sky-400" : "text-slate-500"}"></i>
        `;
        
        btn.onclick = () => quickApplyPreset(preset.rpm);
        container.appendChild(btn);
    });
}

// Render Schedule entries with toggle states and highlight currently active schedule
function renderSchedules(schedules, state) {
    const list = document.getElementById("schedules-list");
    list.innerHTML = "";

    if (!schedules || schedules.length === 0) {
        list.innerHTML = `<div class="text-center py-6 text-xs text-slate-500">No schedules configured. Click 'Add' to create one.</div>`;
        return;
    }

    schedules.forEach(sched => {
        const isCurrentSchedule = state.mode === `Schedule: ${sched.name}`;
        
        const card = document.createElement("div");
        card.className = `p-4 rounded-2xl border transition flex justify-between items-center ${
            isCurrentSchedule 
            ? "bg-sky-500/5 border-sky-500/80 shadow-md shadow-sky-500/5" 
            : "bg-slate-900/30 border-slate-700/50 hover:bg-slate-900/50"
        }`;

        card.innerHTML = `
            <div class="space-y-1">
                <div class="flex items-center space-x-1.5">
                    <span class="text-xs font-bold ${isCurrentSchedule ? "text-sky-400" : "text-slate-200"}">${sched.name}</span>
                    ${isCurrentSchedule ? '<span class="h-1.5 w-1.5 rounded-full bg-sky-400 animate-ping"></span>' : ""}
                </div>
                <div class="text-[10px] text-slate-400 font-semibold flex items-center space-x-2">
                    <span><i class="fa-regular fa-clock mr-1 text-slate-500"></i> ${sched.start_time} - ${sched.end_time}</span>
                    <span>&bull;</span>
                    <span><i class="fa-solid fa-gauge mr-1 text-slate-500"></i> ${sched.rpm} RPM</span>
                </div>
            </div>
            <div class="flex items-center space-x-3">
                <!-- Toggle Switch -->
                 <button onclick="toggleSchedule('${sched.id}', ${!sched.enabled})" class="relative inline-flex h-5 w-9 items-center rounded-full transition-colors focus:outline-none ${
                     sched.enabled ? "bg-sky-500" : "bg-slate-700"
                 }">
                     <span class="inline-block h-3.5 w-3.5 transform rounded-full bg-white transition-transform ${
                         sched.enabled ? "translate-x-4" : "translate-x-1"
                     }"></span>
                 </button>
                <!-- Delete Button -->
                <button onclick="deleteSchedule('${sched.id}')" class="text-slate-500 hover:text-red-400 p-1.5 transition text-xs">
                    <i class="fa-solid fa-trash-can"></i>
                </button>
            </div>
        `;
        list.appendChild(card);
    });
}

// Prepopulate settings panel
let settingsPrepopulated = false;
function prepopulateSettings(data) {
    if (settingsPrepopulated) return; // Only do it once or when dynamic reload occurs
    
    const mode = data.mode || "mock";
    selectSettingsMode(mode);
    
    if (data.serial) {
        document.getElementById("serial-port").value = data.serial.port || "/dev/ttyUSB0";
        document.getElementById("serial-baud").value = data.serial.baudrate || 9600;
        document.getElementById("serial-addr").value = data.serial.slave_address || 1;
    }
    
    settingsPrepopulated = true;
}

// Hardware Operation Mode Toggle (UI State helper)
function selectSettingsMode(mode) {
    selectedSettingsMode = mode;
    const mockBtn = document.getElementById("mode-mock-btn");
    const serialBtn = document.getElementById("mode-serial-btn");
    const serialGroup = document.getElementById("serial-settings-group");

    if (mode === "mock") {
        mockBtn.className = "py-2 text-xs font-bold rounded-lg transition bg-sky-500 text-white shadow-lg shadow-sky-500/20";
        serialBtn.className = "py-2 text-xs font-bold rounded-lg transition text-slate-400 hover:text-slate-200";
        serialGroup.classList.add("hidden");
    } else {
        serialBtn.className = "py-2 text-xs font-bold rounded-lg transition bg-sky-500 text-white shadow-lg shadow-sky-500/20";
        mockBtn.className = "py-2 text-xs font-bold rounded-lg transition text-slate-400 hover:text-slate-200";
        serialGroup.classList.remove("hidden");
    }
}

// Quick apply custom preset speed (1 hour override duration)
async function quickApplyPreset(rpm) {
    try {
        const response = await fetch("/api/override", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                active: true,
                rpm: parseInt(rpm),
                duration_minutes: 60 // Default override duration
            })
        });
        if (response.ok) {
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to send command to pump controller.");
    }
}

// Apply Manual custom Speed override
async function applyManualSpeed() {
    const rpm = document.getElementById("custom-rpm").value;
    const duration = document.getElementById("override-duration").value;

    try {
        const response = await fetch("/api/override", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                active: true,
                rpm: parseInt(rpm),
                duration_minutes: parseInt(duration)
            })
        });
        if (response.ok) {
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to set custom manual speed.");
    }
}

// Stop Pump (forces RPM to 0 via Manual Override indefinitely)
async function stopPump() {
    try {
        const response = await fetch("/api/override", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                active: true,
                rpm: 0,
                duration_minutes: 0 // indefinite override of 0 RPM
            })
        });
        if (response.ok) {
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to send STOP command.");
    }
}

// Toggle schedule enable status on/off
async function toggleSchedule(id, enabled) {
    if (!currentConfig) return;
    const sched = currentConfig.schedules.find(s => s.id === id);
    if (!sched) return;

    try {
        const response = await fetch("/api/schedules", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                id: sched.id,
                name: sched.name,
                start_time: sched.start_time,
                end_time: sched.end_time,
                rpm: sched.rpm,
                enabled: enabled
            })
        });
        if (response.ok) {
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to modify schedule state.");
    }
}

// Delete schedule by ID
async function deleteSchedule(id) {
    if (!confirm("Are you sure you want to delete this schedule?")) return;
    try {
        const response = await fetch(`/api/schedules/${id}`, {
            method: "DELETE"
        });
        if (response.ok) {
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to delete schedule.");
    }
}

// Save or Create schedule from form submission
async function saveSchedule(e) {
    e.preventDefault();
    const id = document.getElementById("sched-form-id").value;
    const name = document.getElementById("sched-name").value;
    const startTime = document.getElementById("sched-start").value;
    const endTime = document.getElementById("sched-end").value;
    const rpm = document.getElementById("sched-rpm").value;

    try {
        const response = await fetch("/api/schedules", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                id: id || undefined,
                name: name,
                start_time: startTime,
                end_time: endTime,
                rpm: parseInt(rpm),
                enabled: true
            })
        });
        if (response.ok) {
            document.getElementById("schedule-modal").classList.add("hidden");
            fetchStatus();
        }
    } catch (err) {
        alert("Failed to save schedule.");
    }
}

// Save Hardware Settings
async function saveHardwareSettings() {
    const port = document.getElementById("serial-port").value;
    const baud = document.getElementById("serial-baud").value;
    const addr = document.getElementById("serial-addr").value;

    const payload = {
        mode: selectedSettingsMode,
        serial: {
            port: port,
            baudrate: parseInt(baud),
            slave_address: parseInt(addr),
            timeout: 1.0
        }
    };

    try {
        const response = await fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        if (response.ok) {
            alert("Hardware settings applied successfully! The controller has been hot-reloaded.");
            settingsPrepopulated = false; // allow reloading values if reloaded
            fetchStatus();
        } else {
            alert("Failed to apply settings.");
        }
    } catch (err) {
        alert("Error saving hardware settings.");
    }
}
