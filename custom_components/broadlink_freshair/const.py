"""Constants for BroadLink Fresh Air (Broan) integration."""

DOMAIN = "broadlink_freshair"
PLATFORMS = ["fan", "select", "switch", "sensor"]
SESSION_FILENAME = "broadlink_freshair_session.json"
DEFAULT_SCAN_INTERVAL = 15  # seconds (query RTT ~140ms; fast sync for wall-panel changes)
HEATER_SCAN_INTERVAL = 30   # seconds (single DiscoverAppliancesRequest covers all rooms)
HEATER_MIN_TEMP = 16
HEATER_MAX_TEMP = 35

# Verified on physical Broan Q-touch DC wall panel + BroadLink houseproxy:
# DuerOS keeps 2=低, 3=中, 4=高 for 3-speed compatibility and appends 7=中低, 8=中高!
ORDERED_SPEEDS = [2, 7, 3, 8, 4]
SPEED_LABELS = {
    2: "低",
    7: "中低",
    3: "中",
    8: "中高",
    4: "高",
}

# Verified from live BroadLink houseproxy capture:
# legalValue mode = (FAN, COOL, SMART, QUITE)  (note vendor spelling QUITE)
PRESET_TO_MODE = {
    "新风": "FAN",
    "智能": "SMART",
    "睡眠": "QUITE",
    "凉风": "COOL",
}
MODE_TO_PRESET = {v: k for k, v in PRESET_TO_MODE.items()}
PRESET_MODES = list(PRESET_TO_MODE.keys())
