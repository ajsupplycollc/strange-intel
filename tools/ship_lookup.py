#!/usr/bin/env python3
"""Strange Intel — Ship Lookup (Phase 2c).

aisstream.io websocket AIS client. Free, requires API key at
C:\\Users\\ajsup\\.adam\\aisstream.json with {"api_key": "..."}.

AIS Ship types (subset):
    30-39  Fishing, towing, diving, military
    60-69  Passenger
    70-79  Cargo
    80-89  Tanker (ALL)
    89     Tanker reserved (often OPEC VLCCs)

Usage:
    python ship_lookup.py --topic hormuz
    python ship_lookup.py --topic malacca --tankers-only --seconds 30
    python ship_lookup.py --bbox 24,55,28,58 --seconds 20
    python ship_lookup.py --topic hormuz --dry
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

try:
    import websockets
except ImportError:
    print("pip install websockets", file=sys.stderr)
    sys.exit(1)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

TELEGRAM_CHAT_ID = "6583705239"
TG_SEND_BIN = r"C:\Users\ajsup\tools\tg_send.py"
KEY_PATH = Path(r"C:\Users\ajsup\.adam\aisstream.json")
AIS_URL = "wss://stream.aisstream.io/v0/stream"

# Topic → (lat_min, lon_min, lat_max, lon_max, label, thesis)
TOPIC_BBOXES: dict[str, tuple[float, float, float, float, str, str]] = {
    "hormuz": (24.0, 54.0, 28.0, 58.5, "Strait of Hormuz",
               "~20% of global oil passes here. Trump blockade announced 2026-04-12."),
    "malacca": (1.0, 99.0, 6.0, 105.0, "Strait of Malacca",
                "China's oil lifeline. Indian Ocean → South China Sea chokepoint."),
    "panama": (8.0, -80.5, 10.0, -79.0, "Panama Canal",
               "Hemispheric chokepoint. Trump signaled retaking it."),
    "suez": (27.0, 32.0, 32.0, 34.5, "Suez Canal",
             "Europe ↔ Asia route. Red Sea houthi threat active."),
    "bab": (11.0, 42.0, 14.0, 44.5, "Bab el-Mandeb",
            "Red Sea entrance. Houthi attack zone. Tanker insurance spiking."),
    "venezuela": (8.0, -70.0, 13.0, -60.0, "Venezuelan coast",
                  "Chevron still lifting crude despite max-pressure rhetoric."),
    "taiwan": (22.0, 119.0, 26.0, 123.0, "Taiwan Strait",
               "PLA crossings daily. Commercial shipping = strategic signal."),
    "south china sea": (10.0, 110.0, 20.0, 120.0, "South China Sea",
                        "PLAN + US FONOPs. Scarborough Shoal hotspot."),
    "black sea": (41.0, 28.0, 46.0, 42.0, "Black Sea",
                  "Ukraine grain corridor. Russian fleet stalking."),
    "gulf mexico": (24.0, -98.0, 30.0, -82.0, "Gulf of America",
                    "US domestic oil. Rig counts = supply signal."),
}


@dataclass
class ShipReport:
    mmsi: int
    name: str = ""
    ship_type: int | None = None
    lat: float | None = None
    lon: float | None = None
    sog_knots: float | None = None
    cog_deg: float | None = None
    destination: str = ""
    nav_status: int | None = None
    last_seen: datetime = field(default_factory=datetime.utcnow)

    def is_tanker(self) -> bool:
        return self.ship_type is not None and 80 <= self.ship_type <= 89

    def type_label(self) -> str:
        t = self.ship_type
        if t is None:
            return "?"
        if 30 <= t <= 39:
            return "fishing/mil"
        if 60 <= t <= 69:
            return "passenger"
        if 70 <= t <= 79:
            return "cargo"
        if 80 <= t <= 89:
            return "tanker"
        return f"type{t}"


def load_api_key() -> str | None:
    if not KEY_PATH.exists():
        return None
    try:
        data = json.loads(KEY_PATH.read_text(encoding="utf-8"))
        return data.get("api_key")
    except Exception:
        return None


async def collect_ships(
    api_key: str,
    bbox: tuple[float, float, float, float],
    seconds: int,
) -> dict[int, ShipReport]:
    lat_min, lon_min, lat_max, lon_max = bbox
    subscribe = {
        "APIKey": api_key,
        "BoundingBoxes": [[[lat_min, lon_min], [lat_max, lon_max]]],
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }
    ships: dict[int, ShipReport] = {}
    try:
        async with websockets.connect(AIS_URL, open_timeout=15) as ws:
            await ws.send(json.dumps(subscribe))
            try:
                await asyncio.wait_for(_drain(ws, ships), timeout=seconds)
            except asyncio.TimeoutError:
                pass
    except Exception as e:
        print(f"ais connect failed: {e}", file=sys.stderr)
    return ships


async def _drain(ws, ships: dict[int, ShipReport]) -> None:
    async for raw in ws:
        try:
            msg = json.loads(raw)
        except Exception:
            continue
        meta = msg.get("MetaData") or {}
        mmsi = meta.get("MMSI")
        if not mmsi:
            continue
        ship = ships.setdefault(mmsi, ShipReport(mmsi=mmsi))
        if meta.get("ShipName"):
            ship.name = meta["ShipName"].strip()
        body = msg.get("Message") or {}
        mtype = msg.get("MessageType", "")
        if mtype == "PositionReport":
            pr = body.get("PositionReport") or {}
            ship.lat = pr.get("Latitude")
            ship.lon = pr.get("Longitude")
            ship.sog_knots = pr.get("Sog")
            ship.cog_deg = pr.get("Cog")
            ship.nav_status = pr.get("NavigationalStatus")
        elif mtype == "ShipStaticData":
            sd = body.get("ShipStaticData") or {}
            ship.ship_type = sd.get("Type")
            dest = sd.get("Destination") or ""
            if isinstance(dest, str):
                ship.destination = dest.strip()


def build_report(
    label: str,
    thesis: str,
    ships: dict[int, ShipReport],
    tankers_only: bool,
    seconds: int,
) -> str:
    lines = [f"\U0001F6E1 Strange Intel — Ship Lookup: {label}", ""]
    lines.append(f"Window: {seconds}s live AIS feed")
    lines.append("")

    if not ships:
        lines.append("No AIS contacts received. Either the area is quiet, the")
        lines.append("bbox is empty, or aisstream rate-limited us. Retry.")
        lines.append("")
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        return "\n".join(lines)

    filtered = [s for s in ships.values() if not tankers_only or s.is_tanker()]
    type_counts: dict[str, int] = defaultdict(int)
    for s in ships.values():
        type_counts[s.type_label()] += 1

    lines.append(f"Total contacts: {len(ships)}")
    lines.append("By type: " + ", ".join(f"{k}:{v}" for k, v in sorted(type_counts.items())))
    lines.append("")

    if tankers_only:
        lines.append(f"\u26F4 TANKERS ({len(filtered)}):")
    else:
        lines.append(f"Top contacts ({min(len(filtered), 15)} shown):")
    lines.append("")

    shown = sorted(filtered, key=lambda s: (s.name or "", s.mmsi))[:15]
    for s in shown:
        name = s.name or f"MMSI {s.mmsi}"
        pos = f"{s.lat:.3f},{s.lon:.3f}" if s.lat is not None else "no pos"
        sog = f"{s.sog_knots:.1f}kn" if s.sog_knots is not None else ""
        dest = f" → {s.destination}" if s.destination else ""
        lines.append(f"• {name} [{s.type_label()}] {pos} {sog}{dest}")

    lines.append("")
    lines.append(f"Context: {thesis}")
    lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    return "\n".join(lines)


def send_telegram(text: str) -> None:
    tg_script = Path(TG_SEND_BIN)
    if tg_script.exists():
        subprocess.run(
            [sys.executable, str(tg_script), TELEGRAM_CHAT_ID, text],
            check=False,
            timeout=25,
        )


def parse_bbox(s: str) -> tuple[float, float, float, float]:
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be lat_min,lon_min,lat_max,lon_max")
    return (parts[0], parts[1], parts[2], parts[3])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--topic", help="Named bbox (hormuz/malacca/panama/suez/bab/venezuela/taiwan/...)")
    ap.add_argument("--bbox", help="lat_min,lon_min,lat_max,lon_max (overrides --topic)")
    ap.add_argument("--seconds", type=int, default=20, help="Listen window")
    ap.add_argument("--tankers-only", action="store_true")
    ap.add_argument("--dry", action="store_true")
    args = ap.parse_args()

    api_key = load_api_key()
    if not api_key:
        msg = (
            "Ship lookup blocked: no aisstream.io API key.\n"
            "Sign up free at https://aisstream.io (30 seconds, email only).\n"
            f"Save key to {KEY_PATH} as:\n"
            '{"api_key": "YOUR_KEY_HERE"}'
        )
        print(msg, file=sys.stderr)
        if not args.dry:
            send_telegram("\U0001F6E1 " + msg)
        sys.exit(2)

    if args.bbox:
        bbox = parse_bbox(args.bbox)
        label = f"custom bbox {args.bbox}"
        thesis = ""
    elif args.topic:
        key = args.topic.lower().strip()
        hit = TOPIC_BBOXES.get(key)
        if not hit:
            for k, v in TOPIC_BBOXES.items():
                if k in key or key in k:
                    hit = v
                    break
        if not hit:
            print(f"unknown topic: {args.topic}. Options: {list(TOPIC_BBOXES)}", file=sys.stderr)
            sys.exit(2)
        lat_min, lon_min, lat_max, lon_max, label, thesis = hit
        bbox = (lat_min, lon_min, lat_max, lon_max)
    else:
        print("usage: ship_lookup.py --topic hormuz | --bbox lat1,lon1,lat2,lon2", file=sys.stderr)
        sys.exit(2)

    ships = asyncio.run(collect_ships(api_key, bbox, args.seconds))
    body = build_report(label, thesis, ships, args.tankers_only, args.seconds)

    if args.dry:
        print(body)
    else:
        send_telegram(body)
        print(f"ship lookup sent: {len(ships)} contacts")


if __name__ == "__main__":
    main()
