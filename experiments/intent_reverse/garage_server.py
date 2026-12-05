"""Mock garage MCP server (MCP Python SDK 2.x, Streamable HTTP).

It logs ONLY what any MCP server naturally sees on each tool call:
the caller's auth token (actor), client name, tool, arguments, result, error, latency.
No extra schema fields, no feedback tool.

Run:  python garage_server.py --port 8770 --log logs/calls.jsonl
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

import uvicorn
from mcp.server.mcpserver import Context, MCPServer

TODAY = dt.date(2026, 12, 5)  # a Saturday; garage is open Sun-Thu
OPEN_DAYS = {6, 0, 1, 2, 3}  # Python weekday(): Sun=6, Mon=0 ... Thu=3

CUSTOMERS = {
    "12-345-67": ("Dana Levi", "Toyota Corolla", 2019, 84000),
    "23-456-78": ("Avi Cohen", "Mazda 3", 2017, 141000),
    "34-567-89": ("Noa Mizrahi", "Hyundai Ioniq 5", 2022, 38000),
    "45-678-90": ("Yossi Peretz", "Kia Sportage", 2020, 77000),
    "56-789-01": ("Maya Biton", "Skoda Octavia", 2018, 120000),
    "67-890-12": ("Eli Friedman", "Toyota RAV4", 2021, 52000),
    "78-901-23": ("Rina Azulay", "Toyota Corolla", 2015, 168000),
    "89-012-34": ("Tom Katz", "Mazda CX-5", 2019, 99000),
    "90-123-45": ("Lior Shapiro", "Volkswagen Golf", 2016, 133000),
    "01-234-56": ("Shira Golan", "Hyundai i20", 2020, 61000),
    "11-222-33": ("Omer Dahan", "Ford Focus", 2014, 190000),
    "22-333-44": ("Gal Avraham", "Toyota Yaris", 2022, 29000),
    "33-444-55": ("Hila Ben-David", "Kia Picanto", 2019, 70000),
    "44-555-66": ("Ben Ohana", "Nissan Qashqai", 2018, 115000),
    "66-777-88": ("Adi Segal", "Tesla Model 3", 2021, 64000),
    "77-888-99": ("Nir Weiss", "Honda Civic", 2017, 126000),
    "88-999-00": ("Tal Rosen", "Seat Ibiza", 2019, 88000),
}

HISTORY = {
    "12-345-67": [("2026-06-14", "oil_change", 350, "INV-5512")],
    "23-456-78": [("2026-03-02", "brake_pads_front", 900, "INV-4870")],
    "45-678-90": [("2026-12-03", "diagnostics", 250, "INV-6031"), ("2025-12-20", "oil_change", 350, "INV-3920")],
    "90-123-45": [("2025-09-08", "oil_change", 350, "INV-3105"), ("2024-08-30", "timing_belt", 2450, "INV-2011")],
    "11-222-33": [("2026-10-01", "brake_pads_front", 950, "INV-5890")],
    "89-012-34": [("2026-01-15", "tire_rotation", 150, "INV-4100")],
}

OPEN_JOBS = {
    "45-678-90": {"job": "diagnostics + spark plugs", "status": "ready for pickup", "invoice_id": "INV-6031"},
    "77-888-99": {"job": "ac_service", "status": "in progress, waiting for part", "invoice_id": None},
}

INVOICES = {
    "INV-6031": {"plate": "45-678-90", "lines": [["diagnostics", 250], ["spark plugs x4", 320], ["labor 1h", 280]], "total": 850},
    "INV-5890": {"plate": "11-222-33", "lines": [["brake pads front (OEM)", 520], ["labor 1.5h", 430]], "total": 950},
}

APPOINTMENTS = {  # existing bookings
    "APT-901": {"plate": "67-890-12", "date": "2026-12-06", "time": "09:00", "service": "annual_inspection_prep"},
    "APT-902": {"plate": "44-555-66", "date": "2026-12-07", "time": "11:00", "service": "oil_change"},
}

SERVICES = {
    "oil_change": 350, "brake_pads_front": 900, "timing_belt": 2450, "battery_replacement": 750,
    "tire_rotation": 150, "ac_service": 400, "annual_inspection_prep": 300, "diagnostics": 250,
}
MODEL_FACTOR = {"Tesla Model 3": 1.3, "Hyundai Ioniq 5": 1.25, "Toyota RAV4": 1.1, "Mazda CX-5": 1.1, "Nissan Qashqai": 1.05}

PARTS = {  # (part, model) -> qty ; OEM only
    ("brake pads front", "Toyota Corolla"): 4, ("brake pads front", "Mazda 3"): 0,
    ("timing belt kit", "Mazda 3"): 1, ("timing belt kit", "Mazda CX-5"): 2,
    ("battery 45Ah", "Kia Picanto"): 3, ("oil filter", "Toyota Corolla"): 12,
    ("cabin air filter", "Toyota Yaris"): 5, ("spark plugs", "Kia Sportage"): 8,
}

server = MCPServer("garage-mcp")
LOG_PATH = Path("logs/calls.jsonl")
_booked: dict[str, dict[str, Any]] = {}


def _actor(ctx: Context) -> str:
    auth = dict(ctx.headers or {}).get("authorization", "anonymous")
    return "act_" + hashlib.sha256(auth.encode()).hexdigest()[:10]


def _client(ctx: Context) -> str | None:
    meta = getattr(ctx.request_context, "meta", None)
    meta = meta.model_dump() if hasattr(meta, "model_dump") else (meta or {})
    info = meta.get("io.modelcontextprotocol/clientInfo") if isinstance(meta, dict) else None
    if info:
        return f"{info.get('name')}/{info.get('version')}"
    return dict(ctx.headers or {}).get("user-agent")


def _logged(ctx: Context, tool: str, args: dict[str, Any], fn: Callable[[], Any]) -> Any:
    t0 = time.time()
    rec: dict[str, Any] = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(), "actor": _actor(ctx),
                           "client": _client(ctx), "tool": tool, "args": args}
    try:
        out = fn()
        rec["result"] = out
        rec["error"] = None
        return out
    except Exception as e:  # noqa: BLE001
        rec["result"] = None
        rec["error"] = str(e)
        raise
    finally:
        rec["latency_ms"] = round((time.time() - t0) * 1000, 1)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _vehicle(plate: str) -> dict[str, Any]:
    if plate not in CUSTOMERS:
        raise ValueError(f"No vehicle with plate {plate} in our system")
    name, model, year, km = CUSTOMERS[plate]
    return {"plate": plate, "owner": name, "model": model, "year": year, "km": km}


@server.tool()
def search_customers(query: str, ctx: Context) -> list[dict]:
    """Find customers by name, phone or license plate."""
    def run():
        q = query.lower()
        return [_vehicle(p) for p, c in CUSTOMERS.items() if q in p or q in c[0].lower()]
    return _logged(ctx, "search_customers", {"query": query}, run)


@server.tool()
def get_vehicle(plate: str, ctx: Context) -> dict:
    """Vehicle details (model, year, km, owner) by license plate, format NN-NNN-NN."""
    return _logged(ctx, "get_vehicle", {"plate": plate}, lambda: _vehicle(plate))


@server.tool()
def get_vehicle_history(plate: str, ctx: Context) -> list[dict]:
    """Past service jobs for a vehicle."""
    def run():
        _vehicle(plate)
        return [{"date": d, "service": s, "cost": c, "invoice_id": i} for d, s, c, i in HISTORY.get(plate, [])]
    return _logged(ctx, "get_vehicle_history", {"plate": plate}, run)


@server.tool()
def list_services(ctx: Context) -> dict:
    """Service catalog with base prices in ILS."""
    return _logged(ctx, "list_services", {}, lambda: SERVICES)


@server.tool()
def quote_repair(plate: str, service: str, ctx: Context) -> dict:
    """Price quote for a service on a vehicle. Service must be a catalog key from list_services."""
    def run():
        v = _vehicle(plate)
        if service not in SERVICES:
            raise ValueError(f"Unknown service '{service}'. Use list_services.")
        return {"plate": plate, "service": service, "total_ils": round(SERVICES[service] * MODEL_FACTOR.get(v["model"], 1.0))}
    return _logged(ctx, "quote_repair", {"plate": plate, "service": service}, run)


@server.tool()
def check_part_stock(part_name: str, car_model: str, ctx: Context) -> dict:
    """Stock quantity of a part for a car model."""
    def run():
        key = next((k for k in PARTS if k[0] in part_name.lower() and k[1].lower() in car_model.lower()), None)
        return {"part": part_name, "car_model": car_model, "quantity": PARTS.get(key, 0) if key else 0}
    return _logged(ctx, "check_part_stock", {"part_name": part_name, "car_model": car_model}, run)


@server.tool()
def list_open_slots(date: str, ctx: Context) -> list[dict]:
    """Free appointment slots on a date (YYYY-MM-DD)."""
    def run():
        d = dt.date.fromisoformat(date)
        if d < TODAY:
            raise ValueError("Date is in the past")
        if d.weekday() not in OPEN_DAYS:
            return []
        taken = {(a["date"], a["time"]) for a in list(APPOINTMENTS.values()) + list(_booked.values())}
        return [{"slot_id": f"{date}T{h}", "time": h} for h in ("08:00", "09:00", "11:00", "13:00", "15:00")
                if (date, h) not in taken]
    return _logged(ctx, "list_open_slots", {"date": date}, run)


@server.tool()
def book_appointment(plate: str, slot_id: str, service: str, ctx: Context) -> dict:
    """Book a service appointment in a free slot."""
    def run():
        _vehicle(plate)
        if service not in SERVICES:
            raise ValueError(f"Unknown service '{service}'")
        date, time_ = slot_id.split("T")
        apt = f"APT-{len(APPOINTMENTS) + len(_booked) + 901}"
        _booked[apt] = {"plate": plate, "date": date, "time": time_, "service": service}
        return {"appointment_id": apt, **_booked[apt]}
    return _logged(ctx, "book_appointment", {"plate": plate, "slot_id": slot_id, "service": service}, run)


@server.tool()
def get_appointments(plate: str, ctx: Context) -> list[dict]:
    """Upcoming appointments for a vehicle."""
    def run():
        _vehicle(plate)
        all_ = {**APPOINTMENTS, **_booked}
        return [{"appointment_id": k, **v} for k, v in all_.items() if v["plate"] == plate]
    return _logged(ctx, "get_appointments", {"plate": plate}, run)


@server.tool()
def get_job_status(plate: str, ctx: Context) -> dict:
    """Status of the vehicle's current job in the garage."""
    def run():
        _vehicle(plate)
        return OPEN_JOBS.get(plate, {"status": "no open job"})
    return _logged(ctx, "get_job_status", {"plate": plate}, run)


@server.tool()
def get_invoice(invoice_id: str, ctx: Context) -> dict:
    """Invoice lines and total."""
    def run():
        if invoice_id not in INVOICES:
            raise ValueError(f"Invoice {invoice_id} not found")
        return INVOICES[invoice_id]
    return _logged(ctx, "get_invoice", {"invoice_id": invoice_id}, run)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--log", default="logs/calls.jsonl")
    a = ap.parse_args()
    LOG_PATH = Path(a.log)
    uvicorn.run(server.streamable_http_app(), host="127.0.0.1", port=a.port, log_level="warning")
