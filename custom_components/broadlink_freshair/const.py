"""Constants for BroadLink Fresh Air (Broan) integration."""

DOMAIN = "broadlink_freshair"
PLATFORMS = ["fan", "select", "switch", "sensor"]
SESSION_FILENAME = "broadlink_freshair_session.json"
DEFAULT_SCAN_INTERVAL = 15  # seconds (query RTT ~140ms; fast sync for wall-panel changes)

# Verified from live Broan Q-touch DC / BroadLink houseproxy capture:
# legalValue fanSpeed = (2, 3, 4, 7, 8) mapped to raw vs_sd = (1, 2, 3, 4, 5)
ORDERED_SPEEDS = [2, 3, 4, 7, 8]
SPEED_LABELS = {
    2: "低",
    3: "中低",
    4: "中",
    7: "中高",
    8: "高",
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
