"""mitmproxy addon: capture BroadLink houseproxy DuerOS session & AIR_FRESHER appliance.

Usage (ONLY intercepts *.ibroadlink.com; all other HTTPS traffic passes through untouched):
    mitmdump -s examples/mitm_capture_helper.py --listen-port 8888 \\
        --ignore-hosts '^(?!.*ibroadlink\\.com).+$'

Then open the BroadLink WeChat Mini Program ("全屋智控") on desktop WeChat,
tap into your Fresh Air device page, and watch this script save:
    ./broadlink_freshair_session.json

After capture succeeds:
    1. Press Ctrl+C to stop mitmdump.
    2. Turn OFF system HTTP/HTTPS proxy immediately.
    3. Remove the temporary mitmproxy root certificate from your OS keychain.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mitmproxy import http

OUT_FILE = Path("broadlink_freshair_session.json")
KEEP_HEADERS = {
    "loginsession",
    "userid",
    "familyid",
    "licenseid",
    "activationcode",
    "companyid",
    "referer",
    "xweb_xhr",
}

_session_data: dict[str, Any] = {}
_appliance_data: dict[str, Any] | None = None


def _try_save() -> None:
    if not _session_data or not _appliance_data:
        return
    out = {
        "session": _session_data,
        "appliance": _appliance_data,
    }
    OUT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n" + "=" * 64)
    print(f"[SUCCESS] 已自动生成会话文件: {OUT_FILE.resolve()}")
    print(f"          已锁定新风设备: {_appliance_data.get('friendlyName')} ({_appliance_data.get('applianceId')})")
    print("          现在可以按 Ctrl+C 停止抓包，并立刻关闭系统代理、清理临时证书！")
    print("=" * 64 + "\n")


def response(flow: http.HTTPFlow) -> None:
    global _appliance_data

    url = flow.request.pretty_url
    if "ibroadlink.com" not in url or "houseproxy" not in url or "dueros" not in url:
        return

    try:
        req_json = json.loads(flow.request.get_text(strict=False) or "{}")
        resp_json = json.loads(flow.response.get_text(strict=False) or "{}") if flow.response else {}
    except json.JSONDecodeError:
        return

    req_name = (req_json.get("header") or {}).get("name") or ""
    req_payload = req_json.get("payload") or {}

    # 1. Capture session headers & DuerOS cookie
    headers = {
        k.lower(): v
        for k, v in flow.request.headers.items()
        if k.lower() in KEEP_HEADERS
    }
    cookie = req_payload.get("cookie")
    if headers.get("loginsession") and cookie:
        _session_data.clear()
        _session_data.update({
            "url": url,
            "headers": headers,
            "cookie": cookie,
        })
        print(f"[INFO] 捕获到博联会话头 (请求类型: {req_name})")

    # 2. Capture discovered appliances (preferred: includes friendlyName & legalValue/attributes)
    discovered = (resp_json.get("payload") or {}).get("discoveredAppliances")
    if isinstance(discovered, list) and discovered:
        print(f"\n[INFO] 发现博联名下共 {len(discovered)} 个设备:")
        for app in discovered:
            types = app.get("applianceTypes") or []
            fname = app.get("friendlyName") or "(未命名)"
            aid = app.get("applianceId") or ""
            print(f"  - {fname} | types={types} | id={aid}")
            if "AIR_FRESHER" in types and _appliance_data is None:
                _appliance_data = app

    # 3. Fallback: capture appliance object directly from ReportStateRequest / Control requests
    req_app = req_payload.get("appliance")
    if _appliance_data is None and isinstance(req_app, dict) and req_app.get("applianceId"):
        details = req_app.get("additionalApplianceDetails") or {}
        if details.get("applianceTypes") == "AIR_FRESHER":
            _appliance_data = {
                "applianceId": req_app["applianceId"],
                "friendlyName": details.get("devname") or "客厅新风",
                "applianceTypes": ["AIR_FRESHER"],
                "additionalApplianceDetails": details,
            }

    _try_save()
